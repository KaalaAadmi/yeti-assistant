"""`eval_runs`: one row per run, and the check that a prompt change didn't lower a score."""

import json
from typing import Protocol
from uuid import uuid4

import asyncpg

from yeti.evals.runner import Run

HISTORY = 50  # rows `--compare` looks back through


class EvalStore(Protocol):
    async def save(self, run: Run) -> None: ...
    async def recent(self) -> list[dict]:
        """The newest rows, newest first."""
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

    async def recent(self) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT roles, passed, total, details, created_at FROM eval_runs"
            " ORDER BY created_at DESC LIMIT $1",
            HISTORY,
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

    async def recent(self) -> list[dict]:
        return self.rows[::-1][:HISTORY]


def _fraction(group: dict) -> float:
    return group["passed"] / group["total"]


def _models(row: dict, roles: list[str]) -> dict:
    return {r: row["roles"].get(r) for r in roles}


def _earlier(rows: list[dict], group: str, roles: list[str], models: dict) -> dict | None:
    """The latest row before the newest that scored this group on the same models."""
    for row in rows:
        scored = row["details"]["groups"].get(group)
        if scored and scored["total"] and _models(row, roles) == models:
            return scored
    return None


async def compare(store: EvalStore) -> tuple[bool, str]:
    """(ok, what to print). Per prompt: the newest row against the latest earlier row that scored
    the same prompt with the same model for each role the prompt's cases ran on. A prompt with
    nothing to compare against is reported, never failed."""
    rows = await store.recent()
    if not rows:
        return True, "No run to compare."
    newest, older = rows[0], rows[1:]
    lines, ok = [], True
    for group, now in sorted(newest["details"]["groups"].items()):
        if not now["total"]:
            continue
        roles = newest["details"].get("group_roles", {}).get(group) or sorted(newest["roles"])
        before = _earlier(older, group, roles, _models(newest, roles))
        if before is None:
            lines.append(f"{group:<20} {now['passed']}/{now['total']}   no earlier run to compare")
            continue
        dropped = _fraction(now) < _fraction(before) - 1e-9
        ok &= not dropped
        lines.append(
            f"{group:<20} {before['passed']}/{before['total']} -> "
            f"{now['passed']}/{now['total']}{'   DROPPED' if dropped else ''}"
        )
    if not lines:
        return True, "The newest run scored no prompt."
    verdict = "No prompt's score dropped." if ok else "A prompt's score dropped. Do not ship it."
    return ok, "\n".join([*lines, "", verdict])
