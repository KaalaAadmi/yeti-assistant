"""One chat turn: the person's message in, the reply streamed out, the turn stored.

The model gets only the tools the registry offers, and every call goes through the gate (policy
check, approval, command log) before its connector.
"""

import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4  # ponytail: uuid4, not the spec's UUIDv7 (3.13 has none)

from pydantic_ai import Agent, AgentRunResultEvent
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

from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, Risk, ToolResult, TurnContext
from yeti.connectors.email import Email
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.registry import Registry
from yeti.gate import Gate, Pending
from yeti.live import Live, MemoryBus, RequestStatus, StatusStore
from yeti.models import FAST, PRIVATE, failure_reply, role_for
from yeti.policy import Call

log = logging.getLogger(__name__)

NOT_SET_UP_REPLY = "Chat isn't set up on this server yet."
HISTORY_TURNS = 10
SYSTEM_PROMPT = (
    "You are YETI, the household assistant for a flat in Dublin. Be brief and friendly. "
    "Use the tools for the home and for email. Only say something was done if a tool confirmed it."
)
DATA_CLASSES = ("public", "personal", "private")


@dataclass(frozen=True)
class StoredTurn:
    input_text: str
    reply_text: str | None
    used_fake_data: bool
    created_at: datetime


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

    def touch(self, data_class: str) -> None:
        if DATA_CLASSES.index(data_class) > DATA_CLASSES.index(self.data_class):
            self.data_class = data_class


class ApprovalStop(Exception):
    """A tool is waiting for an approval. Ends the turn; `reply` says who approves."""

    def __init__(self, reply: str):
        super().__init__(reply)
        self.reply = reply


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _history(turns: list[StoredTurn]) -> list[ModelMessage]:
    messages: list[ModelMessage] = []
    for t in turns:
        if t.reply_text:
            messages.append(ModelRequest(parts=[UserPromptPart(t.input_text)]))
            messages.append(ModelResponse(parts=[TextPart(t.reply_text)]))
    return messages


class ChatService:
    def __init__(
        self, store: ChatStore, models: ModelSource | None, gate: Gate, live: Live | None = None
    ):
        self.store, self.models, self.gate = store, models, gate
        self.live = live or Live(MemoryBus())  # tests and tools that don't watch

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
        home_tools: list[str],
    ) -> Agent:
        agent = Agent(self.models.model(role), instructions=SYSTEM_PROMPT)  # type: ignore[union-attr]

        async def through(call: Call, connector_call: Callable[[], Awaitable[ToolResult]]) -> str:
            started = time.monotonic()
            read = policy.risk_of(call) == Risk.READ
            await status.tool_started(read)
            try:
                result = await self.gate.run(user, turn_id, call, connector_call)
            except Pending as wait:
                log.info("Turn %s stopped for approval", turn_id)  # the summary names people
                out.status = "awaiting_approval"
                await status.set("waiting_approval")
                raise ApprovalStop(wait.reply) from None
            except ConnectorError as err:  # messages on these are safe to show
                return str(err)
            finally:
                await status.tool_finished(read)
                out.timings_ms["tools"] = out.timings_ms.get("tools", 0) + int(
                    (time.monotonic() - started) * 1000
                )
            out.touch("personal")  # both connectors hold personal data
            out.used_fake_data |= result.fake
            return result.text

        if home and registry.offers("home-assistant", Risk.WRITE):

            @agent.tool_plain(
                name="home_assistant",
                description=(
                    "Control or read the home. `tool` is one of these, with its arguments: "
                    f"{'; '.join(home_tools)}. Pass `arguments` as an object with exactly those "
                    'names. A device is named in words, for example {"name": "garage lights"}.'
                ),
            )
            async def home_assistant(tool: str, arguments: dict | None = None) -> str:
                call = Call("home-assistant", tool, arguments or {})
                return await through(call, lambda: home.call(tool, arguments))

        if email and registry.offers("email", Risk.SENSITIVE):

            @agent.tool_plain(
                name="send_email",
                description="Email a person in the house. Takes a person's name, never an address.",
            )
            async def send_email(person: str, subject: str, body: str) -> str:
                ctx = TurnContext(turn_id, out.data_class == "private", user.id)
                call = Call("email", "send_email", dict(person=person, subject=subject, body=body))
                return await through(call, lambda: email.send(ctx, person, subject, body))

        return agent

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
        private: bool = False,
        request_id: UUID | None = None,
    ) -> AsyncIterator[str]:
        """Server-sent events: `text` chunks, then `done` or `error`. The turn is always stored."""
        turn_id = request_id or uuid4()
        out = Outcome(role=role_for(FAST, private=private))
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
        try:
            if notice := await self.gate.approvals.notices(user):  # expired or didn't run
                out.reply = notice
                yield sse("text", {"text": notice})
            if self.models is None:
                out.reply, out.status, failed = NOT_SET_UP_REPLY, "error", True
            else:
                history = _history(await self.store.recent_turns(conversation_id, HISTORY_TURNS))
                home_tools = []
                if home and registry.offers("home-assistant", Risk.WRITE):
                    try:
                        home_tools = await home.signatures()
                    except ConnectorError:
                        home = None  # unreachable: do not offer it this turn
                agent = self._agent(
                    user, out.role, out, turn_id, status, registry, home, email, home_tools
                )
                async with agent.run_stream_events(message, message_history=history) as events:
                    async for event in events:
                        chunk = ""
                        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                            chunk = ("\n\n" if out.reply else "") + event.part.content
                        elif isinstance(event, PartDeltaEvent) and isinstance(
                            event.delta, TextPartDelta
                        ):
                            chunk = event.delta.content_delta
                        elif isinstance(event, AgentRunResultEvent):
                            out.tokens_in = event.result.usage.input_tokens
                            out.tokens_out = event.result.usage.output_tokens
                            model_name = event.result.response.model_name
                        if chunk:
                            await status.set("writing")
                            out.reply += chunk
                            yield sse("text", {"text": chunk})
                out.status = "ok"
        except ApprovalStop as stop:
            chunk = ("\n\n" if out.reply else "") + stop.reply
            out.reply, out.status = out.reply + chunk, "awaiting_approval"
            await status.set("writing")
            yield sse("text", {"text": chunk})
        except Exception as exc:  # boundary: any model failure becomes a short reply, not a trace
            out.reply = failure_reply(out.role, exc)
            out.status = "refused" if out.role == PRIVATE else "error"
            failed = True
        out.timings_ms["agent"] = int((time.monotonic() - started) * 1000)
        await self.store.finish_turn(turn_id, out)
        await status.finish(
            out.status,
            model=model_name,
            data_class=out.data_class,
            tokens_in=out.tokens_in,
            tokens_out=out.tokens_out,
        )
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
                },
            )
