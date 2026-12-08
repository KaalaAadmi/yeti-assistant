"""Runs routines once a day per person, from the worker's minute tick or the dev route.

A routine is a function of `(person, config, now, day)`. The runner never reads the wall clock.
It claims `(person, routine, day)` before it runs, so two workers, a restart or a second request
cannot send a day twice (the unique index `routine_runs_once`, or the same check in memory).
"""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4

from yeti import clock as clk
from yeti.auth import User

log = logging.getLogger("yeti.runner")

Handler = Callable[[User, dict, datetime, date], Awaitable[dict | None]]


class RunStore(Protocol):
    async def claim(self, user_id: UUID, name: str, day: date, enabled: bool) -> UUID | None: ...
    async def finish(self, run_id: UUID, status: str, output: dict | None) -> None: ...
    async def output(self, user_id: UUID, name: str, day: date) -> dict | None: ...


@dataclass
class Spec:
    fn: Handler
    for_day: Callable[[datetime], date]
    at_key: str | None = None  # the config key holding its time, or None: not on the clock
    late_minutes: int = 120  # how long after `at` a restarted worker may still run it


def tomorrow(now: datetime) -> date:
    return clk.today(now) + timedelta(days=1)


class Runner:
    def __init__(self, routines, runs: RunStore, users):
        self.routines, self.runs, self.users = routines, runs, users
        self.specs: dict[str, Spec] = {}

    @property
    def names(self) -> list[str]:
        return list(self.specs)

    def register(self, name: str, fn: Handler, *, for_day=clk.today, at_key=None, late_minutes=120):
        self.specs[name] = Spec(fn, for_day, at_key, late_minutes)

    async def run(
        self, name: str, user: User, now: datetime, day: date | None = None, *, force: bool = False
    ) -> dict:
        """Run one routine for one person, once for its day. `force` is for the dev route."""
        spec = self.specs[name]
        day = day or spec.for_day(now)
        state = await self.routines.get(user, name)
        run_id = None
        if not force:
            run_id = await self.runs.claim(user.id, name, day, state["enabled"])
            if run_id is None:
                return {"status": "already_ran", "day": day.isoformat()}
        try:
            output = await spec.fn(user, state["config"], now, day) or {}
            status = "skipped" if "skipped" in output else "ok"
        except Exception as err:  # boundary: one person's failure never stops the others
            log.exception("Routine %s failed for %s", name, user.display_name)
            output, status = {"error": type(err).__name__}, "error"
        if run_id:
            await self.runs.finish(run_id, status, output)
        return {"status": status, "day": day.isoformat(), "output": output}

    async def tick(self, now: datetime) -> list[tuple[str, UUID, dict]]:
        """Run what is due for everyone: past its time today, and not later than `late_minutes`."""
        ran = []
        for name, spec in self.specs.items():
            if spec.at_key is None:
                continue
            for user, cfg in await self.routines.enabled_for(name, self.users):
                due = clk.at_local(clk.today(now), clk.parse_time(cfg[spec.at_key]))
                if not due <= now < due + timedelta(minutes=spec.late_minutes):
                    continue
                result = await self.run(name, user, now)
                if result["status"] != "already_ran":
                    ran.append((name, user.id, result))
        return ran


class MemoryRuns:
    def __init__(self):
        self.rows: dict[tuple[UUID, str, date], dict] = {}

    async def claim(self, user_id, name, day, enabled):
        key = (user_id, name, day)
        if key in self.rows:
            return None
        run_id = uuid4()
        self.rows[key] = {"id": run_id, "status": "running", "output": None}
        return run_id

    async def finish(self, run_id, status, output):
        for row in self.rows.values():
            if row["id"] == run_id:
                row.update(status=status, output=output)

    async def output(self, user_id, name, day):
        row = self.rows.get((user_id, name, day))
        return row["output"] if row else None


class PgRuns:
    def __init__(self, pool):
        self._pool = pool

    async def claim(self, user_id, name, day, enabled):
        async with self._pool.acquire() as conn, conn.transaction():
            routine = await conn.fetchval(
                "INSERT INTO routines (id, user_id, name, enabled) VALUES ($1, $2, $3, $4)"
                " ON CONFLICT (user_id, name) DO UPDATE SET name = routines.name RETURNING id",
                uuid4(),
                user_id,
                name,
                enabled,
            )
            return await conn.fetchval(
                "INSERT INTO routine_runs (id, routine_id, status, for_day)"
                " VALUES ($1, $2, 'running', $3) ON CONFLICT DO NOTHING RETURNING id",
                uuid4(),
                routine,
                day,
            )

    async def finish(self, run_id, status, output):
        await self._pool.execute(
            "UPDATE routine_runs SET status = $2, output = $3::jsonb, finished_at = now()"
            " WHERE id = $1",
            run_id,
            status,
            json.dumps(output) if output is not None else None,
        )

    async def output(self, user_id, name, day):
        raw: Any = await self._pool.fetchval(
            "SELECT r.output FROM routine_runs r JOIN routines t ON t.id = r.routine_id"
            " WHERE t.user_id = $1 AND t.name = $2 AND r.for_day = $3",
            user_id,
            name,
            day,
        )
        return json.loads(raw) if isinstance(raw, str) else raw
