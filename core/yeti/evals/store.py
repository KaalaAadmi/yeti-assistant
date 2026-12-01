"""`eval_runs`: one row per run, and the check that a prompt change didn't lower a score."""

import json
from typing import Protocol
from uuid import uuid4

import asyncpg

from yeti.evals.runner import Run


class EvalStore(Protocol):
    async def save(self, run: Run) -> None: ...
    async def newest_two(self) -> list[dict]:
        """The two newest runs that used the same roles as the newest run overall, newest first."""
        ...


class PgEvalStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def save(self, run: Run) -> None:
        await self._pool.execute(
            "INSERT INTO eval_runs (id, roles, passed, total, details)"
            " VALUES ($1, $2::jsonb, $3, $4, $5::jsonb)",
            uuid4(),
            json.dumps(run.roles),
            run.passed,
            run.total,
            json.dumps(run.details()),
        )

    async def newest_two(self) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT roles, passed, total, details, created_at FROM eval_runs"
            " WHERE roles = (SELECT roles FROM eval_runs ORDER BY created_at DESC LIMIT 1)"
            " ORDER BY created_at DESC LIMIT 2"
        )
        return [
            {**dict(r), "roles": _json(r["roles"]), "details": _json(r["details"])} for r in rows
        ]


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


class MemoryEvalStore:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    async def save(self, run: Run) -> None:
        self.rows.append(
            {
                "roles": run.roles,
                "passed": run.passed,
                "total": run.total,
                "details": json.loads(json.dumps(run.details())),
            }
        )

    async def newest_two(self) -> list[dict]:
        if not self.rows:
            return []
        same = [r for r in self.rows if r["roles"] == self.rows[-1]["roles"]]
        return same[::-1][:2]


def _fraction(row: dict) -> float:
    return row["passed"] / row["total"]


async def compare(store: EvalStore) -> tuple[bool, str]:
    """(ok, what to print). Not ok when any prompt's score is lower than in the run before it."""
    rows = await store.newest_two()
    if len(rows) < 2:
        return True, "No earlier run with the same models to compare with."
    new, old = rows[0]["details"]["groups"], rows[1]["details"]["groups"]
    lines, ok = [], True
    for group in sorted(new.keys() & old.keys()):
        if not new[group]["total"] or not old[group]["total"]:
            continue
        before, now = _fraction(old[group]), _fraction(new[group])
        dropped = now < before - 1e-9
        ok &= not dropped
        lines.append(
            f"{group:<20} {old[group]['passed']}/{old[group]['total']} -> "
            f"{new[group]['passed']}/{new[group]['total']}{'   DROPPED' if dropped else ''}"
        )
    if not lines:
        return True, "The two runs have no prompt in common."
    verdict = "No prompt's score dropped." if ok else "A prompt's score dropped. Do not ship it."
    return ok, "\n".join([*lines, "", verdict])
