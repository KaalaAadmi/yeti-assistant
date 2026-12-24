"""One chat turn: the person's message in, the reply streamed out, the turn stored.

The model gets only the tools the registry offers, and every call goes through the gate (policy
check, approval, command log) before its connector.
"""

import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit
from uuid import UUID, uuid4  # ponytail: uuid4, not the spec's UUIDv7 (3.13 has none)
from zoneinfo import ZoneInfo

from pydantic_ai import Agent, AgentRunResultEvent, OutputTokenLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)

from yeti import policy, voice
from yeti.auth import User
from yeti.calendar_tools import register as register_calendar
from yeti.closing import BODY
from yeti.connectors.base import ConnectorError, Risk, ToolResult, TurnContext
from yeti.connectors.email import Email
from yeti.connectors.home_assistant import COLOURS, HomeAssistant
from yeti.connectors.registry import Registry
from yeti.connectors.sherpa import Sherpa
from yeti.connectors.web import Web, strip_links, typed_links, urls_in
from yeti.daily import Daily, register
from yeti.gate import Gate, Pending
from yeti.live import Live, MemoryBus, RequestStatus, StatusStore
from yeti.location import Location
from yeti.media import register as register_media
from yeti.models import FAST, PRIVATE, failure_reply, role_for
from yeti.office_tools import register as register_office
from yeti.policy import Call
from yeti.prompts import Prompts, allowed, default_prompts
from yeti.routine_tools import register as register_routines
from yeti.wardrobe import register as register_wardrobe
from yeti.web import register as register_web

if TYPE_CHECKING:  # notes imports db, and db imports this module
    from yeti.memory import Memory
    from yeti.notes import Notes
    from yeti.vault import Vault

log = logging.getLogger(__name__)

NOT_SET_UP_REPLY = "Chat isn't set up on this server yet."
HISTORY_TURNS = 10
HOUSE_TIMEZONE = ZoneInfo("Europe/Dublin")
DATA_CLASSES = ("public", "personal", "private")


@dataclass(frozen=True)
class StoredTurn:
    input_text: str
    reply_text: str | None
    used_fake_data: bool
    created_at: datetime
    read_web: bool = False  # the turn read web content, so its reply may carry some
    data_class: str | None = None  # of the finished turn


class ChatStore(StatusStore, Protocol):
    async def conversation_owned_by(self, conversation_id: UUID, user: User) -> bool: ...
    async def new_conversation(self, user: User, channel: str) -> UUID: ...
    async def recent_turns(self, conversation_id: UUID, limit: int) -> list[StoredTurn]: ...
    async def begin_turn(
        self, turn_id: UUID, conversation_id: UUID, user: User, channel: str, text: str
    ) -> None: ...
    async def finish_turn(self, turn_id: UUID, outcome: "Outcome") -> None: ...
    async def conversations(self, user: User) -> list[dict]: ...
    async def history(self, conversation_id: UUID) -> list[dict]: ...


class ModelSource(Protocol):
    def model(self, role: str): ...


@dataclass
class Outcome:
    reply: str = ""
    status: str = "error"  # a turn that never finished stays "error"
    role: str = FAST
    data_class: str = "public"
    used_fake_data: bool = False
    timings_ms: dict[str, int] = field(default_factory=dict)
    tokens_in: int | None = None
    tokens_out: int | None = None
    spoken: str | None = None  # what is said aloud on voice; the full `reply` goes to the app
    read_a_result: bool = False  # a tool answered earlier this turn: its text may hold an order
    read_web: bool = False  # web content was read this turn (searched or fetched)
    web_in_input: bool = False  # an earlier turn the model still sees read web content
    web_used: dict[str, int] = field(default_factory=dict)  # this turn's searches and fetches
    links: set[str] = field(default_factory=set)  # addresses the answer may carry (see `release`)
    sent: int = 0  # how much of `reply` the client has already been sent
    cut_off: bool = False  # the model hit its output limit mid-reply: what streamed is kept
    prompt_versions: dict[str, str] = field(default_factory=dict)  # prompt file -> short hash
    error: Exception | None = None  # why a turn failed, for the eval runner; never stored or shown
    cards: list[dict] = field(default_factory=list)  # sent after the reply; never stored
    found: list[tuple[str, str]] = field(default_factory=list)  # web pages the tools returned
    sources: list[dict] = field(default_factory=list)  # {title, url}: the chips under the answer

    def show(self, card: dict) -> None:
        """A newer card for the same routine replaces the one it withdrew."""
        rid = card.get("routine_id")
        self.cards = [c for c in self.cards if rid is None or c.get("routine_id") != rid] + [card]

    def touch(self, data_class: str) -> None:
        if DATA_CLASSES.index(data_class) > DATA_CLASSES.index(self.data_class):
            self.data_class = data_class


MAX_SOURCES = 5


def sources_of(reply: str, found: list[tuple[str, str]]) -> list[dict]:
    """The pages to show under an answer: the ones it cites, else the ones it read. http(s) only."""
    pages = {}
    for title, url in found:
        if url.startswith(("http://", "https://")):
            try:
                pages[url] = title or urlsplit(url).netloc
            except ValueError:  # search results are untrusted: an address may not even parse
                pass
    written = urls_in(reply)  # compared whole: a home page is not cited by a story under it
    cited = [u for u in pages if urls_in(u) & written]
    return [{"title": pages[u], "url": u} for u in (cited or list(pages))[:MAX_SOURCES]]


class Escalate(Exception):
    """A tool returned private data on a cloud role. Nothing of it was handed to the model."""


class ApprovalStop(Exception):
    """A tool is waiting for an approval. Ends the turn; `reply` says who approves and `spoken` is
    the same for the ear."""

    def __init__(self, reply: str, spoken: str = ""):
        super().__init__(reply)
        self.reply, self.spoken = reply, spoken


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def now_text(moment: datetime) -> str:
    """`Friday 20 November 2026, 18:42 (Europe/Dublin)`, as the prompts README shows it."""
    return f"{moment:%A} {moment.day} {moment:%B %Y, %H:%M} (Europe/Dublin)"


def release(out: Outcome) -> str:
    """The text held back since a web read, with every address that no tool result or message of
    this turn contained removed. It replaces the held text in `out.reply`, so what is stored and
    said aloud is the same as what the app shows."""
    clean = strip_links(out.reply[out.sent :], out.links)
    out.reply = out.reply[: out.sent] + clean
    out.sent = len(out.reply)
    return clean


def _history(turns: list[StoredTurn]) -> list[ModelMessage]:
    messages: list[ModelMessage] = []
    for t in turns:
        if t.reply_text:
            messages.append(ModelRequest(parts=[UserPromptPart(t.input_text)]))
            messages.append(ModelResponse(parts=[TextPart(t.reply_text)]))
    return messages


@dataclass(frozen=True)
class Brain:
    """What YETI knows: the vault (owner only), household notes and memory. Each is None when it
    is not on offer to this person. `can_share`: may this person write a shared note."""

    vault: "Vault | None" = None
    notes: "Notes | None" = None
    memory: "Memory | None" = None
    can_share: bool = True


class ChatService:
    def __init__(
        self, store: ChatStore, models: ModelSource | None, gate: Gate, live: Live | None = None
    ):
        self.store, self.models, self.gate = store, models, gate
        self.home_routines = None  # set where the daily stores are built
        self.wardrobe = None  # set there too
        self.prompts: Prompts = default_prompts()
        self.clock: Callable[[], datetime] = lambda: datetime.now(HOUSE_TIMEZONE)
        self.live = live or Live(MemoryBus())  # tests and tools that don't watch

    async def _brief(self, out: Outcome, reply: str) -> str:
        """The model's reply as it can be said aloud. A reply that fits is said as it is. A longer
        one is summarised by the role that wrote it (so a private turn stays on `yeti-private`),
        and when that fails or is itself too long, all that is said is that the details are in the
        app. Nothing is ever cut off mid-answer."""
        if not reply or voice.fits(reply):
            return reply
        summary = ""
        if self.models is not None:
            try:
                prompt = self.prompts.render("voice-summary", {"reply": reply})
                result = await Agent(self.models.model(out.role)).run(prompt)
                summary = " ".join(result.output.split())
            except Exception as exc:  # boundary: a failed summary is the fixed line, not an error
                log.warning("Voice summary failed on %s: %s", out.role, type(exc).__name__)
        if not voice.fits(summary):
            return voice.IN_THE_APP
        if voice.sentences(summary) == 1 and voice.fits(f"{summary} {voice.IN_THE_APP}"):
            summary = f"{summary} {voice.IN_THE_APP}"
        marked = reply.rstrip().rstrip(".!").endswith(voice.DEMO)
        return f"{summary} {voice.DEMO}" if marked and voice.DEMO not in summary else summary

    async def _spoken(self, out: Outcome, notice: str, approval: str) -> str:
        answer = approval or await self._brief(out, out.reply.strip())
        if not notice:
            return answer
        both = f"{voice.NOTICE_SHORT} {answer}"
        return both if voice.fits(both) else voice.NOTICE_SPOKEN

    async def open_conversation(
        self, user: User, conversation_id: UUID | None, channel: str
    ) -> UUID:
        """Raises LookupError when the conversation is not this person's."""
        if conversation_id is None:
            return await self.store.new_conversation(user, channel)
        if not await self.store.conversation_owned_by(conversation_id, user):
            raise LookupError(conversation_id)
        return conversation_id

    def _agent(
        self,
        user: User,
        role: str,
        out: Outcome,
        turn_id: UUID,
        status: RequestStatus,
        registry: Registry,
        home: HomeAssistant | None,
        email: Email | None,
        location: Location | None,
        brain: Brain | None,
        home_tools: list[str],
        instructions: str,
        daily: Daily | None = None,
        channel: str = "web",
        media: Sherpa | None = None,
        web: Web | None = None,
        message: str = "",
        dm: bool = False,
        images: tuple[str, ...] = (),
    ) -> Agent:
        agent = Agent(self.models.model(role), instructions=instructions)  # type: ignore[union-attr]

        async def through(
            call: Call,
            connector_call: Callable[[], Awaitable[ToolResult]],
            precheck: Callable[[], Awaitable[None]] | None = None,
        ) -> str:
            started = time.monotonic()
            read = policy.risk_of(call) == Risk.READ
            await status.tool_started(read)
            try:
                result = await self.gate.run(
                    user,
                    turn_id,
                    call,
                    connector_call,
                    after_read=out.read_a_result,
                    after_web=out.read_web or out.web_in_input,
                    precheck=precheck,
                    said_links=typed_links(message),
                )
            except Pending as wait:
                log.info("Turn %s stopped for approval", turn_id)  # the summary names people
                out.status = "awaiting_approval"
                await status.set("waiting_approval")
                raise ApprovalStop(wait.reply, wait.spoken) from None
            except ConnectorError as err:  # messages on these are safe to show
                return str(err)
            finally:
                await status.tool_finished(read)
                out.timings_ms["tools"] = out.timings_ms.get("tools", 0) + int(
                    (time.monotonic() - started) * 1000
                )
            if result.private:
                out.touch("private")
                if out.role != PRIVATE:
                    raise Escalate
            if call.server == "web":
                out.read_web = True
            else:
                out.touch("personal")
                out.read_web |= result.outside  # an invite's words are as untrusted as a page's
            out.read_a_result = True
            out.links |= urls_in(result.text)
            out.found += result.sources
            out.used_fake_data |= result.fake
            return result.render()  # the model sees "(demo data)" and the prompt says what to do

        if home and registry.offers("home-assistant", Risk.WRITE):

            @agent.tool_plain(
                name="home_assistant",
                description=(
                    "Control or read the home. `tool` is one of these, with its arguments: "
                    f"{'; '.join(home_tools)}. Pass `arguments` as an object with exactly those "
                    'names. A device is named in words, for example {"name": "garage lights"}. '
                    "HassLightSet takes brightness 0 to 100, temperature 2500 to 6500 (kelvin) "
                    f"or color, one of: {', '.join(sorted(COLOURS))}. It cannot fade."
                ),
            )
            async def home_assistant(tool: str, arguments: dict | None = None) -> str:
                call = Call("home-assistant", tool, arguments or {})
                return await through(
                    call,
                    lambda: home.call(tool, arguments, user=user),
                    precheck=lambda: home.check(tool, arguments, user=user),
                )

        if email and registry.offers("email", Risk.SENSITIVE):

            @agent.tool_plain(
                name="send_email",
                description="Email a person in the house. Takes a person's name, never an address.",
            )
            async def send_email(person: str, subject: str, body: str) -> str:
                ctx = TurnContext(turn_id, out.data_class == "private", user.id)
                call = Call("email", "send_email", dict(person=person, subject=subject, body=body))
                return await through(call, lambda: email.send(ctx, person, subject, body))

        if location:

            @agent.tool_plain(
                name="location",
                description=(
                    "Where a person is: their current zone and today's arrivals and departures. "
                    "`person` is your own name or someone's name. It only answers for a person "
                    "who has shared their location with the asker."
                ),
            )
            async def where_is(person: str = "me") -> str:
                call = Call("location", "GetLocation", {"person": person})
                return await through(call, lambda: location.ask(user, person, self.clock()))

            @agent.tool_plain(
                name="share_location",
                description=(
                    "Share the asker's own location with one person in the house. This only asks "
                    "for the asker's approval in their app; nothing is shared until they approve."
                ),
            )
            async def share_location(person: str) -> str:
                call = Call("location", "ShareLocation", {"person": person})
                return await through(call, lambda: location.request_share(user, person))

            @agent.tool_plain(
                name="stop_sharing_location",
                description="Stop sharing the asker's own location with one person, at once.",
            )
            async def stop_sharing_location(person: str) -> str:
                call = Call("location", "WithdrawLocation", {"person": person})
                return await through(call, lambda: location.withdraw(user, person))

        if daily:
            register(
                agent, daily, user, through, self.clock,
                quiet=channel == "discord",  # a shared channel: private words never go there
                reminders=policy.may_use(user.role, "reminders"),
                lists=policy.may_use(user.role, "lists"),
            )  # fmt: skip
        if daily and daily.office and policy.may_use(user.role, "office"):
            register_office(agent, daily, user, through, self.clock)
        if self.home_routines and home and policy.may_use(user.role, "routines"):
            register_routines(
                agent, self.home_routines, user, through, turn_id,
                lambda: out.read_a_result, out.show,
            )  # fmt: skip
        if self.wardrobe and policy.may_use(user.role, "wardrobe"):

            def private() -> None:
                """Before anything runs, so the Engine is asked once, on the private turn."""
                out.touch("private")
                if out.role != PRIVATE:
                    raise Escalate

            register_wardrobe(
                agent, self.wardrobe, user, through, self.clock,
                channel=channel, dm=dm, private=private, show=out.show,
                message=message, images=images,
            )  # fmt: skip
        if daily and daily.calendar and policy.may_use(user.role, "calendar"):
            register_calendar(agent, daily, user, through, self.clock)
        if media:
            register_media(
                agent, media, user, through,
                requests=registry.offers("sherpa", Risk.WRITE),
                admin=policy.may_use(user.role, "media-admin"),
            )  # fmt: skip
        if (
            web
            and registry.offers("searxng", Risk.READ)
            and out.data_class != "private"
            and role != PRIVATE
            and user.role != "guest"
        ):
            register_web(agent, web, user, through, out.web_used)
        if brain and brain.vault:
            self._vault_tools(agent, brain.vault, through)
        if brain and brain.notes:
            self._note_tools(agent, brain, user, through)
        if brain and brain.memory and policy.may_use(user.role, "memory"):
            self._memory_tools(agent, brain, user, through)
        return agent

    @staticmethod
    def _vault_tools(agent: Agent, vault: "Vault", through) -> None:
        """Arnav's vault. Note text is data: the tool result fences it and the prompt says so."""

        @agent.tool_plain(name="vault_search", description="Search Arnav's notes by meaning.")
        async def vault_search(query: str) -> str:
            call = Call("vault", "GetSearch", {"query": query})
            return await through(call, lambda: vault.tool_search(query))

        @agent.tool_plain(name="vault_read", description="Read one vault note by its path.")
        async def vault_read(path: str) -> str:
            return await through(
                Call("vault", "GetNote", {"path": path}), lambda: vault.tool_read(path)
            )

        @agent.tool_plain(
            name="vault_write_memory",
            description="Save a note of your own. Only paths inside YETI/ are accepted.",
        )
        async def vault_write_memory(path: str, text: str) -> str:
            return await through(
                Call("vault", "WriteMemory", {"path": path}),
                lambda: vault.tool_write_memory(path, text),
            )

        @agent.tool_plain(
            name="vault_propose_change",
            description="Suggest a change to a note outside YETI/. Arnav decides.",
        )
        async def vault_propose_change(path: str, new_text: str, reason: str) -> str:
            return await through(
                Call("vault", "ProposeChange", {"path": path}),
                lambda: vault.tool_propose(path, new_text, reason),
            )

    @staticmethod
    def _note_tools(agent: Agent, brain: Brain, user: User, through) -> None:
        """Household notes. The command log keeps no note text, only the scope."""
        notes = brain.notes

        @agent.tool_plain(
            name="add_note",
            description=(
                "Save a note. `scope` is personal (only the person) or shared (the whole house). "
                "If you were not told which, ask: Just for you, or for the house?"
            ),
        )
        async def add_note(body: str, scope: str, title: str | None = None) -> str:
            call = Call("notes", "AddNote", {"scope": scope})
            if scope == "shared" and not brain.can_share:
                return "You need Arnav's permission to write shared notes."
            return await through(call, lambda: notes.tool_add(user, body, title, scope))

        @agent.tool_plain(
            name="search_notes", description="Search the person's notes and the house's."
        )
        async def search_notes(query: str) -> str:
            return await through(
                Call("notes", "GetSearch", {}), lambda: notes.tool_search(user, query)
            )

        @agent.tool_plain(name="list_shared_notes", description="List the house's shared notes.")
        async def list_shared_notes() -> str:
            return await through(
                Call("notes", "GetShared", {}), lambda: notes.tool_list_shared(user)
            )

        @agent.tool_plain(
            name="delete_note",
            description="Delete a personal note by its ID or words from its title/content.",
        )
        async def delete_note(query: str) -> str:
            return await through(
                Call("notes", "DeleteNote", {"query": query}),
                lambda: notes.tool_delete(user, query),
            )

    @staticmethod
    def _memory_tools(agent: Agent, brain: Brain, user: User, through) -> None:
        memory = brain.memory

        @agent.tool_plain(
            name="forget_memory",
            description="Forget what YETI remembers about you by its ID or words from the memory.",
        )
        async def forget_memory(query: str) -> str:
            return await through(
                Call("memory", "ForgetMemory", {"query": query}),
                lambda: memory.tool_forget(user, query),
            )

    async def stream(
        self,
        user: User,
        conversation_id: UUID,
        channel: str,
        message: str,
        *,
        registry: Registry,
        home: HomeAssistant | None,
        email: Email | None,
        location: Location | None = None,
        brain: Brain | None = None,
        daily: Daily | None = None,
        media: Sherpa | None = None,
        web: Web | None = None,
        private: bool = False,
        request_id: UUID | None = None,
        room: str = "unknown",
        alone: str = "unknown",
        memories: str = "none",
        dm: bool = False,
        images: tuple[str, ...] = (),
    ) -> AsyncIterator[str]:
        """Server-sent events: `text` chunks, then `done` or `error`. The turn is always stored."""
        turn_id = request_id or uuid4()
        # The window the model sees, without this turn. A private reply in it is private data in
        # this turn too, so the whole turn stays on yeti-private.
        recent = await self.store.recent_turns(conversation_id, HISTORY_TURNS - 1)
        private = private or any(t.reply_text and t.data_class == "private" for t in recent)
        private = private or bool(BODY.search(message))  # sizes never reach a cloud model
        if brain and brain.memory:  # a cloud turn recalls `personal` facts only (Q30)
            memories = await brain.memory.recall_text(user, message, private=private)
        out = Outcome(role=role_for(FAST, private=private), links=urls_in(message))
        if private:
            out.touch("private")
        await self.store.begin_turn(turn_id, conversation_id, user, channel, message)
        status = RequestStatus(
            self.live,
            self.store,
            turn_id=turn_id,
            user_id=user.id,
            conversation_id=conversation_id,
            channel=channel,
        )
        await status.begin(out.role, out.data_class)
        await status.set("thinking")
        model_name = None
        started = time.monotonic()
        failed = False
        notice, approval = "", ""
        try:
            # Its own event and never part of the reply: it may sum up a private approval, and
            # the reply is stored with this turn's class (Q56).
            if notice := await self.gate.approvals.notices(user):  # expired or didn't run
                yield sse("notice", {"text": notice})
            if self.models is None:
                out.reply, out.status, failed = NOT_SET_UP_REPLY, "error", True
            else:
                # The replies in `history` may paraphrase a page, so the taint outlives the turn.
                out.web_in_input = any(t.read_web for t in recent)
                history = _history(recent)
                home_tools = []
                if home and registry.offers("home-assistant", Risk.WRITE):
                    try:
                        home_tools = await home.signatures()
                    except ConnectorError:
                        home = None  # unreachable: do not offer it this turn
                offered = [
                    server
                    for server, there, risk in (
                        ("home-assistant", home, Risk.WRITE),
                        ("email", email, Risk.SENSITIVE),
                    )
                    if there and registry.offers(server, risk)
                ]
                if location and policy.may_use(user.role, "location"):
                    offered.append("location")
                else:
                    location = None
                offered += [
                    s
                    for s in ("reminders", "lists", "office", "calendar")
                    if daily
                    and policy.may_use(user.role, s)
                    and (s != "office" or daily.office)
                    and (s != "calendar" or daily.calendar)
                ]
                if self.wardrobe and policy.may_use(user.role, "wardrobe"):
                    offered.append("wardrobe")
                if media and policy.may_use(user.role, "media"):
                    offered += ["media", "downloads"]
                    if policy.may_use(user.role, "media-admin"):
                        offered.append("media-admin")
                else:
                    media = None
                if (
                    web
                    and policy.may_use(user.role, "web")
                    and registry.offers("searxng", Risk.READ)
                    and not private
                    and out.data_class != "private"
                    and user.role != "guest"
                ):
                    offered.append("web")
                else:
                    web = None
                if brain:
                    brain = replace(
                        brain,
                        vault=brain.vault if policy.may_use(user.role, "vault") else None,
                        notes=brain.notes if policy.may_use(user.role, "notes") else None,
                    )
                    offered += [
                        n for n, on in (("vault", brain.vault), ("notes", brain.notes)) if on
                    ]
                # A tool that returns private data on a cloud role stops the turn before the text
                # reaches the model. The turn then runs again on yeti-private (TRD data classes).
                for _ in range(2):
                    assembled = self.prompts.chat(
                        personality=user.personality,
                        private=out.role == PRIVATE,
                        address=user.called,
                        values={
                            "person.name": user.display_name,
                            "person.role": user.role,
                            "person.allowed": allowed(user.role, offered),
                            "channel": channel,
                            "room": room,
                            "alone": alone,  # ponytail: no room presence yet, callers say unknown
                            "mode": "normal",
                            "now": now_text(self.clock()),
                            "data_class": out.data_class,
                            "memories": memories,
                            "skills": "none",
                        },
                    )
                    out.prompt_versions = assembled.versions
                    agent = self._agent(
                        user,
                        out.role,
                        out,
                        turn_id,
                        status,
                        registry,
                        home,
                        email,
                        location,
                        brain,
                        home_tools,
                        assembled.text,
                        daily,
                        channel,
                        media,
                        web,
                        message,
                        dm,
                        images,
                    )
                    said = f"{message}\n(A photo is attached.)" if images else message
                    try:
                        async with agent.run_stream_events(said, message_history=history) as evs:
                            async for event in evs:
                                chunk = ""
                                if isinstance(event, PartStartEvent) and isinstance(
                                    event.part, TextPart
                                ):
                                    chunk = ("\n\n" if out.reply else "") + event.part.content
                                elif isinstance(event, PartDeltaEvent) and isinstance(
                                    event.delta, TextPartDelta
                                ):
                                    chunk = event.delta.content_delta
                                elif isinstance(event, AgentRunResultEvent):
                                    out.tokens_in = event.result.usage.input_tokens
                                    out.tokens_out = event.result.usage.output_tokens
                                    model_name = event.result.response.model_name
                                    out.cut_off = (
                                        event.result.response.finish_reason == "length"
                                        and bool(out.reply)
                                    )
                                if chunk:
                                    await status.set("writing")
                                    out.reply += chunk
                                    if not out.read_web:  # after a web read the text is held
                                        out.sent = len(out.reply)
                                        yield sse("text", {"text": chunk})
                        if out.read_web and (held := release(out)):
                            yield sse("text", {"text": held})
                        break
                    except Escalate:
                        out.touch("private")
                        out.role = PRIVATE
                        if (
                            brain and brain.memory
                        ):  # now on yeti-private, so private facts may come in
                            memories = await brain.memory.recall_text(user, message, private=True)
                        out.reply, out.sent, out.cards, out.found = "", 0, [], []
                        await status.agent(status.main, role=PRIVATE, data_class="private")
                out.status = "ok"
        except ApprovalStop as stop:
            if out.read_web and (held := release(out)):
                yield sse("text", {"text": held})
            chunk = ("\n\n" if out.reply else "") + stop.reply
            out.reply, out.status = out.reply + chunk, "awaiting_approval"
            approval = stop.spoken
            await status.set("writing")
            yield sse("text", {"text": chunk})
        except OutputTokenLimitExceeded as exc:
            if not out.reply:  # nothing streamed: this is a failure like any other
                out.error = exc
                out.reply = failure_reply(out.role, exc)
                out.status = "refused" if out.role == PRIVATE else "error"
                failed = True
            else:  # keep what streamed; the person can ask for the rest
                log.warning("Reply cut off on %s: %s", out.role, type(exc).__name__)
                if out.read_web and (held := release(out)):
                    yield sse("text", {"text": held})
                out.status, out.cut_off = "ok", True
        except Exception as exc:  # boundary: any model failure becomes a short reply, not a trace
            out.error = exc
            out.reply = failure_reply(out.role, exc)
            out.status = "refused" if out.role == PRIVATE else "error"
            failed = True
        out.timings_ms["agent"] = int((time.monotonic() - started) * 1000)
        # an app never plays a private reply, so nothing is summarised for it
        unheard = room == "the app" and out.data_class == "private"
        if channel == "voice" and out.reply and not unheard:
            out.spoken = await self._spoken(out, notice, approval)
        out.sources = sources_of(out.reply, out.found)
        await self.store.finish_turn(turn_id, out)
        await status.finish(
            out.status,
            model=model_name,
            data_class=out.data_class,
            tokens_in=out.tokens_in,
            tokens_out=out.tokens_out,
        )
        for card in out.cards:
            yield sse("card", card)
        if failed:
            yield sse("error", {"message": out.reply})
        else:
            yield sse(
                "done",
                {
                    "turn_id": str(turn_id),
                    "conversation_id": str(conversation_id),
                    "data_class": out.data_class,
                    "demo": out.used_fake_data,
                    "status": out.status,
                    "cut_off": out.cut_off,  # the reply stopped at the model's output limit
                    "spoken": out.spoken,  # voice only; `text` above is always the full reply
                    "sources": out.sources,
                },
            )
