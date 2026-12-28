import asyncio
import hmac
import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from functools import partial
from typing import Annotated, Literal
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx2
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictInt

from yeti import clock as clk
from yeti import day as day_routines
from yeti import policy
from yeti.access import PgAccess
from yeti.approvals import ApprovalError, ApprovalService
from yeti.auth import (
    Caller,
    User,
    _service_token_ok,
    chat_caller,
    current_user,
    discord_caller,
    not_in_the_house,
    require_owner,
    token_claims,
)
from yeti.chat import Brain, ChatService
from yeti.chat_schema import ChatStream
from yeti.closing import Closer, PgClosing
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, Risk
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.fake_sherpa import FakeSherpa
from yeti.connectors.fake_wardrobe import FakeWardrobe
from yeti.connectors.fake_web import FakeWeb
from yeti.connectors.google import Google
from yeti.connectors.registry import Registry, build_registry
from yeti.connectors.sherpa import KINDS, Said, Sherpa
from yeti.connectors.tfi import PgTimetable
from yeti.connectors.web import Web
from yeti.credentials import REFRESH_SECONDS, Credentials, CredentialsUnavailable, litellm_api_key
from yeti.daily import Daily
from yeti.db import (
    PgCacheStore,
    PgChatStore,
    PgEmailStore,
    PgUserStore,
    connect,
    run_migrations,
)
from yeti.delivery import Delivery
from yeti.dev_seed import seed_dev_users
from yeti.device_keys import DeviceKeys, StaleSignIn, code_of
from yeti.discord_links import NOT_LINKED, DiscordLinks, PgDiscordLinks
from yeti.discord_out import Outcomes, PgOrigins
from yeti.embed import GatewayEmbedder, LateEmbedder
from yeti.executor import build_email, make_executor
from yeti.gate import Gate, waiting_reply
from yeti.google_api import make_router as google_router
from yeti.google_store import PgGoogleStore
from yeti.home import HomeService, PgRooms, make_private
from yeti.home_routines import HomeRoutines, PgHomeRoutines
from yeti.home_routines_api import make_router as home_routines_router
from yeti.house_api import make_router as house_router
from yeti.invites_api import Asked, ask
from yeti.invites_api import make_router as invites_router
from yeti.leave import answered_late, leave_answer
from yeti.limits import BodyCap
from yeti.lists import Lists, PgLists
from yeti.live import Live, ValkeyBus, current, running, visible_to
from yeti.location import Location, PgLocation, event_of
from yeti.logs import kind_of, redact_logs
from yeti.masking import mask_private
from yeti.media_ready import PgAnnounced
from yeti.memory import Fact, HindsightBackend, Memory
from yeti.memory_sync import PgLinks, VaultMemory
from yeti.models import Gateway
from yeti.mornings import Mornings
from yeti.mornings_api import make_router
from yeti.network import NetworkRules
from yeti.notes import Notes, PgNotes
from yeti.office_days import OfficeDays, PgOffice
from yeti.oidc import Verifier
from yeti.outbox import Outbox, PgOutbox
from yeti.owner_only import owner_only
from yeti.passkeys import Passkeys
from yeti.policy import Call
from yeti.posters import Posters
from yeti.prompts import default_prompts
from yeti.push import ACTIONS, make_sender
from yeti.reach import DevelopmentReach, from_tailnet, reaches_others
from yeti.reminders import PgReminders, Reminder, Reminders
from yeti.removal import Removal, deletes_at
from yeti.routines import PgRoutines, Routines
from yeti.runner import PgRuns, Runner
from yeti.schemas import (
    Added,
    ApprovalOut,
    AuthConfig,
    Candidate,
    ConnectorState,
    ConversationSummary,
    DecisionIn,
    DecisionOut,
    Deleted,
    DeviceChallenge,
    DevUser,
    DevZoneIn,
    Done,
    ExportMemory,
    ExportNote,
    ExportOut,
    Forgotten,
    Health,
    HistoryEntry,
    HomeActionOut,
    ItemIn,
    ItemOut,
    ItemPatch,
    ListOut,
    MediaDownloads,
    MediaRequested,
    MediaRequests,
    MediaSearch,
    MediaSpace,
    MemoryOut,
    MemoryPatch,
    MeOut,
    MeSettings,
    NoteIn,
    NoteOut,
    NotePatch,
    NoticeActionOut,
    NoticeSent,
    NoticeSettingOut,
    NoticeSettingsPatch,
    PasskeyCount,
    PersonIn,
    PersonName,
    PersonOut,
    PersonPatch,
    PhoneKeyIn,
    PhoneOut,
    PhoneSeen,
    PhoneSignal,
    ProposalDecision,
    ProposalOut,
    PushTokenIn,
    Reloaded,
    ReminderAct,
    ReminderIn,
    ReminderOut,
    RemovedPerson,
    RequestOut,
    RoomOut,
    RoomRef,
    SharedLocation,
    ShareIn,
    ShareOut,
    Shares,
    Ticked,
    Ticket,
    TimerIn,
    TimerOut,
    TurnRecord,
    WebAuthnOptions,
    ZoneIn,
    ZoneOut,
)
from yeti.settings import MissingSetting, Settings, load_settings
from yeti.startup import check_roles
from yeti.timers import ValkeyTimers, new_timer
from yeti.triage import should_reply
from yeti.vault import Conflict, Gone, PgIndex, PgProposals, Vault
from yeti.voice_api import make_router as voice_router
from yeti.wake import PgTransitions, WakeService
from yeti.wardrobe import Wardrobe
from yeti.wardrobe_api import make_router as wardrobe_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("yeti")
redact_logs()  # before any request: nothing secret may reach a log line


async def refresh(app: FastAPI) -> None:
    await app.state.credentials.load()
    app.state.registry = await build_registry(app.state.settings, app.state.credentials)
    refresh_models(app)


def refresh_models(app) -> None:
    """The model gateway and the embedder, from the loaded credentials. The worker uses it too."""
    s = app.state.settings
    try:
        key = litellm_api_key(s, app.state.credentials)
        app.state.chat.models = Gateway(
            s.litellm_base_url, key, timeouts=s.model_timeouts, voice=s.yeti_tts_voice
        )
        app.state.embedder.inner = GatewayEmbedder(s.litellm_base_url, key)
    except CredentialsUnavailable:
        app.state.chat.models = None  # chat answers "not set up yet" instead of failing
        app.state.embedder.inner = None  # search is keyword only
        log.warning("No litellm credential: chat is off")


async def refresh_forever(app: FastAPI) -> None:
    import asyncio

    while True:
        await asyncio.sleep(REFRESH_SECONDS)
        try:
            await refresh(app)
        except Exception:  # keep the loop alive: the next tick tries again
            log.exception("Credential refresh failed")


async def build_brain(app: FastAPI, pool, live: Live) -> None:
    """The vault, household notes and memory. Memory is off without HINDSIGHT_URL."""
    s = app.state.settings
    app.state.embedder = embedder = LateEmbedder()

    async def proposed(row: dict) -> None:
        owner = await app.state.users.by_role("owner")
        await live.emit(
            [owner.id if owner else None],
            {"type": "proposal.created", "proposal_id": str(row["id"]), "path": row["target_path"]},
        )

    app.state.vault = vault = Vault(
        s.obsidian_vault_path, PgIndex(pool), PgProposals(pool), embedder, on_proposal=proposed
    )
    app.state.notes = Notes(PgNotes(pool), embedder)
    app.state.memory = memory = None
    app.state.vault_memory = None
    if s.hindsight_url:
        backend = HindsightBackend(s.hindsight_url, s.hindsight_api_key)
        app.state.memory = memory = Memory(
            backend, production=not s.is_dev, llm_role=s.hindsight_role
        )

    async def link_owner() -> None:
        """The owner's memories are also notes in YETI/Memory, and the vault wins. Production has
        no owner until the first sign-in, so this runs again then."""
        if app.state.memory is None or app.state.vault_memory is not None:
            return
        if owner := await app.state.users.by_role("owner"):
            app.state.memory.link = app.state.vault_memory = VaultMemory(
                vault, PgLinks(pool), app.state.memory, owner.id
            )

    app.state.link_owner = link_owner
    await link_owner()
    app.state.closer = Closer(
        PgClosing(pool), app.state.users, memory, default_prompts(), lambda: app.state.chat.models
    )


def open_google() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(trust_env=False, timeout=15)


def google_item(st):
    """The `google-oauth` item, but in development only when CONNECTORS_LIVE names it: a work
    laptop never talks to the real Google by accident."""
    if st.settings.is_dev and "google-oauth" not in st.settings.connectors_live:
        return None
    return st.credentials.get("google-oauth") if getattr(st, "credentials", None) else None


async def build_daily(app: FastAPI, pool, live: Live) -> None:
    """Reminders, timers and lists, and the delivery that the worker runs. Core and the worker
    build the same thing over the same Postgres and Valkey."""
    st = app.state
    st.reminders = Reminders(PgReminders(pool), st.users, live=live)
    st.timers = ValkeyTimers(st.settings.valkey_url)
    st.lists = Lists(PgLists(pool))
    st.timetable = PgTimetable(pool)
    st.clock = clk.system_clock
    st.home_routines = HomeRoutines(st, PgHomeRoutines(pool))
    if getattr(st, "chat", None):
        st.chat.home_routines = st.home_routines
    st.outbox = Outbox(
        PgOutbox(pool),
        st.users,
        st.clock,
        live.bus,
        st.settings.discord_owner_id,
        access=st.access,
        push_sender=getattr(st, "push_sender", None),
        badge=(lambda uid: st.approvals.waiting_count(uid))
        if getattr(st, "approvals", None)
        else None,
    )
    st.delivery = Delivery(
        st.reminders,
        st.timers,
        st.users,
        live,
        open_items=st.lists.open_texts,
        dm=st.outbox.dm_linked,
        outbox=st.outbox,
    )
    st.outcomes = Outcomes(PgOrigins(pool), st.outbox, st.clock)
    if getattr(st, "approvals", None):  # core has it; the worker makes one for the expiry sweep
        st.approvals.on_closed = st.outcomes.closed
        st.approvals.outbox = st.outbox
    if getattr(st, "device_keys", None):
        st.device_keys.approvals = getattr(st, "approvals", None)
        st.device_keys.outbox = st.outbox
        st.device_keys.live = live
    st.links = DiscordLinks(
        PgDiscordLinks(pool), st.users, st.outbox, live, st.clock,
        {"passkey": st.passkeys, "device_key": st.device_keys}
        if getattr(st, "passkeys", None)
        else {},
        lambda: st.settings.discord_owner_id,
    )  # fmt: skip
    st.announced = PgAnnounced(pool)
    st.google = Google(
        PgGoogleStore(pool), live.bus, partial(google_item, st), st.settings.yeti_secret_key,
        st.clock, open_google, st.settings.google_redirect_uri,
        on_lost=partial(day_routines.calendar_lost, st),
    )  # fmt: skip
    st.removal = Removal(
        st.access,
        st.memory,
        st.notes,
        st.reminders,
        st.lists,
        st.location,
        google=st.google,
        routines=st.home_routines,
    )
    st.routines = Routines(PgRoutines(pool))
    st.office = OfficeDays(PgOffice(pool), partial(answered_late, st))
    st.runner = Runner(st.routines, PgRuns(pool), st.users)
    st.wake = WakeService(live.bus, PgTransitions(pool))
    st.mornings = Mornings(st.routines, st.office, st.wake, st.clock)
    st.wardrobe = Wardrobe(st)
    if st.chat is not None:
        st.chat.wardrobe = st.wardrobe
    st.daily = Daily(
        st.reminders, st.timers, st.lists, st.office, st.routines, partial(leave_answer, st),
        lambda user: st.sources.calendar(user),
    )  # fmt: skip
    day_routines.install(st)


def from_discord(url: str) -> bool:
    """Core hands this address to the Engine to fetch, so only Discord's own file hosts."""
    parts = urlparse(url)
    return parts.scheme == "https" and parts.netloc in (
        "cdn.discordapp.com",
        "media.discordapp.net",
    )


class StartupFailed(Exception):
    """Carries the kind of what went wrong (and our own words), never anyone else's."""


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with lifecycle(app):
                yield
        except Exception as exc:  # boundary: what starlette formats is logged as it is
            log.error("Start-up or shutdown failed", exc_info=exc)
            raise StartupFailed(kind_of(exc)) from None

    @asynccontextmanager
    async def lifecycle(app: FastAPI):
        import asyncio

        default_prompts()  # a missing or malformed prompt file stops core here
        s = app.state.settings
        if s.ignored_in_production:
            log.warning("Ignored in production: %s", ", ".join(s.ignored_in_production))
        await run_migrations(s)
        pool = await connect(s)
        app.state.pool = pool
        app.state.users = PgUserStore(pool)
        app.state.chat_store = PgChatStore(pool)
        app.state.access = access = PgAccess(pool)
        app.state.rooms = PgRooms(pool)
        app.state.location = Location(PgLocation(pool), app.state.users)
        app.state.bus = bus = ValkeyBus(s.valkey_url)
        app.state.live = live = Live(bus)
        app.state.push_sender = make_sender(s)
        app.state.passkeys = Passkeys(s, access, bus)
        app.state.device_keys = DeviceKeys(access, bus)
        app.state.approvals = ApprovalService(
            access,
            app.state.users,
            make_executor(app, PgEmailStore(pool)),
            {"passkey": app.state.passkeys, "device_key": app.state.device_keys},
            live=live,
        )
        app.state.device_keys.approvals = app.state.approvals
        app.state.device_keys.live = live
        await app.state.approvals.sweep()
        if await app.state.chat_store.fail_unfinished():
            log.warning("Requests a crash left running were marked failed")
        gate = Gate(app.state.approvals, app.state.users)
        app.state.chat = ChatService(app.state.chat_store, None, gate, live)
        await seed_dev_users(s, app.state.users)
        if (
            not s.is_dev
            and not (s.yeti_owner_email or "").strip()
            and not await app.state.users.has_owner()
        ):
            raise MissingSetting("YETI_OWNER_EMAIL (YETI has no owner yet)")
        await build_brain(app, pool, live)
        await build_daily(app, pool, live)
        app.state.credentials = Credentials(s, PgCacheStore(pool))
        await refresh(app)
        if not s.is_dev:
            await check_roles(app.state.chat.models)
        tasks = []
        if s.bw_configured:
            tasks.append(asyncio.create_task(refresh_forever(app)))
        else:
            what = "every connector is fake" if s.is_dev else "every connector is off"
            log.info("Credentials are off (no BW_* settings): %s", what)
        yield
        for task in tasks:
            task.cancel()
        await bus.close()
        await app.state.timers.close()
        await pool.close()

    settings = settings or load_settings()
    # The API's own description names every route, the owner-only ones too: development only.
    hidden = {} if settings.dev_login_enabled else {"openapi_url": None}  # takes /docs with it
    app = FastAPI(title="YETI core", lifespan=lifespan, **hidden)
    app.state.settings = settings
    app.state.verifier = None
    if settings.oidc_issuer_url and settings.oidc_client_id:
        app.state.verifier = Verifier(
            settings.oidc_issuer_url, settings.oidc_client_id, settings.oidc_jwks_url
        )
    app.state.registry = None
    app.state.fake_sherpa = FakeSherpa(factory.FAKE_SHERPA_TOKEN)  # one, so state survives
    app.state.fake_wardrobe = FakeWardrobe()  # one, so what was done stays done
    app.state.fake_web = FakeWeb()
    app.state.posters = Posters(
        settings.poster_hosts, blocked_domains=settings.web_fetch_blocked_domains
    )
    app.state.fake_posters = factory.fake_posters()
    app.state.fake_house = make_fake_house()  # one, so a switched light stays switched
    app.add_middleware(BodyCap)  # innermost: the refusal comes from where the body is read
    app.middleware("http")(owner_only)  # added first, so CORS wraps its answer too
    # before owner_only, and inside CORS; both say whether the request is from Tailscale
    app.add_middleware(DevelopmentReach if settings.is_dev else NetworkRules)
    app.add_middleware(  # the web app calls core from its own origin
        CORSMiddleware,
        allow_origins=app.state.settings.yeti_allowed_origins,
        allow_headers=["Authorization", "Content-Type", "X-Dev-User", "Idempotency-Key"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        expose_headers=["X-YETI-Sign-In-Again", "X-YETI-Account", "Retry-After"],
    )

    @app.exception_handler(Refused)
    async def refused(_, err: Refused) -> JSONResponse:
        """A refusal's words are safe to show: they are what the person is told in chat too."""
        return JSONResponse({"detail": str(err)}, status_code=400)

    @app.exception_handler(Said)
    async def said(_, err: Said) -> JSONResponse:
        """Sherpa's own plain words for the person (a repeat, a book it can't find)."""
        return JSONResponse({"detail": str(err)}, status_code=422)

    @app.get("/healthz")
    async def healthz() -> Health:
        return Health(status="ok")

    # in production these go on an app nobody serves, so they don't exist there at all
    dev = app if settings.is_dev else FastAPI()

    def dev_login_only() -> None:
        if not app.state.settings.dev_login_enabled:
            raise HTTPException(404, "Not found")

    @dev.post("/v1/dev/sign-in", status_code=204, dependencies=[Depends(dev_login_only)])
    async def dev_sign_in(user: Annotated[User, Depends(current_user)]) -> None:
        """The picker calls this when someone picks who they are. The dev login keeps no session,
        so this is where the login time for the 10 minute first-phone window comes from. Does not
        exist unless development login is on (the check runs before the sign-in)."""
        await app.state.device_keys.signed_in(user)

    @app.get("/v1/auth/config")
    async def auth_config() -> AuthConfig:
        """How the apps sign in. Unsigned, and nothing in it is secret."""
        s = app.state.settings
        on = app.state.verifier is not None
        return AuthConfig(
            dev_login=s.dev_login_enabled,
            issuer=s.oidc_issuer_url if on else None,
            client_id=s.oidc_client_id if on else None,
        )

    @dev.get("/v1/dev/users")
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
        request_id: UUID | None = None  # the client's id for this request, to follow it live
        # From the Discord bot only: the message was a DM, and the photos sent with it.
        dm: bool = False
        image_urls: list[Annotated[str, Field(max_length=1000)]] = Field(
            default_factory=list, max_length=4
        )
        surface: Literal["voice"] | None = None  # from the apps' mic: the words were spoken

    @app.post("/v1/chat", responses={200: {"model": ChatStream}})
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
        if caller.user.id and caller.user.role != "guest":
            try:
                await app.state.mornings.first_message(caller.user, app.state.clock())
            except Exception:  # boundary: the wake state never stops a chat
                log.exception("Could not record the first message")
        role = caller.user.role  # offer only what this role may use; the gate checks again
        home = (
            factory.home_assistant(
                registry,
                creds,
                app.state.settings.fake_tool_delay_ms,
                room_store=app.state.rooms,
                house=app.state.fake_house,
            )
            if policy.may_use(role, "home-assistant")
            else None
        )
        email = (
            await build_email(app, PgEmailStore(app.state.pool))
            if policy.may_use(role, "email")
            else None
        )
        dm = body.dm and caller.channel == "discord"
        # Only an app can mark a turn as spoken: from Discord it would drop the shared-channel
        # privacy rules. The conversation keeps its own channel, so it isn't closed as a voice one.
        spoken = body.surface == "voice" and caller.channel == "web"
        photos = body.image_urls if dm and role == "owner" else []
        events = service.stream(
            caller.user,
            conversation_id,
            "voice" if spoken else caller.channel,
            body.message,
            registry=registry,
            home=home,
            email=email,
            location=app.state.location,
            daily=app.state.daily,
            media=media_for(caller.user),
            web=web_for(caller.user),
            brain=await brain_for(caller.user),
            request_id=body.request_id,
            dm=dm,
            images=tuple(u for u in photos if from_discord(u)),
            # An app's mic, not a room speaker: the reply is shown there and never played
            room="the app" if spoken else "unknown",
        )
        return StreamingResponse(
            events, media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    def media_for(user: User) -> Sherpa | None:
        """None for a role with no media tools, or when Sherpa is off."""
        if not policy.may_use(user.role, "media"):
            return None
        st = app.state
        return factory.sherpa(st.registry, st.credentials, st.settings, st.fake_sherpa)

    def web_for(user: User) -> Web | None:
        """None for a role with no web tools, or when SearXNG is off."""
        if not policy.may_use(user.role, "web"):
            return None
        st = app.state
        return factory.web(st.registry, st.settings, getattr(st, "fake_web", None))

    async def shares_notes(user: User) -> bool:
        return user.role in (
            "owner",
            "partner",
        ) or "shared_notes" in await app.state.access.grants_of(user.id)

    async def brain_for(user: User) -> Brain:
        st = app.state
        return Brain(
            vault=st.vault, notes=st.notes, memory=st.memory, can_share=await shares_notes(user)
        )

    async def me_out(user: User) -> MeOut:
        mine = await app.state.access.person(user.id) if user.id else None
        return MeOut(
            **asdict(user),
            discord_linked=user.discord_id is not None,
            discord_name=mine["discord_name"] if mine else None,
            via_tailscale=from_tailnet.get(),  # the same flag the guards read
        )

    @app.get("/v1/me")
    async def me(user: Annotated[User, Depends(current_user)]) -> MeOut:
        return await me_out(user)

    @app.patch("/v1/me/settings")
    async def change_my_settings(
        body: MeSettings, user: Annotated[User, Depends(current_user)]
    ) -> MeOut:
        """Your own style and form of address, never anyone else's."""
        address = (body.address or "").strip() or None
        await app.state.users.set_settings(user.id, body.personality, address)
        return await me_out(replace(user, personality=body.personality, address=address))

    # --- live status ---
    @app.post("/v1/events/ticket")
    async def events_ticket(
        request: Request, caller: Annotated[Caller, Depends(chat_caller)]
    ) -> Ticket:
        """A one-use ticket (30 s) to open `WS /v1/events`. A socket can't send our sign-in header,
        so the sign-in happens here. The bot asks with its service token, for the person it speaks
        for."""
        if caller.user.id is None:
            raise HTTPException(403, "Guests have no live stream")
        try:
            claims = getattr(request.state, "claims", None)
            until = claims.expires.timestamp() if claims else None
            return Ticket(ticket=await app.state.live.issue_ticket(caller.user.id, until))
        except Exception:  # boundary: Valkey down
            raise HTTPException(503, "Live updates are off right now") from None

    @app.websocket("/v1/events")
    async def events(ws: WebSocket, ticket: str = "") -> None:
        """One stream per signed-in person: only their own events. First `ready`, then what is
        still running, then live."""
        live: Live = app.state.live
        user_id, until = await live.redeem(ticket)
        user = await app.state.users.by_id(user_id) if user_id else None
        if user is None:
            await ws.close(code=4401)
            return
        await ws.accept()
        async with live.listen(user.id) as messages:
            await ws.send_json({"type": "ready"})  # subscribed: nothing after this is missed
            for event in await running(app.state.chat_store, live, user.id):
                await ws.send_json(event)

            async def forward() -> None:
                async for raw in messages:
                    # as they are now: someone removed hears no more, a new role counts at once
                    now = await app.state.users.by_id(user.id)
                    if now is None:
                        await ws.close(code=4401)
                        return
                    if visible_to(now, json.loads(raw)):
                        await ws.send_text(raw)

            async def expire() -> None:
                # the socket lives no longer than the token that opened it
                await asyncio.sleep(max(0.0, until - time.time()))
                await ws.close(code=4402)

            sender = asyncio.create_task(forward())
            expirer = asyncio.create_task(expire()) if until else None
            try:
                while True:
                    await ws.receive_text()  # we expect nothing; this notices a closed socket
            except WebSocketDisconnect:
                pass
            finally:
                sender.cancel()
                if expirer:
                    expirer.cancel()

    @app.get("/v1/requests/{request_id}")
    async def request_status(
        request_id: UUID, user: Annotated[User, Depends(current_user)]
    ) -> RequestOut:
        """A request's status and its sub-agents. Your own; Arnav sees all."""
        state = await current(app.state.chat_store, app.state.live, request_id)
        if state is None or (not reaches_others(user) and state["user_id"] != str(user.id)):
            raise HTTPException(404, "No such request")
        return RequestOut(**state)

    class RecentMessage(BaseModel):
        author: Annotated[str, Field(max_length=100)]
        text: Annotated[str, Field(max_length=4000)]

    class TriageRequest(BaseModel):
        message: Annotated[str, Field(min_length=1, max_length=4000)]
        channel_name: Annotated[str, Field(max_length=100)] = "unknown"
        already_replied: bool = False
        # The bot sends only people on the allowlist. Core still cuts each to 300 characters.
        recent: Annotated[list[RecentMessage], Field(max_length=10)] = []

    class Triage(BaseModel):
        reply: bool

    @app.post("/v1/discord/triage")
    async def triage(
        body: TriageRequest, caller: Annotated[Caller, Depends(discord_caller)]
    ) -> Triage:
        """Should the bot join in? For the Discord bot only (its service token)."""
        return Triage(
            reply=await should_reply(
                body.message,
                app.state.chat.models,
                author=caller.user.display_name,
                channel_name=body.channel_name,
                recent=[(m.author, m.text) for m in body.recent],
                already_replied=body.already_replied,
            )
        )

    class Linked(BaseModel):
        linked: bool

    @app.get("/v1/discord/linked")
    async def linked(caller: Annotated[Caller, Depends(discord_caller)]) -> Linked:
        """Is the Discord user in the header the owner or a linked account? For the bot only."""
        return Linked(linked=caller.user.id is not None)  # a guest has no row

    class OriginIn(BaseModel):
        turn_id: UUID
        channel_id: str = Field(min_length=1, max_length=32)
        message_id: str = Field(min_length=1, max_length=32)
        dm: bool = False

    @app.post("/v1/discord/origin", status_code=204)
    async def discord_origin(
        body: OriginIn, caller: Annotated[Caller, Depends(discord_caller)]
    ) -> None:
        """The bot says where it told someone their request is waiting for approval, so the
        outcome can be posted there. Only for the caller's own request."""
        user = caller.user
        turn = await app.state.chat_store.request_of(body.turn_id)
        if user.id is None or turn is None or turn["user_id"] != str(user.id):
            raise HTTPException(404, "No such request")  # a guest, or someone else's request
        await app.state.outcomes.remember(
            body.turn_id, user.id, body.channel_id, body.message_id, body.dm
        )

    # --- linking a Discord account (the bot asks; the person approves in their own app) ---
    class MemberOut(BaseModel):
        id: UUID
        display_name: str

    class LinkIn(BaseModel):
        person_id: UUID
        discord_name: Annotated[str, Field(min_length=1, max_length=64)]

    class LinkRequestOut(BaseModel):
        id: UUID
        discord_name: str
        expires_at: datetime

    class DiscordBlock(BaseModel):
        discord_id: str
        discord_name: str
        rejections: int

    def link_request_out(r) -> LinkRequestOut:
        return LinkRequestOut(id=r.id, discord_name=r.discord_name, expires_at=r.expires_at)

    def link_error(err: ApprovalError) -> HTTPException:
        return HTTPException(err.status, err.message)

    @app.get("/v1/discord/members")
    async def discord_members(
        caller: Annotated[Caller, Depends(discord_caller)],
    ) -> list[MemberOut]:
        """The names to pick from when linking: active partners and flatmates. No guests, no
        removed people, and not Arnav (his account is a setting). For the bot only."""
        everyone = await app.state.users.all()
        return [
            MemberOut(id=u.id, display_name=u.display_name)
            for u in everyone
            if u.role in ("partner", "flatmate")
        ]

    @app.post("/v1/discord/link", status_code=201)
    async def discord_link(
        body: LinkIn,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
        x_discord_user_id: Annotated[str | None, Header()] = None,
    ) -> LinkRequestOut:
        """A Discord account asks to be linked to a person. Nothing changes until that person
        approves it on their own device. For the bot only; the account is the header's."""
        if not _service_token_ok(request, authorization) or not x_discord_user_id:
            raise HTTPException(401, "Sign in first")
        try:
            made = await app.state.links.ask(x_discord_user_id, body.discord_name, body.person_id)
        except ApprovalError as err:
            raise link_error(err) from None
        return link_request_out(made)

    @app.post("/v1/discord/unlink", status_code=204)
    async def discord_unlink(caller: Annotated[Caller, Depends(discord_caller)]) -> None:
        """Unlink the account that asks, at once. A guest has nothing to unlink."""
        if caller.user.id is None:
            raise HTTPException(409, NOT_LINKED)
        try:
            await app.state.links.unlink(caller.user)
        except ApprovalError as err:
            raise link_error(err) from None

    @app.delete("/v1/me/discord", status_code=204)
    async def unlink_me(user: Annotated[User, Depends(current_user)]) -> None:
        try:
            await app.state.links.unlink(user)
        except ApprovalError as err:
            raise link_error(err) from None

    @app.delete("/v1/people/{person_id}/discord", status_code=204)
    async def unlink_person(person_id: UUID, _: Annotated[None, Depends(require_owner)]) -> None:
        person = await app.state.users.by_id(person_id)
        if person is None:
            raise HTTPException(404, "No such person")
        try:
            await app.state.links.unlink(person)
        except ApprovalError as err:
            raise link_error(err) from None

    @app.get("/v1/discord/link-requests")
    async def link_requests(user: Annotated[User, Depends(current_user)]) -> list[LinkRequestOut]:
        """Link requests waiting for you to decide. Nobody sees another person's."""
        return [link_request_out(r) for r in await app.state.links.waiting(user)]

    @app.get("/v1/discord/link-requests/{request_id}/challenge")
    async def link_challenge(
        request_id: UUID,
        decision: Annotated[str, Query(pattern="^(approve|reject)$")],
        user: Annotated[User, Depends(current_user)],
    ) -> WebAuthnOptions:
        try:
            await app.state.links.yours(user, request_id)
        except ApprovalError as err:
            raise link_error(err) from None
        return await app.state.passkeys.decision_options(user, request_id, decision)

    @app.get("/v1/discord/link-requests/{request_id}/device-challenge")
    async def link_device_challenge(
        request_id: UUID,
        decision: Annotated[str, Query(pattern="^(approve|reject)$")],
        device_id: UUID,
        user: Annotated[User, Depends(current_user)],
    ) -> DeviceChallenge:
        try:
            await app.state.links.yours(user, request_id)
        except ApprovalError as err:
            raise link_error(err) from None
        return await device_challenge(user, request_id, decision, device_id)

    @app.post("/v1/discord/link-requests/{request_id}/decision")
    async def link_decision(
        request_id: UUID, body: DecisionIn, user: Annotated[User, Depends(current_user)]
    ) -> LinkRequestOut:
        """Approve or reject with a signature from your own device. Discord has no way here."""
        try:
            done = await app.state.links.decide(user, request_id, body.decision, body.proof)
        except ApprovalError as err:
            raise link_error(err) from None
        return link_request_out(done)

    @app.get("/v1/people/discord-blocks", dependencies=[Depends(require_owner)])
    async def discord_blocks() -> list[DiscordBlock]:
        """Discord accounts that were declined three times and can't ask again."""
        return [DiscordBlock(**b) for b in await app.state.links.blocked()]

    @app.delete(
        "/v1/people/discord-blocks/{discord_id}",
        status_code=204,
        dependencies=[Depends(require_owner)],
    )
    async def clear_discord_block(discord_id: str) -> None:
        if not await app.state.links.clear(discord_id):
            raise HTTPException(404, "That account isn't blocked")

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
        turns = await store.history(conversation_id) if owned or reaches_others(user) else []
        if not owned and not turns:  # Arnav reads everyone's, as the spec says; others only theirs
            raise HTTPException(404, "No such conversation")
        return [mask_private(t, own=owned) for t in turns]

    # --- the command log ---
    @app.get("/v1/history")
    async def history(
        user: Annotated[User, Depends(current_user)],
        person: UUID | None = None,
        status: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[HistoryEntry]:
        """Your own turns and tool calls. Arnav sees everyone's, and may pick one person."""
        if not reaches_others(user):
            if person not in (None, user.id):
                raise HTTPException(403, "You can only see your own history")
            person = user.id
        turns = await app.state.access.history(user, user_id=person, status=status, limit=limit)
        return [mask_private(t, own=t["user_id"] == user.id) for t in turns]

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
    ) -> WebAuthnOptions:
        """The passkey request options for this one approval and decision."""
        try:
            await app.state.approvals.yours(user, approval_id)
        except ApprovalError as err:
            raise refuse(err) from None
        return await app.state.passkeys.decision_options(user, approval_id, decision)

    async def device_challenge(
        user: User, subject: UUID, decision: str, device_id: UUID
    ) -> DeviceChallenge:
        from yeti.approvals import BadProof

        try:
            return DeviceChallenge(
                **await app.state.device_keys.challenge(user, subject, decision, device_id)
            )
        except BadProof:
            raise HTTPException(403, "That isn't one of your phones.") from None

    @app.get("/v1/approvals/{approval_id}/device-challenge")
    async def approval_device_challenge(
        approval_id: UUID,
        decision: Annotated[str, Query(pattern="^(approve|reject)$")],
        device_id: UUID,
        user: Annotated[User, Depends(current_user)],
    ) -> DeviceChallenge:
        """What this phone signs for this one approval and decision. Good for two minutes, once."""
        try:
            await app.state.approvals.yours(user, approval_id)
        except ApprovalError as err:
            raise refuse(err) from None
        return await device_challenge(user, approval_id, decision, device_id)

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

    @app.get("/v1/passkeys", response_model_exclude_none=True)
    async def passkey_count(user: Annotated[User, Depends(current_user)]) -> PasskeyCount:
        rows = await app.state.access.passkey_rows(user.id)
        count = sum(r["status"] == "active" for r in rows)
        return PasskeyCount(count=count, items=rows)

    async def remove_device(request: Request, user: User, device_id: UUID, web: bool) -> None:
        claims = getattr(request.state, "claims", None)
        try:
            found = await app.state.device_keys.remove(
                device_id,
                user,
                auth_time=claims.auth_time if claims else None,
                token=claims is not None,
                web=web,
            )
        except StaleSignIn as err:
            raise stale_sign_in(err) from None
        if not found:
            raise HTTPException(404, "No such browser" if web else "No such phone")

    def stale_sign_in(err: StaleSignIn) -> HTTPException:
        """The header is how the apps know to sign the person in again."""
        return HTTPException(400, err.words, headers={"X-YETI-Sign-In-Again": "1"})

    @app.delete("/v1/passkeys/{device_id}", status_code=204)
    async def remove_passkey(
        device_id: UUID, request: Request, user: Annotated[User, Depends(current_user)]
    ) -> None:
        """A person removes their own passkey. Arnav can remove anyone's."""
        await remove_device(request, user, device_id, web=True)

    @app.post("/v1/passkeys/options")
    async def passkey_options(user: Annotated[User, Depends(current_user)]) -> WebAuthnOptions:
        return await app.state.passkeys.registration_options(user)

    class PasskeyIn(BaseModel):
        credential: dict

    @app.post("/v1/passkeys", response_model_exclude_none=True)
    async def passkey_register(
        body: PasskeyIn, request: Request, user: Annotated[User, Depends(current_user)]
    ) -> PasskeyCount:
        from yeti.approvals import BadProof

        claims = getattr(request.state, "claims", None)  # set when a token signed them in
        status = "active"  # the dev login's passkey is its sign-in
        keys = app.state.device_keys
        try:
            async with keys.locks[user.id]:
                if claims:
                    status = await keys.status_for(user, auth_time=claims.auth_time, token=True)
                device = await app.state.passkeys.register(user, body.credential, status)
        except BadProof:
            raise HTTPException(400, "That passkey didn't check out. Try again.") from None
        except StaleSignIn as err:
            raise stale_sign_in(err) from None
        if claims:
            await app.state.device_keys.added(user, device, "web", status)
        count = len(await app.state.access.passkeys_of(user.id))
        if status != "pending":
            return PasskeyCount(count=count)
        return PasskeyCount(count=count, pending=True, code=code_of(device))

    # --- phones: the key that signs approvals ---
    @app.post("/v1/devices/approval-key")
    @app.post("/v1/devices")
    async def register_phone(
        body: PhoneKeyIn, request: Request, user: Annotated[User, Depends(current_user)]
    ) -> PhoneOut:
        """Keep this phone's public key for the signed-in person.
        A new or replacing key starts pending and becomes active only through an approval,
        unless it is the person's first approval method registered within 10 minutes of sign-in."""
        from yeti.approvals import BadProof

        claims = getattr(request.state, "claims", None)
        try:
            device, status = await app.state.device_keys.register(
                user,
                body.platform,
                body.public_key,
                auth_time=claims.auth_time if claims else None,
                token=claims is not None,
            )
        except BadProof:
            raise HTTPException(400, "That key can't be used for approvals.") from None
        except StaleSignIn as err:
            raise stale_sign_in(err) from None
        mine = [p for p in await app.state.access.phones(user.id) if p["id"] == device]
        if not mine:
            return PhoneOut(
                id=device,
                person=user.display_name,
                platform=body.platform,
                status=status,
                last_seen=datetime.now(UTC),
                created_at=datetime.now(UTC),
                yours=True,
            )
        return PhoneOut(**mine[0], yours=True)

    @app.put("/v1/devices/{device_id}/push-token")
    async def set_push_token(
        device_id: UUID, body: PushTokenIn, user: Annotated[User, Depends(current_user)]
    ) -> Done:
        owner = await app.state.access.phone_owner(device_id)
        if owner is None or (owner != user.id and not reaches_others(user)):
            raise HTTPException(404, "No such phone")
        await app.state.access.set_push_token(device_id, body.token)
        return {"ok": True}

    @app.delete("/v1/devices/{device_id}/push-token", status_code=204)
    async def delete_push_token(
        device_id: UUID, user: Annotated[User, Depends(current_user)]
    ) -> None:
        owner = await app.state.access.phone_owner(device_id)
        if owner is None or (owner != user.id and not reaches_others(user)):
            raise HTTPException(404, "No such phone")
        await app.state.access.set_push_token(device_id, None)

    @app.get("/v1/devices")
    async def phones(
        user: Annotated[User, Depends(current_user)], person: UUID | None = None
    ) -> list[PhoneOut]:
        """Your phones. Arnav sees everyone's, or one person's with `person`."""
        if person is not None and person != user.id and not reaches_others(user):
            raise HTTPException(403, "Only Arnav lists another person's phones")
        rows = await app.state.access.phones(
            person if person else (None if reaches_others(user) else user.id)
        )
        return [PhoneOut(**r, yours=r["user_id"] == user.id) for r in rows]

    @app.delete("/v1/devices/{device_id}", status_code=204)
    async def remove_phone(
        device_id: UUID, request: Request, user: Annotated[User, Depends(current_user)]
    ) -> None:
        """A person removes their own phone. Arnav can remove anyone's."""
        await remove_device(request, user, device_id, web=False)

    # --- notices and notification actions ---
    @app.post("/v1/notices/{notice_id}/actions/{action}")
    async def notice_action(
        notice_id: UUID, action: str, user: Annotated[User, Depends(current_user)]
    ) -> NoticeActionOut:
        """Act on a notification button (Done, In 1 hour, Office, Home, Off, Go in, Work from home).
        Approval notices have no buttons and actions on them are refused.
        Each action executes once idempotently.
        """
        notice = await app.state.access.get_notice(notice_id)
        if not notice or notice["user_id"] != user.id:
            raise HTTPException(404, "No such notice")
        norm_action = action.lower().replace("-", "_")
        if norm_action not in ACTIONS.get(notice["kind"], ()):  # approvals have no buttons at all
            raise HTTPException(400, "That button doesn't belong to this notice.")

        # one action per notice: a second, even a different one, runs nothing
        first_time = await app.state.access.record_notice_action(notice_id, norm_action, user.id)
        if not first_time:
            return NoticeActionOut(ok=True, action=action, notice_id=notice_id, already_acted=True)

        data = notice.get("action_data") or {}

        if not data.get("test"):
            if notice["kind"] == "reminder":
                reminder_id = UUID(data["reminder_id"]) if "reminder_id" in data else notice_id
                if norm_action == "done":
                    await app.state.reminders.done(user, reminder_id)
                elif norm_action in ("in_1_hour", "snooze", "in_1_hr"):
                    await app.state.reminders.snooze(user, reminder_id, 60)
                elif norm_action in ("accept", "decline"):
                    await app.state.reminders.accept(user, reminder_id, norm_action == "accept")
            elif notice["kind"] == "night_before":
                from datetime import timedelta

                now = app.state.clock()
                tomorrow = clk.today(now) + timedelta(days=1)
                if norm_action in ("office", "home", "off"):
                    await app.state.office.plan(user.id, tomorrow, norm_action)
            elif notice["kind"] == "running_late":
                now = app.state.clock()
                today = clk.today(now)
                if norm_action == "go_in":
                    await app.state.office.plan(user.id, today, "office")
                elif norm_action in ("work_from_home", "home"):
                    await app.state.office.plan(user.id, today, "home")

        return NoticeActionOut(ok=True, action=action, notice_id=notice_id, already_acted=False)

    @app.get("/v1/notices/settings")
    async def get_notice_settings(
        user: Annotated[User, Depends(current_user)],
    ) -> list[NoticeSettingOut]:
        stored = await app.state.access.get_notice_settings(user.id)
        kinds = ["reminder", "brief", "night_before", "running_late"]
        return [NoticeSettingOut(kind=k, channel=stored.get(k, "phone")) for k in kinds]

    @app.patch("/v1/notices/settings")
    @app.put("/v1/notices/settings")
    async def update_notice_settings(
        body: NoticeSettingsPatch, user: Annotated[User, Depends(current_user)]
    ) -> list[NoticeSettingOut]:
        for s in body.settings:
            await app.state.access.set_notice_setting(user.id, s.kind, s.channel)
        return await get_notice_settings(user)

    @app.post("/v1/notices/test")
    async def send_test_notice(
        user: Annotated[User, Depends(current_user)],
        kind: str = "reminder",
    ) -> NoticeSent:
        test_id = uuid4()
        if hasattr(app.state, "outbox") and app.state.outbox:
            await app.state.outbox.notify(
                user.id,
                kind,
                test_id,
                "This is a test notification from YETI.",
                action_data={"test": True},
            )
        return {"status": "sent", "notice_id": str(test_id)}

    # --- people (Arnav only) ---
    @app.get("/v1/people", dependencies=[Depends(require_owner)])
    async def people() -> list[PersonOut]:
        return [PersonOut(**p) for p in await app.state.access.people()]

    def dev_only() -> None:
        """Adds a person with no approval, so only the development stack has it. Invites are
        the real way in."""
        if not app.state.settings.dev_login_enabled:
            raise HTTPException(404, "Not Found")

    @app.post("/v1/people", dependencies=[Depends(dev_only), Depends(require_owner)])
    async def add_person(
        body: PersonIn,
        owner: Annotated[User, Depends(current_user)],
        idempotency_key: Annotated[str | None, Header()] = None,
    ) -> PersonOut:
        access: PgAccess = app.state.access
        if idempotency_key and (seen := await access.remembered(owner.id, idempotency_key)):
            return PersonOut(**seen[1])  # the first answer, not a second person
        person = User(
            uuid4(),
            body.display_name,
            body.role,
            app.state.settings.yeti_personality_default,
        )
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
    ) -> Asked:
        """Nothing changes until he approves it on his device (Q70)."""
        found = await existing_person(person_id)
        fields = body.model_dump(
            exclude_unset=True, exclude={"grants", "version"}, exclude_none=True
        )
        if ("role" in fields or body.grants is not None) and (
            body.version != PersonOut(**found).version
        ):
            raise HTTPException(
                409,
                f"{found['display_name']} changed since this page was loaded, so nothing was"
                " asked. Check and try again.",
            )
        grants = list(dict.fromkeys(body.grants)) if body.grants is not None else None
        # Stored as what to add and take away, not as a list: two changes can wait at once, and
        # approving one must not bring back what the other removed.
        have = set(found["grants"])
        add = sorted(set(grants) - have) if grants is not None else []
        remove = sorted(have - set(grants)) if grants is not None else []
        parts = []
        if "role" in fields:
            parts.append(f"role {found['role']} to {fields['role']}")
        if "email" in fields:
            parts.append(f"email to {fields['email']}")
        for words, areas in (("can now approve", add), ("can no longer approve", remove)):
            if areas:
                parts.append(f"{words}: {', '.join(a.replace('_', ' ') for a in areas)}")
        if not parts:
            raise HTTPException(400, "Nothing to change")
        summary = f"Change {found['display_name']}: {'; '.join(parts)}"
        given = {"person_id": str(person_id), "fields": fields, "add": add, "remove": remove}
        given |= {"user_id": str(owner.id), "version": PersonOut(**found).version}
        return await ask(app, owner, "change_person", summary, given)

    @app.delete("/v1/people/{person_id}", dependencies=[Depends(require_owner)])
    async def remove_person(
        person_id: UUID, owner: Annotated[User, Depends(current_user)]
    ) -> Asked:
        """Waits for his approval. Then the clock starts: nothing is deleted for 7 days, and
        `restore` undoes it."""
        name = (await existing_person(person_id))["display_name"]
        summary = f"Remove {name} from the house (their data is deleted in 7 days)"
        given = {"person_id": str(person_id), "user_id": str(owner.id)}
        return await ask(app, owner, "remove_person", summary, given)

    @app.get("/v1/people/removed", dependencies=[Depends(require_owner)])
    async def removed_people() -> list[RemovedPerson]:
        return [RemovedPerson(**r) for r in await app.state.removal.waiting()]

    restoring = asyncio.Lock()

    @app.post("/v1/people/{person_id}/restore", dependencies=[Depends(require_owner)])
    async def restore_person(
        person_id: UUID, owner: Annotated[User, Depends(current_user)]
    ) -> Asked:
        """Undo gives someone their access back, so it waits for his approval too (Q71)."""
        waiting = await app.state.removal.waiting()
        found = next((p for p in waiting if p["id"] == person_id), None)
        if found is None:
            raise HTTPException(404, "Nobody by that id is waiting to be deleted")
        name = found["display_name"]
        summary = f"Undo removing {name} (they get their access back)"
        given = {"person_id": str(person_id), "user_id": str(owner.id), "display_name": name}
        # A second tap gets the card already waiting. shortcut: the lock holds within one core
        # process; a second process would need a unique index instead.
        async with restoring:
            for card in await app.state.approvals.waiting(owner):
                action = card.action or {}
                if action.get("tool") == "restore_person" and action["input"] == given:
                    return Asked(approval_id=card.id)
            return await ask(app, owner, "restore_person", summary, given)

    @app.get("/v1/export")
    async def export(request: Request, response: Response) -> ExportOut:
        """Someone moving out takes their notes and memories: theirs alone, for the 7 days, and
        by their own sign-in. It is the one route that still answers them."""
        claims = await token_claims(request)
        account = await app.state.users.by_sub(claims.sub)
        if account is None:
            raise not_in_the_house("unknown")
        if account.removed_at is None:
            raise HTTPException(404, "Nothing to export: you are not moving out")
        if app.state.clock() >= deletes_at(account.removed_at):
            raise not_in_the_house("removed")
        user = account.user
        notes = []
        if user.role != "guest":  # guests have neither notes nor memory
            mine = await app.state.notes.visible_to(user)
            notes = [n for n in mine if n["author_id"] == user.id]
        try:
            facts = await app.state.memory.all_of(user) if app.state.memory else []
        except Exception:  # boundary: half an export would look like a whole one
            log.exception("An export could not read memory")
            raise HTTPException(503, "Memory can't be read right now. Try again.") from None
        response.headers["Content-Disposition"] = 'attachment; filename="yeti-export.json"'
        response.headers["Cache-Control"] = "no-store"
        return ExportOut(
            notes=[{k: n[k] for k in ExportNote.model_fields} for n in notes],
            memories=[
                ExportMemory(text=f.text, source=f.source, source_at=f.source_at) for f in facts
            ],
        )

    # --- location sharing: your own grants only ---
    def not_a_guest(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role == "guest" or user.id is None:
            raise HTTPException(403, "Guests have no location sharing")
        return user

    async def shares_of(user: User) -> Shares:
        everyone = {u.id: u for u in await app.state.users.all()}
        given = await app.state.location.store.grants_by(user.id)
        shared = {g["viewer_id"] for g in given}
        return Shares(
            shared_with=[
                ShareOut(
                    viewer_id=g["viewer_id"],
                    viewer_name=everyone[g["viewer_id"]].display_name,
                    created_at=g["created_at"],
                )
                for g in given
                if g["viewer_id"] in everyone
            ],
            could_share_with=[
                Candidate(id=u.id, display_name=u.display_name)
                for u in everyone.values()
                if u.id != user.id and u.role != "guest" and u.id not in shared
            ],
        )

    @app.get("/v1/location/shares")
    async def location_shares(user: Annotated[User, Depends(not_a_guest)]) -> Shares:
        return await shares_of(user)

    @app.post("/v1/location/shares")
    async def location_share(body: ShareIn, user: Annotated[User, Depends(not_a_guest)]) -> Shares:
        """Share your location with one person. ponytail: your signed-in request is the approval;
        the passkey step comes with the phone app."""
        viewer = await app.state.users.by_id(body.viewer_id)
        if viewer is None or viewer.id == user.id:
            raise HTTPException(404, "No such person")
        if viewer.role == "guest":
            raise HTTPException(400, "Guests can't be given a location")
        await app.state.location.store.grant(user.id, viewer.id)
        return await shares_of(user)

    @app.delete("/v1/location/shares/{viewer_id}")
    async def location_unshare(
        viewer_id: UUID, user: Annotated[User, Depends(not_a_guest)]
    ) -> Shares:
        await app.state.location.store.withdraw(user.id, viewer_id)  # at once, and only yours
        return await shares_of(user)

    @app.get("/v1/location/people")
    async def location_people(user: Annotated[User, Depends(not_a_guest)]) -> list[SharedLocation]:
        seen = await app.state.location.people(user, app.state.chat.clock())
        return [SharedLocation(**asdict(s)) for s in seen]

    # --- reminders, timers and lists: yours, and the house's ---
    def reminder_out(r: Reminder, user: User) -> ReminderOut:
        return ReminderOut(
            id=r.id, text=r.text, status=r.status, due_at=r.due_at, repeats=bool(r.rrule),
            place=r.zone, event=r.zone_event, for_house=r.owner_id is None,
            mine=r.owner_id == user.id, created_by_you=r.created_by == user.id,
            delivered_at=r.delivered_at,
        )  # fmt: skip

    @app.get("/v1/reminders")
    async def list_reminders(user: Annotated[User, Depends(not_a_guest)]) -> list[ReminderOut]:
        return [reminder_out(r, user) for r in await app.state.reminders.for_user(user)]

    @app.post("/v1/reminders", status_code=201)
    async def add_reminder(
        body: ReminderIn, user: Annotated[User, Depends(not_a_guest)]
    ) -> ReminderOut:
        r = await app.state.reminders.create(
            user, body.text, at=body.when, repeat=body.repeat, zone=body.place,
            event=body.event, person=body.person,
        )  # fmt: skip
        return reminder_out(r, user)

    @app.patch("/v1/reminders/{reminder_id}")
    async def act_on_reminder(
        reminder_id: UUID, body: ReminderAct, user: Annotated[User, Depends(not_a_guest)]
    ) -> ReminderOut:
        service: Reminders = app.state.reminders
        match body.action:
            case "snooze":
                r = await service.snooze(user, reminder_id, body.minutes)
            case "done":
                r = await service.done(user, reminder_id)
            case _:
                r = await service.accept(user, reminder_id, body.action == "accept")
        return reminder_out(r, user)

    @app.delete("/v1/reminders/{reminder_id}")
    async def cancel_reminder(
        reminder_id: UUID, user: Annotated[User, Depends(not_a_guest)]
    ) -> ReminderOut:
        return reminder_out(await app.state.reminders.cancel(user, reminder_id), user)

    @app.get("/v1/timers")
    async def list_timers(user: Annotated[User, Depends(not_a_guest)]) -> list[TimerOut]:
        return [TimerOut(**asdict(t)) for t in await app.state.timers.of(user.id)]

    @app.post("/v1/timers", status_code=201)
    async def start_timer(body: TimerIn, user: Annotated[User, Depends(not_a_guest)]) -> TimerOut:
        t = new_timer(user.id, body.label, datetime.now(UTC), round(body.minutes * 60))
        await app.state.timers.add(t)
        return TimerOut(**asdict(t))

    @app.delete("/v1/timers/{timer_id}", status_code=204)
    async def cancel_timer(timer_id: UUID, user: Annotated[User, Depends(not_a_guest)]) -> None:
        """Product spec, "Reminders and timers": cancelling is yours to do, and only your own."""
        if not await app.state.timers.cancel(user.id, timer_id):
            raise HTTPException(404, "No such timer")  # someone else's looks the same as not there

    @app.get("/v1/lists")
    async def lists(user: Annotated[User, Depends(not_a_guest)]) -> list[ListOut]:
        places = {
            r.list_id: r.zone
            for r in await app.state.reminders.for_user(user)
            if r.list_id and r.zone and r.status == "scheduled"
        }
        return [
            ListOut(
                id=row.id, name=row.name, shared=row.shared, place=places.get(row.id),
                items=[ItemOut(id=i.id, text=i.text, done=i.done) for i in items],
            )
            for row, items in await app.state.lists.mine(user)
        ]  # fmt: skip

    @app.post("/v1/lists/{list_id}/items", status_code=201)
    async def add_list_item(
        list_id: UUID, body: ItemIn, user: Annotated[User, Depends(not_a_guest)]
    ) -> Added:
        await app.state.lists.add_for_app(user, list_id, body.text)
        return {"added": True}

    @app.patch("/v1/lists/items/{item_id}")
    async def tick_list_item(
        item_id: UUID, body: ItemPatch, user: Annotated[User, Depends(not_a_guest)]
    ) -> Ticked:
        await app.state.lists.tick(user, item_id, body.done)
        return {"done": body.done}

    @app.delete("/v1/lists/items/{item_id}")
    async def delete_list_item(
        item_id: UUID, user: Annotated[User, Depends(not_a_guest)]
    ) -> Deleted:
        return await app.state.lists.delete_for_app(
            user, item_id, app.state.approvals, app.state.users
        )

    # --- home control and rooms ---
    class HomeActionRequest(BaseModel):
        action: str
        name: str
        brightness: StrictInt | None = None  # ranges are checked by the connector
        color: str | None = None
        temperature: StrictInt | None = None

    class RoomPrivacyRequest(BaseModel):
        private_to: UUID | None = None

    class RoomAccessRequest(BaseModel):
        user_id: UUID

    def home_service(user: User) -> HomeService:
        creds, registry = app.state.credentials, app.state.registry
        home = factory.home_assistant(
            registry,
            creds,
            app.state.settings.fake_tool_delay_ms,
            room_store=app.state.rooms,
            house=app.state.fake_house,
        )
        return HomeService(home, app.state.rooms)

    @app.get("/v1/home/people")
    async def home_people(user: Annotated[User, Depends(current_user)]) -> list[PersonName]:
        """Who can be put in a room: names only, for the people who can edit a room's list."""
        if user.role == "guest":
            raise HTTPException(403, policy.NOT_ALLOWED)
        return [
            {"id": str(p.id), "display_name": p.display_name, "role": p.role}
            for p in await app.state.users.all()
            if p.role != "guest"
        ]

    @app.get("/v1/home/rooms")
    async def get_home_rooms(user: Annotated[User, Depends(current_user)]) -> list[RoomOut]:
        return [RoomOut(**r) for r in await home_service(user).rooms_for(user)]

    @app.post("/v1/home/actions")
    async def post_home_action(
        body: HomeActionRequest, user: Annotated[User, Depends(current_user)]
    ) -> HomeActionOut:
        """The Home screen's buttons. They go through the same rules as chat: a lock, a garage
        close or an arm waits for Arnav's approval, and an unlock, open or disarm is refused."""
        service = home_service(user)
        light = body.model_dump(include={"brightness", "color", "temperature"}, exclude_none=True)
        tool, arguments = service.tool_for(body.action, body.name, **light)
        call = Call("home-assistant", tool, arguments)

        async def logged(result: str, text: str) -> None:
            risk = policy.risk_of(call)
            await app.state.access.log_call(None, call, risk, result, text[:500], 0, None)

        try:
            result = await service.execute_action(user, body.action, body.name, **light)
        except NeedsApproval as need:
            ask = policy.decide(user, call, Risk.SENSITIVE, own=need.own)
            owner = await app.state.users.by_role("owner")
            if ask.verdict != "ask" or owner is None:
                raise Refused(ask.reason or "There is nobody who can approve that.") from None
            approver = policy.approver_of(user, owner, ask.category)
            approval = await app.state.approvals.request(
                user, approver, ask.category, None, need, area=ask.area
            )
            await app.state.access.log_call(
                None, call, Risk.SENSITIVE, "pending_approval", need.summary[:500], 0, approval.id
            )
            return {
                "text": waiting_reply(user, approver),
                "fake": False,
                "waiting_approval": True,
                "approval_id": str(approval.id),
            }
        except Refused as err:
            await logged("denied", str(err))
            raise
        except ConnectorError as err:
            await logged("error", str(err))
            raise HTTPException(502, str(err)) from None
        await logged("ok", result.text)
        return {"text": result.text, "fake": result.fake, "waiting_approval": False}

    # --- media (Sherpa) ---
    class MediaRequest(BaseModel):
        kind: Literal[*KINDS]  # type: ignore[valid-type]
        ref: Annotated[str, Field(min_length=1, max_length=200)]
        format: Literal["ebook", "audiobook"] | None = None
        query: Annotated[str, Field(max_length=200)] | None = None

    def sherpa_for(user: User) -> Sherpa:
        if not policy.may_use(user.role, "media"):
            raise HTTPException(403, policy.NOT_ALLOWED)
        media = media_for(user)
        if media is None:
            raise HTTPException(404, "Media isn't set up.")
        return media

    async def sherpa_call(coro):
        try:
            return await coro
        except (Refused, Said):
            raise
        except ConnectorError as err:
            raise HTTPException(502, str(err)) from None

    @app.get("/v1/media/search")
    async def media_search(
        kind: str, q: Annotated[str, Field(min_length=1, max_length=200)],
        user: Annotated[User, Depends(current_user)],
    ) -> MediaSearch:  # fmt: skip
        return {"results": await sherpa_call(sherpa_for(user).search(user, kind, q))}

    @app.get(
        "/v1/media/poster",
        response_class=Response,
        responses={200: {"content": {"image/*": {}}}},
    )
    async def media_poster(
        url: Annotated[str, Query(max_length=1000)], user: Annotated[User, Depends(current_user)]
    ) -> Response:
        """A search result's poster, through core."""
        fake = sherpa_for(user).fake  # 403 or 404 as the other media routes answer
        posters = app.state.fake_posters if fake else app.state.posters
        picture, kind = await sherpa_call(posters.get(url))
        return Response(
            picture,
            media_type=kind,
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post("/v1/media/requests", status_code=201)
    async def media_request(
        body: MediaRequest, user: Annotated[User, Depends(current_user)]
    ) -> MediaRequested:
        sherpa = sherpa_for(user)
        call = Call("media", "RequestMedia", {"kind": body.kind, "ref": body.ref})
        row = await sherpa_call(
            sherpa.request(user, body.kind, body.ref, format=body.format, query=body.query)
        )
        await app.state.access.log_call(
            None,
            call,
            Risk.WRITE,
            "ok",
            f"{row.get('title')} for {user.display_name}"[:500],
            0,
            None,
        )
        return {"request": row, "fake": sherpa.fake}

    @app.get("/v1/media/requests")
    async def media_requests(user: Annotated[User, Depends(current_user)]) -> MediaRequests:
        sherpa = sherpa_for(user)
        return {"requests": await sherpa_call(sherpa.mine(user)), "fake": sherpa.fake}

    @app.get("/v1/media/downloads")
    async def media_downloads(user: Annotated[User, Depends(current_user)]) -> MediaDownloads:
        sherpa = sherpa_for(user)
        return {"downloads": await sherpa_call(sherpa.downloads(user)), "fake": sherpa.fake}

    @app.get("/v1/media/space")
    async def media_space(user: Annotated[User, Depends(current_user)]) -> MediaSpace:
        if not policy.may_use(user.role, "media-admin"):
            raise HTTPException(403, policy.NOT_ALLOWED)
        sherpa = sherpa_for(user)
        return {**await sherpa_call(sherpa.space(user)), "fake": sherpa.fake}

    async def room_out(room) -> dict:
        return {
            "id": str(room.id),
            "ha_area_id": room.ha_area_id,
            "name": room.name,
            "private_to": str(room.private_to) if room.private_to else None,
            "access": [str(u) for u in await app.state.rooms.access_of(room.id)],
        }

    @app.patch("/v1/home/rooms/{room_id}", dependencies=[Depends(require_owner)])
    async def set_room_privacy(room_id: UUID, body: RoomPrivacyRequest) -> RoomRef:
        updated = await make_private(app.state.rooms, app.state.users, room_id, body.private_to)
        if not updated:
            raise HTTPException(404, "Room not found")
        return await room_out(updated)

    async def room_editor(room_id: UUID, user: User):
        """The person a room is private to, or Arnav for any room, may change who else is in it."""
        room = await app.state.rooms.get_room(room_id)
        if not room:
            raise HTTPException(404, "Room not found")
        if not reaches_others(user) and user.id != room.private_to:
            raise HTTPException(403, policy.NOT_ALLOWED)
        return room

    @app.put("/v1/home/rooms/{room_id}/access")
    async def add_room_access(
        room_id: UUID, body: RoomAccessRequest, user: Annotated[User, Depends(current_user)]
    ) -> RoomRef:
        room = await room_editor(room_id, user)
        if room.private_to is None:
            raise HTTPException(400, "That room is shared, so everyone is already in it.")
        if not await app.state.users.by_id(body.user_id):
            raise HTTPException(404, "No such person")
        await app.state.rooms.add_access(room_id, body.user_id)
        return await room_out(room)

    @app.delete("/v1/home/rooms/{room_id}/access/{person_id}")
    async def remove_room_access(
        room_id: UUID, person_id: UUID, user: Annotated[User, Depends(current_user)]
    ) -> RoomRef:
        room = await room_editor(room_id, user)
        await app.state.rooms.remove_access(room_id, person_id)
        return await room_out(room)

    # --- zone changes: Home Assistant's webhook, and a dev stand-in for it ---
    async def zone_changed(person: str, zone: str, event: str, at: datetime | None, source: str):
        when = at or datetime.now(UTC)
        who, new = await app.state.location.record(
            person, zone, event, when if when.tzinfo else when.replace(tzinfo=UTC), source
        )
        fired = 0
        if new:  # a retried webhook finds the row there and fires nothing
            now = app.state.reminders.clock()
            fired = await app.state.delivery.place(who.id, zone, event_of(event) or "", now)
            await app.state.mornings.zone(who, zone, event_of(event) or "", now)
        return ZoneOut(recorded=new, fired=fired)

    def check_ha_secret(authorization: str | None) -> None:
        expected = app.state.settings.ha_webhook_secret
        if not expected:
            raise HTTPException(404, "Not found")
        given = (authorization or "").removeprefix("Bearer ")
        if not hmac.compare_digest(given.encode(), expected.encode()):
            raise HTTPException(401, "Wrong secret")

    @app.post("/v1/webhooks/ha")
    async def ha_webhook(
        body: ZoneIn, authorization: Annotated[str | None, Header()] = None
    ) -> ZoneOut:
        """Home Assistant's `rest_command`. Off until HA_WEBHOOK_SECRET is set. A shared secret in
        the Authorization header, the way the Discord service token is."""
        check_ha_secret(authorization)
        return await zone_changed(body.person, body.zone, body.event, body.at, "ha_companion")

    @app.post("/v1/webhooks/ha/phone")
    async def phone_webhook(
        body: PhoneSignal, authorization: Annotated[str | None, Header()] = None
    ) -> PhoneSeen:
        """A phone signal from the Companion app: the charger, Sleep Focus, and whether the phone is
        on the home Wi-Fi (yes or no). The Wi-Fi's name is never sent, and a body that carries any
        field not listed here is refused."""
        check_ha_secret(authorization)
        who = await app.state.location._known(body.person)  # noqa: SLF001
        if who is None:
            raise HTTPException(404, "Unknown person")
        now = body.at or app.state.clock()
        got = await app.state.mornings.phone(who, body.signal, now, body.wifi_home)
        return {"state": got.state if got else None}

    @dev.post("/v1/dev/zone")
    async def dev_zone(
        body: DevZoneIn,
        request: Request,
        x_dev_user: Annotated[str | None, Header()] = None,
    ) -> ZoneOut:
        """Development only: the signed-in dev person arrives at or leaves a zone, as if the phone
        said so. It does not exist in production."""
        if not app.state.settings.dev_login_enabled:
            raise HTTPException(404, "Not found")
        user = await current_user(request, x_dev_user)
        return await zone_changed(user.display_name, body.zone, body.event, None, "dev_simulator")

    # --- notes: your own, and the house's ---
    @app.get("/v1/notes")
    async def list_notes(user: Annotated[User, Depends(not_a_guest)]) -> list[NoteOut]:
        return [await note_out(n, user) for n in await app.state.notes.visible_to(user)]

    async def may_delete_shared(user: User) -> bool:
        return reaches_others(user) or "shared_notes" in await app.state.access.grants_of(user.id)

    async def note_out(n: dict, user: User) -> NoteOut:
        mine = n["author_id"] == user.id
        fields = {k: n[k] for k in NoteOut.model_fields if k not in ("mine", "can_delete")}
        return NoteOut(
            **fields,
            mine=mine,
            can_delete=mine or (n["scope"] == "shared" and await may_delete_shared(user)),
        )

    @app.get("/v1/notes/{note_id}")
    async def get_note(note_id: UUID, user: Annotated[User, Depends(not_a_guest)]) -> NoteOut:
        """Product spec, Notes: a personal note is read only by its author, a shared one by the
        household. Anyone else gets the same 404 as for a note that is not there."""
        note = await app.state.notes.read(user, note_id)
        if note is None:
            raise HTTPException(404, "No such note")
        return await note_out(note, user)

    @app.post("/v1/notes", status_code=201)
    async def add_note(body: NoteIn, user: Annotated[User, Depends(not_a_guest)]) -> NoteOut:
        if body.scope == "shared" and not (await shares_notes(user)):
            raise HTTPException(403, "You need Arnav's permission to write shared notes")
        return await note_out(
            await app.state.notes.add(user, body.body, body.title, body.scope), user
        )

    @app.patch("/v1/notes/{note_id}")
    async def change_note(
        note_id: UUID, body: NotePatch, user: Annotated[User, Depends(not_a_guest)]
    ) -> NoteOut:
        if body.scope == "shared" and not (await shares_notes(user)):
            raise HTTPException(403, "You need Arnav's permission to write shared notes")
        seen = await app.state.notes.read(user, note_id)
        if seen is None:
            raise HTTPException(404, "No such note")  # another's personal note looks the same
        if seen["author_id"] != user.id:  # a shared note: everyone reads it, few change it
            if not (body.deleted and await may_delete_shared(user)):
                raise HTTPException(403, "Only its author edits a shared note")
            await app.state.notes.delete_shared(user, note_id)
            return await note_out(dict(seen, deleted_at=datetime.now(UTC)), user)
        note = await app.state.notes.edit(
            user, note_id, title=body.title, body=body.body, scope=body.scope, deleted=body.deleted
        )
        if note is None:
            raise HTTPException(404, "No such note")
        return await note_out(note, user)

    # --- memory: your own bank only ---
    def memory_of() -> Memory:
        if app.state.memory is None:
            raise HTTPException(404, "Memory is not switched on")
        return app.state.memory

    @app.get("/v1/memories")
    async def list_memories(user: Annotated[User, Depends(not_a_guest)]) -> list[MemoryOut]:
        if app.state.memory is None:
            return []
        return [memory_out(f) for f in await app.state.memory.list_for(user)]

    def memory_out(f: Fact) -> MemoryOut:
        return MemoryOut(
            id=f.id, text=f.text, data_class=f.tag, source=f.source,
            source_at=date.fromisoformat(f.source_at) if f.source_at else None,
        )  # fmt: skip

    async def own_fact(user: User, memory_id: str):
        fact = next((f for f in await memory_of().list_for(user) if f.id == memory_id), None)
        if fact is None:
            raise HTTPException(404, "No such memory")
        return fact

    @app.patch("/v1/memories/{memory_id}")
    async def change_memory(
        memory_id: str, body: MemoryPatch, user: Annotated[User, Depends(not_a_guest)]
    ) -> MemoryOut:
        fact = await own_fact(user, memory_id)
        await memory_of().retain(
            user, body.text, document_id=memory_id, tag=fact.tag,
            source=fact.source, source_at=fact.source_at,
        )  # fmt: skip
        return memory_out(replace(fact, text=body.text.strip()))

    @app.delete("/v1/memories/{memory_id}")
    async def forget_memory(
        memory_id: str, user: Annotated[User, Depends(not_a_guest)]
    ) -> Forgotten:
        await own_fact(user, memory_id)
        await memory_of().forget(user, memory_id)
        return {"forgotten": True}

    # --- proposals: changes to Arnav's notes, only he decides ---
    @app.get("/v1/proposals", dependencies=[Depends(require_owner)])
    async def list_proposals() -> list[ProposalOut]:
        store = app.state.vault.proposals
        rows = await store.open() + await store.recent(20)
        return [ProposalOut(**{k: r[k] for k in ProposalOut.model_fields}) for r in rows]

    @app.post("/v1/proposals/{proposal_id}/decision", dependencies=[Depends(require_owner)])
    async def decide_proposal(proposal_id: UUID, body: ProposalDecision) -> ProposalOut:
        try:
            row = await app.state.vault.decide(proposal_id, body.decision == "approve")
        except Gone:
            raise HTTPException(404, "No open proposal with that id") from None
        except Conflict as err:
            raise HTTPException(409, str(err)) from None
        return ProposalOut(**{k: row[k] for k in ProposalOut.model_fields})

    @app.get("/v1/health/connectors", dependencies=[Depends(require_owner)])
    async def connectors() -> list[ConnectorState]:
        registry: Registry = app.state.registry
        return [ConnectorState(**row) for row in registry.public()]

    @app.post("/v1/admin/credentials/reload", dependencies=[Depends(require_owner)])
    async def reload_credentials() -> Reloaded:
        await refresh(app)
        creds = app.state.credentials
        return Reloaded(source=creds.source, items=list(creds.names))

    app.include_router(make_router(app))
    app.include_router(home_routines_router(app))
    app.include_router(wardrobe_router(app))
    app.include_router(invites_router(app))
    app.include_router(house_router(app))
    app.include_router(google_router(app))
    app.include_router(voice_router(app))
    return app


def __getattr__(name: str) -> FastAPI:  # `uvicorn yeti.main:app`, built only when asked for
    if name == "app":
        return create_app()
    raise AttributeError(name)
