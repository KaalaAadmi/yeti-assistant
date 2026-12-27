"""Live request status: the Valkey bus, one-use socket tickets, and the status of one request.

A request moves queued, thinking, searching or using_tools, waiting_approval, writing, then done or
failed. Every change is written to Postgres (`turns.live_status`, `agent_runs`), kept in Valkey
(`request:<turn_id>`, 24 hours, for apps that reconnect) and published on the asker's own channel
`events:<user_id>`. Nothing here may fail a request: a Valkey that is down costs the live view only.
"""

import asyncio
import json
import logging
import secrets
import time
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

import valkey.asyncio as valkey

from yeti.auth import User
from yeti.reach import reaches_others

log = logging.getLogger(__name__)

STATES = (
    "queued",
    "thinking",
    "searching",
    "using_tools",
    "waiting_approval",
    "writing",
    "done",
    "failed",
)
TERMINAL = ("done", "failed")
OWNER_ONLY = frozenset({"presence.changed", "budget.changed", "alert.received", "proposal.created"})
REQUEST_TTL = 24 * 3600
TICKET_TTL = 30
RUNNING_WINDOW = timedelta(minutes=15)  # an older unfinished turn is a leftover, not running
MAIN_TASK = "Answer the request"  # not the person's words: private input is never copied here


class Bus(Protocol):
    async def publish(self, channel: str, message: str) -> None: ...
    def subscribe(self, channel: str) -> AbstractAsyncContextManager[AsyncIterator[str]]:
        """Subscribed by the time the context is entered."""
        ...

    async def set(self, key: str, value: str, ttl: int) -> None: ...
    async def get(self, key: str) -> str | None: ...
    async def hit(self, key: str, window: int) -> tuple[int, int]:
        """Count one use of `key`: (uses in this window, seconds until the window ends)."""
        ...

    async def take(self, key: str) -> str | None:
        """Get and delete in one step, so a value is used once."""
        ...


class ValkeyBus:
    def __init__(self, url: str):
        # No read timeout: a subscriber waits for the next event; the default 5 s kills it.
        self._client = valkey.Valkey.from_url(url, decode_responses=True, socket_timeout=None)

    async def publish(self, channel: str, message: str) -> None:
        await self._client.publish(channel, message)

    @asynccontextmanager
    async def subscribe(self, channel: str):
        pubsub = self._client.pubsub()
        await pubsub.subscribe(channel)
        await pubsub.get_message(ignore_subscribe_messages=False, timeout=2)  # the confirmation

        async def messages() -> AsyncIterator[str]:
            async for m in pubsub.listen():
                if m["type"] == "message":
                    yield m["data"]

        try:
            yield messages()
        finally:
            await pubsub.aclose()

    async def set(self, key: str, value: str, ttl: int) -> None:
        await self._client.set(key, value, ex=ttl)

    async def get(self, key: str) -> str | None:
        return await self._client.get(key)

    async def hit(self, key: str, window: int) -> tuple[int, int]:
        # one transaction: no read then write, and the key is never left without an end
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=window, nx=True)
            pipe.incr(key)
            pipe.ttl(key)
            _, count, left = await pipe.execute()
        return count, left

    async def take(self, key: str) -> str | None:
        return await self._client.getdel(key)

    async def close(self) -> None:
        await self._client.aclose()


class MemoryBus:
    """The same contract with no network, for tests and for development without Valkey."""

    def __init__(self, now: Callable[[], float] = time.monotonic):
        self._now = now
        self._queues: dict[str, set[asyncio.Queue[str]]] = {}
        self._values: dict[str, tuple[str, float]] = {}

    async def publish(self, channel: str, message: str) -> None:
        for queue in list(self._queues.get(channel, ())):
            queue.put_nowait(message)

    @asynccontextmanager
    async def subscribe(self, channel: str):
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._queues.setdefault(channel, set()).add(queue)

        async def messages() -> AsyncIterator[str]:
            while True:
                yield await queue.get()

        try:
            yield messages()
        finally:
            self._queues[channel].discard(queue)

    async def set(self, key: str, value: str, ttl: int) -> None:
        self._values[key] = (value, self._now() + ttl)

    async def hit(self, key: str, window: int) -> tuple[int, int]:
        value, expires = self._values.get(key, ("0", 0.0))
        if expires <= self._now():
            value, expires = "0", self._now() + window
        self._values[key] = (str(int(value) + 1), expires)
        return int(value) + 1, int(expires - self._now())

    async def get(self, key: str) -> str | None:
        value, expires = self._values.get(key, ("", 0.0))
        return value if value and self._now() < expires else None

    async def take(self, key: str) -> str | None:
        value = await self.get(key)
        self._values.pop(key, None)
        return value

    async def close(self) -> None:
        return None


class Live:
    """Everything that talks to the bus, and never raises about it (except `issue_ticket`)."""

    def __init__(self, bus: Bus):
        self.bus = bus

    async def emit(self, user_ids: Iterable[UUID | None], event: dict) -> None:
        raw = json.dumps(event, default=str)
        for user_id in {u for u in user_ids if u}:
            try:
                await self.bus.publish(f"events:{user_id}", raw)
            except Exception:  # boundary: the live view is optional
                log.warning("Could not publish %s", event.get("type"))

    def listen(self, user_id: UUID) -> AbstractAsyncContextManager[AsyncIterator[str]]:
        return self.bus.subscribe(f"events:{user_id}")

    async def save(self, state: dict) -> None:
        try:
            await self.bus.set(f"request:{state['turn_id']}", json.dumps(state), REQUEST_TTL)
        except Exception:  # boundary: Postgres still has it
            log.warning("Could not save request state")

    async def load(self, turn_id: UUID) -> dict | None:
        try:
            raw = await self.bus.get(f"request:{turn_id}")
        except Exception:  # boundary: fall back to Postgres
            return None
        return json.loads(raw) if raw else None

    async def issue_ticket(self, user_id: UUID, until: float | None = None) -> str:
        """A socket can't send our sign-in header, so a signed-in call buys a one-use ticket.
        `until`: when the sign-in behind it ends, as a Unix time."""
        ticket = secrets.token_urlsafe(32)
        await self.bus.set(f"ticket:{ticket}", f"{user_id} {until or ''}", TICKET_TTL)
        return ticket

    async def redeem(self, ticket: str) -> tuple[UUID | None, float | None]:
        try:
            raw = await self.bus.take(f"ticket:{ticket}")
        except Exception:  # boundary: no ticket, no socket
            return None, None
        if not raw:
            return None, None
        user_id, _, until = raw.partition(" ")
        return UUID(user_id), float(until) if until else None


class StatusStore(Protocol):
    async def set_live_status(self, turn_id: UUID, status: str) -> None: ...
    async def save_agent_run(self, turn_id: UUID, run: dict) -> None: ...


class RequestStatus:
    """The live status of one request and its agent runs. The main agent is the run with no parent;
    a sub-agent is one with a parent (none exist yet, `agent` is the whole shape)."""

    def __init__(
        self,
        live: Live,
        store: StatusStore,
        *,
        turn_id: UUID,
        user_id: UUID | None,
        conversation_id: UUID,
        channel: str,
    ):
        self.live, self.store, self.user_id, self.turn_id = live, store, user_id, turn_id
        self.state: dict = {
            "turn_id": str(turn_id),
            "user_id": str(user_id),
            "conversation_id": str(conversation_id),
            "channel": channel,
            "status": "queued",
            "outcome": None,
            "agents": [],
        }
        self.main = str(uuid4())
        self._tools: list[bool] = []  # one flag per running tool: is it a read?

    @property
    def status(self) -> str:
        return self.state["status"]

    async def begin(self, role: str, data_class: str) -> None:
        await self.agent(self.main, task=MAIN_TASK, role=role, data_class=data_class)
        await self._announce()

    async def set(self, status: str) -> None:
        if status == self.status or self.status in TERMINAL:
            return
        self.state["status"] = status
        await self.store.set_live_status(self.turn_id, status)
        await self._run(self.main, status=status)  # the main agent follows the request
        await self._announce()

    async def tool_started(self, read: bool) -> None:
        self._tools.append(read)
        await self.set("searching" if all(self._tools) else "using_tools")

    async def tool_finished(self, read: bool) -> None:
        self._tools.remove(read)
        if self.status not in ("searching", "using_tools"):
            return  # waiting for an approval, or already writing: leave it
        await self.set("thinking" if not self._tools else self._tool_status())

    def _tool_status(self) -> str:
        return "searching" if all(self._tools) else "using_tools"

    async def agent(self, run_id: str, **changes) -> None:
        """Start or change one agent run, and tell the asker."""
        await self._run(run_id, **changes)
        await self.live.emit([self.user_id], self._agent_event(self._find(run_id)))

    async def finish(
        self,
        outcome: str,
        *,
        model: str | None = None,
        data_class: str = "public",
        tokens_in: int | None = None,
        tokens_out: int | None = None,
    ) -> None:
        """The turn ended with this outcome (`ok`, `awaiting_approval`, `refused` or `error`)."""
        end = "done" if outcome in ("ok", "awaiting_approval") else "failed"
        self.state["outcome"] = outcome
        await self.agent(
            self.main,
            status=end,
            model=model,
            data_class=data_class,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
        await self.set(end)

    # --- internals ---
    def _find(self, run_id: str) -> dict:
        return next(a for a in self.state["agents"] if a["run_id"] == run_id)

    async def _run(self, run_id: str, **changes) -> None:
        known = next((a for a in self.state["agents"] if a["run_id"] == run_id), None)
        if known is None:
            known = {
                "run_id": run_id,
                "parent_run_id": changes.pop("parent_run_id", None),
                "task": "",
                "role": "",
                "model": None,
                "data_class": "public",
                "status": "queued",
                "tokens_in": None,
                "tokens_out": None,
            }
            self.state["agents"].append(known)
        known.update({k: v for k, v in changes.items() if v is not None})
        await self.store.save_agent_run(self.turn_id, known)

    def _agent_event(self, run: dict) -> dict:
        keys = ("run_id", "parent_run_id", "task", "role", "model", "data_class", "status")
        return {
            "type": "agent.status",
            "turn_id": self.state["turn_id"],
            **{k: run[k] for k in keys},
        }

    async def _announce(self) -> None:
        s = self.state
        event = {
            "type": "request.status",
            "turn_id": s["turn_id"],
            "conversation_id": s["conversation_id"],
            "channel": s["channel"],
            "status": s["status"],
            "outcome": s["outcome"],
        }
        await self.live.save(s)
        await self.live.emit([self.user_id], event)


def replay(state: dict) -> list[dict]:
    """The events that show a running request as it is now, for a socket that just connected."""
    request = {
        "type": "request.status",
        "snapshot": True,
        **{k: state[k] for k in ("turn_id", "conversation_id", "channel", "status", "outcome")},
    }
    keys = ("run_id", "parent_run_id", "task", "role", "model", "data_class", "status")
    agents = [
        {"type": "agent.status", "turn_id": state["turn_id"], **{k: a[k] for k in keys}}
        for a in state["agents"]
    ]
    return [request, *agents]


class RunningStore(Protocol):
    async def running_for(self, user_id: UUID, since: datetime) -> list[UUID]: ...
    async def request_of(self, turn_id: UUID) -> dict | None: ...


async def current(store: RunningStore, live: Live, turn_id: UUID) -> dict | None:
    """A request's state: Valkey if it has it, else rebuilt from Postgres."""
    return await live.load(turn_id) or await store.request_of(turn_id)


async def running(store: RunningStore, live: Live, user_id: UUID) -> list[dict]:
    """This person's requests that are still going, as events. Not a replay of what happened."""
    since = datetime.now(UTC) - RUNNING_WINDOW
    events: list[dict] = []
    for turn_id in await store.running_for(user_id, since):
        state = await current(store, live, turn_id)
        if state and state["status"] not in TERMINAL:
            events += replay(state)
    return events


def visible_to(user: User, event: dict) -> bool:
    """Owner-only events never reach anyone else, whoever published them."""
    return event.get("type") not in OWNER_ONLY or reaches_others(user)
