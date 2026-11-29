import logging
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from yeti import policy
from yeti.access import PgAccess
from yeti.approvals import ApprovalError, ApprovalService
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
from yeti.executor import build_email, make_executor
from yeti.gate import Gate
from yeti.models import Gateway
from yeti.passkeys import Passkeys
from yeti.schemas import (
    ApprovalOut,
    ConnectorState,
    ConversationSummary,
    DecisionIn,
    DecisionOut,
    DevUser,
    HistoryEntry,
    PasskeyCount,
    PersonIn,
    PersonOut,
    PersonPatch,
    Reloaded,
    TurnRecord,
)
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
        app.state.access = access = PgAccess(pool)
        app.state.passkeys = Passkeys(s, access)
        app.state.approvals = ApprovalService(
            access,
            app.state.users,
            make_executor(app, PgEmailStore(pool)),
            {"passkey": app.state.passkeys},  # milestone 12 adds "device_key" here
        )
        gate = Gate(app.state.approvals, app.state.users)
        app.state.chat = ChatService(app.state.chat_store, None, gate)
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
        allow_headers=["Content-Type", "X-Dev-User", "Idempotency-Key"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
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
        creds, registry = app.state.credentials, app.state.registry
        role = caller.user.role  # offer only what this role may use; the gate checks again
        home = (
            factory.home_assistant(registry, creds)
            if policy.may_use(role, "home-assistant")
            else None
        )
        email = (
            await build_email(app, PgEmailStore(app.state.pool))
            if policy.may_use(role, "email")
            else None
        )
        events = service.stream(
            caller.user,
            conversation_id,
            caller.channel,
            body.message,
            registry=registry,
            home=home,
            email=email,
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
        store = app.state.chat_store
        owned = await store.conversation_owned_by(conversation_id, user)
        turns = await store.history(conversation_id) if owned or user.role == "owner" else []
        if not owned and not turns:  # Arnav reads everyone's, as the spec says; others only theirs
            raise HTTPException(404, "No such conversation")
        return turns

    # --- the command log ---
    @app.get("/v1/history")
    async def history(
        user: Annotated[User, Depends(current_user)],
        person: UUID | None = None,
        status: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[HistoryEntry]:
        """Your own turns and tool calls. Arnav sees everyone's, and may pick one person."""
        if user.role != "owner":
            if person not in (None, user.id):
                raise HTTPException(403, "You can only see your own history")
            person = user.id
        return await app.state.access.history(user, user_id=person, status=status, limit=limit)

    # --- approvals ---
    def approval_out(a) -> ApprovalOut:
        return ApprovalOut(**{k: getattr(a, k) for k in ApprovalOut.model_fields})

    def refuse(err: ApprovalError) -> HTTPException:
        return HTTPException(err.status, err.message)

    @app.get("/v1/approvals")
    async def approvals(user: Annotated[User, Depends(current_user)]) -> list[ApprovalOut]:
        """What is waiting for you to decide. A mere asker sees nothing of other people's."""
        service: ApprovalService = app.state.approvals
        return [approval_out(a) for a in await service.waiting(user)]

    @app.get("/v1/approvals/{approval_id}/challenge")
    async def approval_challenge(
        approval_id: UUID,
        decision: Annotated[str, Query(pattern="^(approve|reject)$")],
        user: Annotated[User, Depends(current_user)],
    ) -> dict:
        """The passkey request options for this one approval and decision."""
        service: ApprovalService = app.state.approvals
        if not any(a.id == approval_id for a in await service.waiting(user)):
            raise HTTPException(403, "That isn't yours to approve.")
        return await app.state.passkeys.decision_options(user, approval_id, decision)

    @app.post("/v1/approvals/{approval_id}/decision")
    async def approval_decision(
        approval_id: UUID, body: DecisionIn, user: Annotated[User, Depends(current_user)]
    ) -> DecisionOut:
        """Approve or reject. Needs a signature from the approver's own device. Discord, chat and
        voice have no way here. A repeat returns the first result and runs nothing twice."""
        service: ApprovalService = app.state.approvals
        try:
            decided = await service.decide(user, approval_id, body.decision, body.proof)
        except ApprovalError as err:
            raise refuse(err) from None
        return DecisionOut(approval=approval_out(decided.approval), ran=decided.ran)

    @app.get("/v1/passkeys")
    async def passkey_count(user: Annotated[User, Depends(current_user)]) -> PasskeyCount:
        return PasskeyCount(count=len(await app.state.access.passkeys_of(user.id)))

    @app.post("/v1/passkeys/options")
    async def passkey_options(user: Annotated[User, Depends(current_user)]) -> dict:
        return await app.state.passkeys.registration_options(user)

    class PasskeyIn(BaseModel):
        credential: dict

    @app.post("/v1/passkeys")
    async def passkey_register(
        body: PasskeyIn, user: Annotated[User, Depends(current_user)]
    ) -> PasskeyCount:
        from yeti.approvals import BadProof

        try:
            await app.state.passkeys.register(user, body.credential)
        except BadProof:
            raise HTTPException(400, "That passkey didn't check out. Try again.") from None
        return PasskeyCount(count=len(await app.state.access.passkeys_of(user.id)))

    # --- people (Arnav only) ---
    @app.get("/v1/people", dependencies=[Depends(require_owner)])
    async def people() -> list[PersonOut]:
        return [PersonOut(**p) for p in await app.state.access.people()]

    @app.post("/v1/people", dependencies=[Depends(require_owner)])
    async def add_person(
        body: PersonIn,
        owner: Annotated[User, Depends(current_user)],
        idempotency_key: Annotated[str | None, Header()] = None,
    ) -> PersonOut:
        access: PgAccess = app.state.access
        if idempotency_key and (seen := await access.remembered(owner.id, idempotency_key)):
            return PersonOut(**seen[1])  # the first answer, not a second person
        person = User(uuid4(), body.display_name, body.role)
        await access.add_person(person, body.email)
        if body.grants:
            await access.update_person(person.id, {}, list(body.grants), owner.id)
        out = PersonOut(**(await access.person(person.id)))
        if idempotency_key:
            await access.remember(owner.id, idempotency_key, 200, out.model_dump(mode="json"))
        return out

    async def existing_person(person_id: UUID) -> dict:
        found = await app.state.access.person(person_id)
        if found is None:
            raise HTTPException(404, "No such person")
        if found["role"] == "owner":
            raise HTTPException(400, "The owner can't be changed or removed here")
        return found

    @app.patch("/v1/people/{person_id}", dependencies=[Depends(require_owner)])
    async def change_person(
        person_id: UUID, body: PersonPatch, owner: Annotated[User, Depends(current_user)]
    ) -> PersonOut:
        await existing_person(person_id)
        fields = body.model_dump(exclude_unset=True, exclude={"grants"})
        await app.state.access.update_person(
            person_id, fields, list(body.grants) if body.grants is not None else None, owner.id
        )
        return PersonOut(**(await app.state.access.person(person_id)))

    @app.delete("/v1/people/{person_id}", dependencies=[Depends(require_owner)])
    async def remove_person(person_id: UUID) -> dict[str, bool]:
        await existing_person(person_id)
        await app.state.access.remove_person(person_id)
        return {"removed": True}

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
