"""The wake state (Phase 0): is the person asleep, stirring, up, back asleep or due a re-wake.

`step` and `tick` are pure. They are given the state, a signal or the time, and the thresholds, and
return the next state and the signal names that caused it, or None for no change. The service keeps
the state in Valkey (`wake:<user>`) and writes each change to `state_transitions`. A reason is a
list of signal names, never a value, and never a Wi-Fi name.

Where the person is is not a wake state. Signals count anywhere, but only inside the morning window
(05:00 to 12:00 by default), so a late message never starts tomorrow's brief. Each morning starts
at `asleep` when the window opens.
"""

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from yeti import clock as clk

# The five names are in the spec text (App flows, "The five states, in words").
STATES = ("asleep", "stirring", "up", "back_asleep", "rewake")
SIGNALS = (
    "charging_on", "charging_off", "focus_on", "focus_off", "im_up", "first_message", "rewake_due",
)  # fmt: skip
Signal = Literal[
    "charging_on", "charging_off", "focus_on", "focus_off", "im_up", "first_message", "rewake_due"
]
WAKING = {"charging_off", "focus_off"}  # the phone left the charger, or Sleep Focus ended
SETTLING = {"charging_on", "focus_on"}  # it went back on, or Sleep Focus came back
SAID = {"im_up", "first_message"}  # the person told us
SLEEPERS = ("asleep", "back_asleep", "rewake")  # states a waking signal stirs
KEEP_SECONDS = 36 * 3600


@dataclass(frozen=True)
class Wake:
    state: str
    since: datetime
    up_at: datetime | None = None


def fresh(now: datetime) -> Wake:
    return Wake("asleep", now)


def morning_window(now: datetime, cfg: dict) -> tuple[datetime, datetime]:
    """The morning window of the Dublin day `now` falls on, as two moments."""
    day = clk.today(now)
    return (
        clk.at_local(day, clk.parse_time(cfg["wake_window_start"])),
        clk.at_local(day, clk.parse_time(cfg["wake_window_end"])),
    )


def step(w: Wake, signal: str, now: datetime, cfg: dict) -> tuple[Wake, list[str]] | None:
    """What a phone signal or a message does. A wake signal counts only inside the morning window,
    wherever the person is. `rewake_due` is the clock's, not a wake signal, so the window does not
    gate it."""
    reason = [signal]
    if signal == "rewake_due":
        if w.state in ("asleep", "stirring", "back_asleep"):
            return Wake("rewake", now), reason
        return None
    start, end = morning_window(now, cfg)
    if not start <= now < end:
        return None
    if w.since < start:  # yesterday's state: this morning starts asleep
        w = Wake("asleep", now)
    if signal in SAID:
        if w.state in ("asleep", "stirring", "back_asleep", "rewake"):
            return Wake("up", now, now), reason
        return None
    if signal in WAKING:
        if w.state in SLEEPERS:
            return Wake("stirring", now), reason
        return None
    if signal in SETTLING:
        if w.state == "stirring":
            return Wake("asleep", now), reason
        window = timedelta(minutes=cfg["back_asleep_window_minutes"])
        if w.state == "up" and w.up_at and now - w.up_at <= window:
            return Wake("back_asleep", now), reason
    return None


def tick(w: Wake, now: datetime, cfg: dict) -> tuple[Wake, list[str]] | None:
    """What time alone does: when the morning window opens, yesterday's state goes back to asleep.
    Stirring becomes Up after the quiet minutes. It is called with `now`, so a restart loses
    nothing."""
    start, _ = morning_window(now, cfg)
    if now >= start and w.since < start and w.state != "asleep":
        return Wake("asleep", now), ["window_open"]
    if w.state == "stirring" and now - w.since >= timedelta(minutes=cfg["stirring_to_up_minutes"]):
        return Wake("up", now, now), ["quiet"]
    return None


class Held(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl: int) -> None: ...


class Transitions(Protocol):
    async def add(
        self, user_id: UUID, from_state: str | None, to_state: str, reason: list[str], at: datetime
    ) -> None: ...
    async def of(self, user_id: UUID, limit: int = 50) -> list[dict]: ...


def _dump(w: Wake) -> str:
    return json.dumps(asdict(w), default=lambda d: d.isoformat())


def _load(raw: str) -> Wake:
    d = json.loads(raw)
    return Wake(
        d["state"] if d["state"] in STATES else "asleep",  # a held `away` from before the rename
        datetime.fromisoformat(d["since"]),
        datetime.fromisoformat(d["up_at"]) if d["up_at"] else None,
    )


class WakeService:
    def __init__(self, held: Held, transitions: Transitions):
        self.held, self.transitions = held, transitions

    async def state(self, user_id: UUID, now: datetime) -> Wake:
        raw = await self.held.get(f"wake:{user_id}")
        return _load(raw) if raw else fresh(now)

    async def _move(self, user_id: UUID, before: Wake, got, now: datetime) -> Wake | None:
        if got is None:
            return None
        after, reason = got
        await self.held.set(f"wake:{user_id}", _dump(after), KEEP_SECONDS)
        await self.transitions.add(user_id, before.state, after.state, reason, now)
        return after

    async def signal(self, user_id: UUID, name: str, now: datetime, cfg: dict) -> Wake | None:
        """The new state if the signal changed it, else None."""
        before = await self.state(user_id, now)
        return await self._move(user_id, before, step(before, name, now, cfg), now)

    async def tick(self, user_id: UUID, now: datetime, cfg: dict) -> Wake | None:
        before = await self.state(user_id, now)
        return await self._move(user_id, before, tick(before, now, cfg), now)


class MemoryTransitions:
    def __init__(self):
        self.rows: list[dict] = []

    async def add(self, user_id, from_state, to_state, reason, at):
        self.rows.append(
            {"user_id": user_id, "from": from_state, "to": to_state, "reason": reason, "at": at}
        )

    async def of(self, user_id, limit=50):
        return [r for r in self.rows if r["user_id"] == user_id][-limit:]


class PgTransitions:
    def __init__(self, pool):
        self._pool = pool

    async def add(self, user_id, from_state, to_state, reason, at):
        await self._pool.execute(
            "INSERT INTO state_transitions (id, machine, user_id, from_state, to_state, reason, at)"
            " VALUES ($1, 'wake', $2, $3, $4, $5::jsonb, $6)",
            uuid4(),
            user_id,
            from_state,
            to_state,
            json.dumps(reason),
            at,
        )

    async def of(self, user_id, limit=50):
        rows = await self._pool.fetch(
            "SELECT from_state, to_state, reason, at FROM state_transitions"
            " WHERE user_id = $1 AND machine = 'wake' ORDER BY at DESC LIMIT $2",
            user_id,
            limit,
        )
        return [
            {
                "from": r["from_state"],
                "to": r["to_state"],
                "reason": json.loads(r["reason"]) if isinstance(r["reason"], str) else r["reason"],
                "at": r["at"],
            }
            for r in rows
        ]
