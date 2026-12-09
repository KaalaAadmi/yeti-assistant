"""Routine settings: one row per person and routine, the settings in `config`.

A person with no row gets the defaults below. Only the owner's routines are on by default. A
person reads and changes only their own. The values are checked here so a bad patch never reaches
the routines that read them.
"""

import re
from typing import Any, Protocol
from uuid import UUID, uuid4

from yeti.auth import User

MORNING = "morning"  # the brief, the leave-by reminders and the wake state
NIGHT = "night_checkin"
EVENING = "evening_check"
NAMES = (MORNING, NIGHT, EVENING)

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# What a routine does when its row is missing. `commute` is the owner's, from his own results.
DEFAULTS: dict[str, dict[str, Any]] = {
    NIGHT: {"at": "21:30", "give_up": "23:00"},
    EVENING: {"at": "19:00"},
    MORNING: {
        "target_arrival": "10:15",
        "get_ready_minutes": 60,
        "buffer_minutes": 5,
        "weekly_target": 3,
        "news": False,
        "news_categories": [],
        "wake_window_start": "05:00",  # wake signals count only from here...
        "wake_window_end": "12:00",  # ...to here, Dublin time
        "stirring_to_up_minutes": 15,
        "back_asleep_window_minutes": 90,
        "rewake_before_leave_by_minutes": 30,
        "commute": {
            "board": "Goldenbridge (Red Line)",
            "change": "Abbey Street (Red Line)",
            "buses": ["38D", "38A", "38"],
            "alight": "Damastown IBM",
            "walk_home_to_luas": 5,
            "walk_luas_to_bus": 6,
            "walk_bus_to_office": 5,
            "typical_minutes": 75,  # the "(estimated)" fallback
        },
    },
}

# What a person may change, and the kind of value each takes. Anything else is refused.
HHMM_KEYS = {"at", "give_up", "target_arrival", "wake_window_start", "wake_window_end"}
INT_KEYS = {
    "get_ready_minutes": (0, 240),
    "buffer_minutes": (0, 60),
    "weekly_target": (0, 7),
    "stirring_to_up_minutes": (1, 120),
    "back_asleep_window_minutes": (1, 360),
    "rewake_before_leave_by_minutes": (0, 180),
}
COMMUTE_INT_KEYS = {
    "walk_home_to_luas",
    "walk_luas_to_bus",
    "walk_bus_to_office",
    "typical_minutes",
}
COMMUTE_TEXT_KEYS = {"board", "change", "alight"}


class Invalid(ValueError):
    """The words are safe to show the person."""


class RoutineStore(Protocol):
    async def get(self, user_id: UUID, name: str) -> dict | None: ...
    async def put(self, user_id: UUID, name: str, enabled: bool, config: dict) -> dict: ...
    async def all_enabled(self, name: str, include_off: bool = False) -> list[dict]: ...


def _hhmm(key: str, value: Any) -> str:
    if not isinstance(value, str) or not HHMM.match(value):
        raise Invalid(f"{key} must be a time like 09:30.")
    return value


def _int(key: str, value: Any, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Invalid(f"{key} must be a whole number from {low} to {high}.")
    return value


def _commute(patch: dict, current: dict) -> dict:
    out = dict(current)
    for key, value in patch.items():
        if key in COMMUTE_INT_KEYS:
            out[key] = _int(key, value, 0, 240)
        elif key in COMMUTE_TEXT_KEYS:
            if not isinstance(value, str) or not value.strip() or len(value) > 80:
                raise Invalid(f"{key} must be a short name.")
            out[key] = value.strip()
        elif key == "buses":
            ok = isinstance(value, list) and 0 < len(value) <= 8
            if not ok or not all(isinstance(b, str) and 0 < len(b) <= 8 for b in value):
                raise Invalid("buses must be a short list of route names.")
            out[key] = [b.strip() for b in value]
        else:
            raise Invalid(f"{key} is not a commute setting.")
    return out


def merge(name: str, current: dict, patch: dict) -> dict:
    """The config with a patch applied, or Invalid. Unknown keys are refused, not ignored."""
    base = DEFAULTS[name]
    out = {**base, **current}
    for key, value in patch.items():
        if key not in base:
            raise Invalid(f"{key} is not a setting of {name}.")
        if key in HHMM_KEYS:
            out[key] = _hhmm(key, value)
        elif key in INT_KEYS:
            out[key] = _int(key, value, *INT_KEYS[key])
        elif key == "news":
            if not isinstance(value, bool):
                raise Invalid("news must be true or false.")
            out[key] = value
        elif key == "news_categories":
            ok = isinstance(value, list) and len(value) <= 10
            if not ok or not all(isinstance(c, str) and 0 < len(c) <= 60 for c in value):
                raise Invalid("news_categories must be a short list of names.")
            out[key] = [c.strip() for c in value]
        elif key == "commute":
            if not isinstance(value, dict):
                raise Invalid("commute must be an object.")
            out[key] = _commute(value, out.get(key, base[key]))
    if "wake_window_start" in base and out["wake_window_start"] >= out["wake_window_end"]:
        raise Invalid("wake_window_start must be before wake_window_end.")
    return out


class Routines:
    def __init__(self, store: RoutineStore):
        self.store = store

    @staticmethod
    def on_by_default(user: User) -> bool:
        return user.role == "owner"

    async def get(self, user: User, name: str) -> dict:
        """`{name, enabled, config}`, with the defaults filled in."""
        row = await self.store.get(user.id, name)
        config = {**DEFAULTS[name], **(row["config"] if row else {})}
        enabled = row["enabled"] if row else self.on_by_default(user)
        return {"name": name, "enabled": enabled, "config": config}

    async def mine(self, user: User) -> list[dict]:
        return [await self.get(user, n) for n in NAMES]

    async def change(
        self, user: User, name: str, *, enabled: bool | None = None, config: dict | None = None
    ) -> dict:
        if name not in NAMES:
            raise Invalid(f"No routine called {name}.")
        now = await self.get(user, name)
        merged = merge(name, now["config"], config or {})
        on = now["enabled"] if enabled is None else enabled
        await self.store.put(user.id, name, on, merged)
        return {"name": name, "enabled": on, "config": merged}

    async def enabled_for(self, name: str, users) -> list[tuple[User, dict]]:
        """Everyone this routine runs for: a row that is on, or no row and the owner."""
        rows = {r["user_id"]: r for r in await self.store.all_enabled(name, include_off=True)}
        out = []
        for person in await users.all():
            if person.id is None or person.role == "guest":
                continue
            row = rows.get(person.id)
            on = row["enabled"] if row else self.on_by_default(person)
            if on:
                out.append((person, {**DEFAULTS[name], **(row["config"] if row else {})}))
        return out


class MemoryRoutines:
    def __init__(self):
        self.rows: dict[tuple[UUID, str], dict] = {}

    async def get(self, user_id, name):
        return self.rows.get((user_id, name))

    async def put(self, user_id, name, enabled, config):
        row = {"user_id": user_id, "name": name, "enabled": enabled, "config": config}
        self.rows[(user_id, name)] = row
        return row

    async def all_enabled(self, name, include_off=False):
        return [r for (_, n), r in self.rows.items() if n == name and (include_off or r["enabled"])]


class PgRoutines:
    def __init__(self, pool):
        self._pool = pool

    async def get(self, user_id, name):
        row = await self._pool.fetchrow(
            "SELECT user_id, name, enabled, config FROM routines WHERE user_id = $1 AND name = $2",
            user_id,
            name,
        )
        return _row(row)

    async def put(self, user_id, name, enabled, config):
        import json

        row = await self._pool.fetchrow(
            "INSERT INTO routines (id, user_id, name, enabled, config)"
            " VALUES ($1, $2, $3, $4, $5::jsonb)"
            " ON CONFLICT (user_id, name) DO UPDATE SET enabled = $4, config = $5::jsonb"
            " RETURNING user_id, name, enabled, config",
            uuid4(),
            user_id,
            name,
            enabled,
            json.dumps(config),
        )
        return _row(row)

    async def all_enabled(self, name, include_off=False):
        rows = await self._pool.fetch(
            "SELECT user_id, name, enabled, config FROM routines WHERE name = $1"
            + ("" if include_off else " AND enabled"),
            name,
        )
        return [_row(r) for r in rows]


def _row(row) -> dict | None:
    import json

    if row is None:
        return None
    config = row["config"]
    return {**dict(row), "config": json.loads(config) if isinstance(config, str) else config}
