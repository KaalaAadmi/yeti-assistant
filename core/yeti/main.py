import logging
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from yeti.auth import GUEST, Caller, User, chat_caller, current_user, discord_caller, require_owner
from yeti.chat import ChatService
from yeti.connectors import factory
from yeti.connectors.registry import Registry, build_registry
from yeti.credentials import REFRESH_SECONDS, Credentials, CredentialsUnavailable, litellm_api_key
from yeti.db import (
    PgCacheStore,
    PgChatStore,
    PgEmailStore,
    PgUserStore,
    connect,
    run_migrations,
)
from yeti.dev_seed import seed_dev_users
from yeti.models import Gateway
from yeti.schemas import ConnectorState, ConversationSummary, DevUser, Reloaded, TurnRecord
from yeti.settings import Settings, load_settings
from yeti.triage import should_reply

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("yeti")


async def refresh(app: FastAPI) -> None:
    await app.state.credentials.load()
    app.state.registry = await build_registry(app.state.settings, app.state.credentials)
    s = app.state.settings
    try:
        app.state.chat.models = Gateway(
            s.litellm_base_url, litellm_api_key(s, app.state.credentials)
        )
    except CredentialsUnavailable:
        app.state.chat.models = None  # chat answers "not set up yet" instead of failing
        log.warning("No litellm credential: chat is off")


async def refresh_forever(app: FastAPI) -> None:
    import asyncio

    while True:
        await asyncio.sleep(REFRESH_SECONDS)
        try:
            await refresh(app)
        except Exception:  # keep the loop alive: the next tick tries again
            log.exception("Credential refresh failed")


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        import asyncio

        s = app.state.settings
        if s.ignored_in_production:
            log.warning("Ignored in production: %s", ", ".join(s.ignored_in_production))
        await run_migrations(s)
        pool = await connect(s)
        app.state.pool = pool
        app.state.users = PgUserStore(pool)
        app.state.chat_store = PgChatStore(pool)
        app.state.chat = ChatService(app.state.chat_store, None)
        await seed_dev_users(s, app.state.users)
        app.state.credentials = Credentials(s, PgCacheStore(pool))
        await refresh(app)
        task = None
        if s.bw_configured:
            task = asyncio.create_task(refresh_forever(app))
        else:
            what = "every connector is fake" if s.is_dev else "every connector is off"
            log.info("Credentials are off (no BW_* settings): %s", what)
        yield
        if task:
            task.cancel()
        await pool.close()

    app = FastAPI(title="YETI core", lifespan=lifespan)
    app.state.settings = settings or load_settings()
    app.state.registry = None
    app.add_middleware(  # the web app calls core from its own origin
        CORSMiddleware,
        allow_origins=app.state.settings.yeti_allowed_origins,
        allow_headers=["Content-Type", "X-Dev-User"],
        allow_methods=["GET", "POST"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/dev/users")
    async def dev_users() -> list[DevUser]:
        """The login picker's list. Does not exist unless development login is on."""
        if not app.state.settings.dev_login_enabled:
            raise HTTPException(404, "Not found")
        return [
            DevUser(id=u.id, display_name=u.display_name, role=u.role)
            for u in await app.state.users.all()
        ]

    class ChatRequest(BaseModel):
        message: Annotated[str, Field(min_length=1, max_length=4000)]
        conversation_id: UUID | None = None

    @app.post("/v1/chat")
    async def chat(
        body: ChatRequest, caller: Annotated[Caller, Depends(chat_caller)]
    ) -> StreamingResponse:
        """The reply streams back as server-sent events: `text`, then `done` or `error`."""
        service: ChatService = app.state.chat
        try:
            conversation_id = await service.open_conversation(
                caller.user, body.conversation_id, caller.channel
            )
        except LookupError:
            raise HTTPException(404, "No such conversation") from None
        creds, registry, s = app.state.credentials, app.state.registry, app.state.settings
        # ponytail: until the permissions milestone, a guest gets conversation and nothing else
        tools = caller.user.role != "guest"
        events = service.stream(
            caller.user,
            conversation_id,
            caller.channel,
            body.message,
            registry=registry,
            home=factory.home_assistant(registry, creds) if tools else None,
            email=(
                factory.email(registry, creds, s, PgEmailStore(app.state.pool)) if tools else None
            ),
        )
        return StreamingResponse(
            events, media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    class TriageRequest(BaseModel):
        message: Annotated[str, Field(min_length=1, max_length=4000)]

    class Triage(BaseModel):
        reply: bool

    @app.post("/v1/discord/triage")
    async def triage(body: TriageRequest, _: Annotated[Caller, Depends(discord_caller)]) -> Triage:
        """Should the bot join in? For the Discord bot only (its service token)."""
        return Triage(reply=await should_reply(body.message, app.state.chat.models))

    class Linked(BaseModel):
        linked: bool

    @app.get("/v1/discord/linked")
    async def linked(caller: Annotated[Caller, Depends(discord_caller)]) -> Linked:
        """Is the Discord user in the header the owner or a linked account? For the bot only."""
        return Linked(linked=caller.user is not GUEST)

    @app.get("/v1/conversations")
    async def conversations(
        user: Annotated[User, Depends(current_user)],
    ) -> list[ConversationSummary]:
        return await app.state.chat_store.conversations(user)

    @app.get("/v1/conversations/{conversation_id}")
    async def conversation(
        conversation_id: UUID, user: Annotated[User, Depends(current_user)]
    ) -> list[TurnRecord]:
        if not await app.state.chat_store.conversation_owned_by(conversation_id, user):
            raise HTTPException(404, "No such conversation")
        return await app.state.chat_store.history(conversation_id)

    @app.get("/v1/health/connectors", dependencies=[Depends(require_owner)])
    async def connectors() -> list[ConnectorState]:
        registry: Registry = app.state.registry
        return [ConnectorState(**row) for row in registry.public()]

    @app.post("/v1/admin/credentials/reload", dependencies=[Depends(require_owner)])
    async def reload_credentials() -> Reloaded:
        await refresh(app)
        creds = app.state.credentials
        return Reloaded(source=creds.source, items=list(creds.names))

    return app


def __getattr__(name: str) -> FastAPI:  # `uvicorn yeti.main:app`, built only when asked for
    if name == "app":
        return create_app()
    raise AttributeError(name)
