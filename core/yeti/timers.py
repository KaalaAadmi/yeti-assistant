"""Timers live in Valkey, as the Data model says: `timer:<id>` holds the timer and the sorted set
`timers` holds each id scored by when it is due.

The worker finds due timers with `ZRANGEBYSCORE` and claims each with `ZREM`, which returns 1 to
exactly one caller. Core holds no timer in memory, so a restart of core or of the worker loses none.
"""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

import valkey.asyncio as valkey

SET = "timers"
KEEP = timedelta(days=1)  # a key outlives its due time by a day, then Valkey drops a stray one


@dataclass(frozen=True)
class Timer:
    id: UUID
    owner_id: UUID
    label: str
    due_at: datetime
    seconds: int = 0  # how long it was set for, so a screen can draw how far along it is


class TimerStore(Protocol):
    async def add(self, timer: Timer) -> None: ...
    async def claim_due(self, now: datetime) -> list[Timer]:
        """Every timer due at `now`, each handed to this caller only."""
        ...

    async def of(self, owner_id: UUID) -> list[Timer]: ...
    async def cancel(self, owner_id: UUID, timer_id: UUID) -> bool: ...


def new_timer(owner_id: UUID, label: str, now: datetime, seconds: int) -> Timer:
    return Timer(
        uuid4(), owner_id, label.strip() or "Timer", now + timedelta(seconds=seconds), seconds
    )


def _dump(t: Timer) -> str:
    return json.dumps(asdict(t), default=str)


def _load(raw: str) -> Timer:
    d = json.loads(raw)
    return Timer(
        UUID(d["id"]),
        UUID(d["owner_id"]),
        d["label"],
        datetime.fromisoformat(d["due_at"]),
        d.get("seconds", 0),  # a timer stored before this field existed
    )


class ValkeyTimers:
    def __init__(self, url: str):
        self._client = valkey.Valkey.from_url(url, decode_responses=True)

    async def add(self, timer):
        wait = max(1, int((timer.due_at - datetime.now(UTC) + KEEP).total_seconds()))
        await self._client.set(f"timer:{timer.id}", _dump(timer), ex=wait)
        await self._client.zadd(SET, {str(timer.id): timer.due_at.timestamp()})

    async def claim_due(self, now):
        won = []
        for raw_id in await self._client.zrangebyscore(SET, "-inf", now.timestamp()):
            if await self._client.zrem(SET, raw_id) != 1:
                continue  # another worker has it
            raw = await self._client.getdel(f"timer:{raw_id}")
            if raw:
                won.append(_load(raw))
        return won

    async def all(self) -> list[Timer]:
        """Everyone's, for the backup."""
        raws = [await self._client.get(f"timer:{i}") for i in await self._client.zrange(SET, 0, -1)]
        return [_load(raw) for raw in raws if raw]

    async def of(self, owner_id):
        found = []
        for raw_id in await self._client.zrange(SET, 0, -1):
            raw = await self._client.get(f"timer:{raw_id}")
            if raw and (t := _load(raw)).owner_id == owner_id:
                found.append(t)
        return sorted(found, key=lambda t: t.due_at)

    async def cancel(self, owner_id, timer_id):
        raw = await self._client.get(f"timer:{timer_id}")
        if not raw or _load(raw).owner_id != owner_id:
            return False
        return await self._client.zrem(SET, str(timer_id)) == 1

    async def close(self):
        await self._client.aclose()


class MemoryTimers:
    """`ValkeyTimers` in memory. Two services sharing one `MemoryTimers` are a restarted pair."""

    def __init__(self):
        self.rows: dict[UUID, Timer] = {}

    async def add(self, timer):
        self.rows[timer.id] = timer

    async def claim_due(self, now):
        due = [t for t in self.rows.values() if t.due_at <= now]
        for t in due:
            del self.rows[t.id]
        return due

    async def all(self) -> list[Timer]:
        return list(self.rows.values())

    async def of(self, owner_id):
        return sorted(
            (t for t in self.rows.values() if t.owner_id == owner_id), key=lambda t: t.due_at
        )

    async def close(self):
        return None

    async def cancel(self, owner_id, timer_id):
        t = self.rows.get(timer_id)
        if t is None or t.owner_id != owner_id:
            return False
        del self.rows[timer_id]
        return True
