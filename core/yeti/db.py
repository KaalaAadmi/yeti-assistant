"""Postgres: connection pool, migrations (dbmate), and the stores the credentials and email use."""

import asyncio
import os
import shutil
from datetime import datetime
from uuid import UUID

import asyncpg

from yeti.auth import ROLES, User
from yeti.connectors.email import Person
from yeti.credentials import CachedRow
from yeti.settings import REPO_ROOT, Settings


def dbmate_url(settings: Settings) -> str:
    url = settings.asyncpg_dsn.replace("postgresql://", "postgres://", 1)
    return url if "sslmode" in url else f"{url}{'&' if '?' in url else '?'}sslmode=disable"


async def run_migrations(settings: Settings) -> None:
    if shutil.which("dbmate") is None:
        raise SystemExit("dbmate not found: brew install dbmate")
    proc = await asyncio.create_subprocess_exec(
        "dbmate",
        "--migrations-dir",
        str(REPO_ROOT / "core" / "migrations"),
        "--no-dump-schema",
        "up",
        env={"DATABASE_URL": dbmate_url(settings), "PATH": os.environ.get("PATH", "")},
        stderr=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0:
        # dbmate echoes the URL (with the password) on connection errors: say only that it failed.
        raise SystemExit("Migrations failed. Run dbmate up by hand to see why.")


async def connect(settings: Settings) -> asyncpg.Pool:
    return await asyncpg.create_pool(settings.asyncpg_dsn, min_size=1, max_size=5)


class PgCacheStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def load(self) -> list[CachedRow]:
        rows = await self._pool.fetch("SELECT * FROM credential_cache")
        return [
            CachedRow(
                r["item_name"],
                r["username"],
                bytes(r["secret_enc"]),
                r["base_url"],
                r["fetched_at"],
            )
            for r in rows
        ]

    async def replace(self, rows: list[CachedRow]) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM credential_cache")
            await conn.executemany(
                "INSERT INTO credential_cache"
                " (item_name, username, secret_enc, base_url, fetched_at)"
                " VALUES ($1, $2, $3, $4, $5)",
                [(r.item_name, r.username, r.secret_enc, r.base_url, r.fetched_at) for r in rows],
            )


class PgEmailStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def find_person(self, name: str) -> Person | None:
        row = await self._pool.fetchrow(
            "SELECT id, display_name, email FROM users WHERE lower(display_name) = lower($1)", name
        )
        return Person(row["id"], row["display_name"], row["email"]) if row else None

    async def count_since(self, since: datetime) -> int:
        return await self._pool.fetchval(
            "SELECT count(*) FROM email_log WHERE sent_at >= $1", since
        )

    async def record(
        self,
        to_user: UUID,
        subject: str,
        turn_id: UUID | None,
        approval_id: UUID | None,
        dev_redirected: bool,
    ) -> None:
        await self._pool.execute(
            "INSERT INTO email_log (to_user, subject, turn_id, approval_id, dev_redirected)"
            " VALUES ($1, $2, $3, $4, $5)",
            to_user,
            subject,
            turn_id,
            approval_id,
            dev_redirected,
        )


class PgUserStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def add_missing(self, users: list[User]) -> None:
        await self._pool.executemany(
            "INSERT INTO users (id, display_name, role) VALUES ($1, $2, $3)"
            " ON CONFLICT (id) DO NOTHING",
            [(u.id, u.display_name, u.role) for u in users],
        )

    async def by_role(self, role: str) -> User | None:
        row = await self._pool.fetchrow(
            "SELECT id, display_name, role FROM users WHERE role = $1 ORDER BY created_at LIMIT 1",
            role,
        )
        return User(row["id"], row["display_name"], row["role"]) if row else None

    async def all(self) -> list[User]:
        rows = await self._pool.fetch("SELECT id, display_name, role FROM users")
        users = [User(r["id"], r["display_name"], r["role"]) for r in rows]
        return sorted(users, key=lambda u: ROLES.index(u.role))
