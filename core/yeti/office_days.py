"""Office days: the plan and what happened, one row per person and date.

A row holds a date and two words (`office`, `home` or `off`). It never holds an arrival time or a
Wi-Fi name. The week runs Monday to Sunday in Dublin, and the count is `actual = office`. A day
marked `off` (leave, or an Irish bank holiday) is not counted and not asked about.
"""

from datetime import date, timedelta
from typing import Protocol
from uuid import UUID

import holidays

from yeti.clock import week_of

KINDS = ("office", "home", "off")
IRELAND = holidays.Ireland()


class Bad(ValueError):
    """The words are safe to show the person."""


class OfficeStore(Protocol):
    async def get(self, user_id: UUID, day: date) -> dict | None: ...
    async def put(
        self, user_id: UUID, day: date, *, planned: str | None = None, actual: str | None = None
    ) -> dict: ...
    async def between(self, user_id: UUID, start: date, end: date) -> list[dict]: ...
    async def delete_of(self, user_id: UUID) -> None: ...


def is_bank_holiday(day: date) -> bool:
    return day in IRELAND


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def check(kind: str) -> str:
    if kind not in KINDS:
        raise Bad("A day is office, home or off.")
    return kind


class OfficeDays:
    def __init__(self, store: OfficeStore, on_plan=None):
        self.store = store
        self._on_plan = on_plan  # any way of choosing (button, app, Chat) ends what was asking

    async def plan(self, user_id: UUID, day: date, kind: str) -> dict:
        row = await self.store.put(user_id, day, planned=check(kind))
        if self._on_plan:
            await self._on_plan(user_id, day)
        return row

    async def record(self, user_id: UUID, day: date, kind: str) -> dict:
        return await self.store.put(user_id, day, actual=check(kind))

    async def planned(self, user_id: UUID, day: date) -> str | None:
        """What the day is planned as, with bank holidays as `off`. None: not planned yet."""
        row = await self.store.get(user_id, day)
        if row and row["planned"]:
            return row["planned"]
        return "off" if is_bank_holiday(day) else None

    async def needs_answer(self, user_id: UUID, day: date) -> bool:
        """Should the night before ask? Not on a weekend, a bank holiday, or a planned day."""
        if is_weekend(day) or is_bank_holiday(day):
            return False
        return await self.planned(user_id, day) is None

    async def week(self, user_id: UUID, day: date, target: int) -> dict:
        start, end = week_of(day)
        rows = {r["day"]: r for r in await self.store.between(user_id, start, end)}
        days = []
        for i in range(7):
            d = start + timedelta(days=i)
            row = rows.get(d, {})
            planned = row.get("planned") or ("off" if is_bank_holiday(d) else None)
            days.append({"day": d.isoformat(), "planned": planned, "actual": row.get("actual")})
        done = sum(1 for d in days if d["actual"] == "office")
        return {"week_start": start.isoformat(), "days": days, "done": done, "target": target}


class MemoryOffice:
    def __init__(self):
        self.rows: dict[tuple[UUID, date], dict] = {}

    async def get(self, user_id, day):
        return self.rows.get((user_id, day))

    async def put(self, user_id, day, *, planned=None, actual=None):
        row = self.rows.setdefault(
            (user_id, day), {"user_id": user_id, "day": day, "planned": None, "actual": None}
        )
        if planned is not None:
            row["planned"] = planned
        if actual is not None:
            row["actual"] = actual
        return dict(row)

    async def between(self, user_id, start, end):
        return [dict(r) for (u, d), r in self.rows.items() if u == user_id and start <= d <= end]

    async def delete_of(self, user_id):
        self.rows = {k: v for k, v in self.rows.items() if k[0] != user_id}


class PgOffice:
    def __init__(self, pool):
        self._pool = pool

    async def get(self, user_id, day):
        row = await self._pool.fetchrow(
            "SELECT user_id, day, planned, actual FROM office_days WHERE user_id = $1 AND day = $2",
            user_id,
            day,
        )
        return dict(row) if row else None

    async def put(self, user_id, day, *, planned=None, actual=None):
        row = await self._pool.fetchrow(
            "INSERT INTO office_days (user_id, day, planned, actual) VALUES ($1, $2, $3, $4)"
            " ON CONFLICT (user_id, day) DO UPDATE SET"
            " planned = COALESCE($3, office_days.planned),"
            " actual = COALESCE($4, office_days.actual)"
            " RETURNING user_id, day, planned, actual",
            user_id,
            day,
            planned,
            actual,
        )
        return dict(row)

    async def between(self, user_id, start, end):
        rows = await self._pool.fetch(
            "SELECT user_id, day, planned, actual FROM office_days"
            " WHERE user_id = $1 AND day BETWEEN $2 AND $3",
            user_id,
            start,
            end,
        )
        return [dict(r) for r in rows]

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM office_days WHERE user_id = $1", user_id)
