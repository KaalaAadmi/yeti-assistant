"""Postgres: connection pool, migrations (dbmate), and the stores the credentials and email use."""

import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID, uuid4

import asyncpg

from yeti.auth import ROLES, Account, User
from yeti.chat import Outcome, StoredTurn
from yeti.connectors.email import Person
from yeti.credentials import CachedRow
from yeti.settings import REPO_ROOT, BadSetting, Settings


def dbmate_url(settings: Settings) -> str:
    url = settings.asyncpg_dsn.replace("postgresql://", "postgres://", 1)
    return url if "sslmode" in url else f"{url}{'&' if '?' in url else '?'}sslmode=disable"


MIGRATIONS = REPO_ROOT / "core" / "migrations"


async def check_schema(settings: Settings) -> None:
    """Stop unless every migration this code ships with has been applied. Extra ones are fine: the
    previous image must still start after a rollback."""
    conn = await asyncpg.connect(settings.asyncpg_dsn)
    try:
        applied = {r["version"] for r in await conn.fetch("SELECT version FROM schema_migrations")}
    except Exception:  # boundary: no table yet, or no right to read it
        applied = set()
    finally:
        await conn.close()
    if behind := {f.name.split("_")[0] for f in MIGRATIONS.glob("*.sql")} - applied:
        raise BadSetting(f"the database is {len(behind)} migration(s) behind: run yeti-migrate")


async def run_migrations(settings: Settings) -> None:
    """Development applies them. Production only checks: its login can't change the schema."""
    if not settings.is_dev:
        return await check_schema(settings)
    if shutil.which("dbmate") is None:
        raise SystemExit("dbmate not found: brew install dbmate")
    proc = await asyncio.create_subprocess_exec(
        "dbmate",
        "--migrations-dir",
        str(MIGRATIONS),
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


@asynccontextmanager
async def as_user(pool: asyncpg.Pool, user_id: UUID) -> AsyncIterator[asyncpg.Connection]:
    """A transaction in which Postgres row-level security sees `user_id` (SET LOCAL, so it ends
    with the transaction and can never leak to the next user of the pooled connection)."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT set_config('yeti.user_id', $1, true)", str(user_id))
        yield conn


USER_COLUMNS = "id, display_name, role, personality, address, discord_id"


def _user(row) -> User:
    return User(
        row["id"],
        row["display_name"],
        row["role"],
        row["personality"],
        row["address"],
        row["discord_id"],
    )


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
            "INSERT INTO users (id, display_name, role, personality) VALUES ($1, $2, $3, $4)"
            " ON CONFLICT (id) DO NOTHING",
            [(u.id, u.display_name, u.role, u.personality) for u in users],
        )

    async def by_sub(self, sub: str) -> Account | None:
        row = await self._pool.fetchrow(
            f"SELECT {USER_COLUMNS}, removed_at FROM users"
            " WHERE authentik_sub = $1 AND purged_at IS NULL",
            sub,
        )
        return Account(_user(row), row["removed_at"]) if row else None

    async def has_owner(self) -> bool:
        return bool(await self._pool.fetchval("SELECT 1 FROM users WHERE role = 'owner'"))

    async def claim_owner(self, sub: str, email: str, name: str, personality: str) -> User | None:
        """Make the first owner, once. The lock is its own statement, so what follows sees what
        whoever held it before wrote."""
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('yeti.first_owner'))")
            row = await conn.fetchrow(
                f"SELECT {USER_COLUMNS} FROM users WHERE authentik_sub = $1 AND removed_at IS NULL",
                sub,
            )
            if row:  # the app's other requests, sent at the same moment
                return _user(row)
            if await conn.fetchval("SELECT 1 FROM users WHERE role = 'owner'"):
                return None
            row = await conn.fetchrow(
                "INSERT INTO users (id, display_name, role, personality, email, authentik_sub)"
                f" VALUES ($1, $2, 'owner', $3, $4, $5) RETURNING {USER_COLUMNS}",
                uuid4(),
                name,
                personality,
                email,
                sub,
            )
            return _user(row)

    async def by_role(self, role: str) -> User | None:
        row = await self._pool.fetchrow(
            f"SELECT {USER_COLUMNS} FROM users"
            " WHERE role = $1 AND removed_at IS NULL ORDER BY created_at LIMIT 1",
            role,
        )
        return _user(row) if row else None

    async def by_discord_id(self, discord_id: str) -> User | None:
        row = await self._pool.fetchrow(
            f"SELECT {USER_COLUMNS} FROM users WHERE discord_id = $1 AND removed_at IS NULL",
            discord_id,
        )
        return _user(row) if row else None

    async def set_discord(self, user_id: UUID, discord_id: str | None) -> None:
        """Link (or with None, unlink) a Discord account. One account belongs to one person, so
        whoever held it before loses it and becomes a guest on Discord."""
        async with self._pool.acquire() as conn, conn.transaction():
            if discord_id is not None:
                await conn.execute(
                    "UPDATE users SET discord_id = NULL WHERE discord_id = $1 AND id <> $2",
                    discord_id,
                    user_id,
                )
            await conn.execute(
                "UPDATE users SET discord_id = $2 WHERE id = $1", user_id, discord_id
            )

    async def set_settings(self, user_id: UUID, personality: str, address: str | None) -> None:
        await self._pool.execute(
            "UPDATE users SET personality = $2, address = $3 WHERE id = $1",
            user_id,
            personality,
            address,
        )

    async def by_id(self, user_id: UUID) -> User | None:
        row = await self._pool.fetchrow(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = $1 AND removed_at IS NULL", user_id
        )
        return _user(row) if row else None

    async def all(self) -> list[User]:
        rows = await self._pool.fetch(f"SELECT {USER_COLUMNS} FROM users WHERE removed_at IS NULL")
        users = [_user(r) for r in rows]
        return sorted(users, key=lambda u: ROLES.index(u.role))


class PgChatStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def conversation_owned_by(self, conversation_id: UUID, user: User) -> bool:
        if user.id is None:
            return False  # a guest from Discord has no conversations to resume
        # own only, even for Arnav: you can't talk in someone else's conversation. Arnav reads
        # other people's in the route (GET /v1/conversations/{id}), not here.
        return bool(
            await self._pool.fetchval(
                "SELECT 1 FROM conversations WHERE id = $1 AND user_id = $2",
                conversation_id,
                user.id,
            )
        )

    async def new_conversation(self, user: User, channel: str) -> UUID:
        return await self._pool.fetchval(
            "INSERT INTO conversations (id, user_id, channel) VALUES ($1, $2, $3) RETURNING id",
            uuid4(),
            user.id,
            channel,
        )

    async def recent_turns(self, conversation_id: UUID, limit: int) -> list[StoredTurn]:
        rows = await self._pool.fetch(
            "SELECT input_text, reply_text, used_fake_data, created_at, read_web, data_class"
            " FROM turns"
            " WHERE conversation_id = $1 ORDER BY created_at DESC LIMIT $2",
            conversation_id,
            limit,
        )
        return [StoredTurn(*r.values()) for r in reversed(rows)]

    async def begin_turn(
        self, turn_id: UUID, conversation_id: UUID, user: User, channel: str, text: str
    ) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "INSERT INTO turns (id, conversation_id, user_id, channel, input_text, status)"
                " VALUES ($1, $2, $3, $4, $5, 'error')",  # stays 'error' unless the turn finishes
                turn_id,
                conversation_id,
                user.id,
                channel,
                text,
            )
            await conn.execute(
                "UPDATE conversations SET last_at = now(), closed_at = NULL WHERE id = $1",
                conversation_id,
            )

    async def finish_turn(self, turn_id: UUID, outcome: Outcome) -> None:
        await self._pool.execute(
            "UPDATE turns SET reply_text = $2, model_role = $3, data_class = $4, status = $5,"
            " used_fake_data = $6, timings_ms = $7::jsonb, tokens_in = $8, tokens_out = $9,"
            " prompt_versions = $10::jsonb, read_web = $11, sources = $12::jsonb"
            " WHERE id = $1",
            turn_id,
            outcome.reply,
            outcome.role,
            outcome.data_class,
            outcome.status,
            outcome.used_fake_data,
            json.dumps(outcome.timings_ms),
            outcome.tokens_in,
            outcome.tokens_out,
            json.dumps(outcome.prompt_versions),
            outcome.read_web,
            json.dumps(outcome.sources),
        )

    # --- live status (yeti.live.StatusStore and RunningStore) ---
    async def set_live_status(self, turn_id: UUID, status: str) -> None:
        await self._pool.execute("UPDATE turns SET live_status = $2 WHERE id = $1", turn_id, status)

    async def save_agent_run(self, turn_id: UUID, run: dict) -> None:
        await self._pool.execute(
            "INSERT INTO agent_runs (id, turn_id, parent_run_id, task, role, model, data_class,"
            " status, tokens_in, tokens_out, started_at, finished_at)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, now(),"
            "  CASE WHEN $8 IN ('done','failed') THEN now() END)"
            " ON CONFLICT (id) DO UPDATE SET model = EXCLUDED.model, status = EXCLUDED.status,"
            " data_class = EXCLUDED.data_class, tokens_in = EXCLUDED.tokens_in,"
            " tokens_out = EXCLUDED.tokens_out, finished_at = EXCLUDED.finished_at",
            UUID(run["run_id"]),
            turn_id,
            UUID(run["parent_run_id"]) if run["parent_run_id"] else None,
            run["task"],
            run["role"],
            run["model"],
            run["data_class"],
            run["status"],
            run["tokens_in"],
            run["tokens_out"],
        )

    async def running_for(self, user_id: UUID, since: datetime) -> list[UUID]:
        rows = await self._pool.fetch(
            "SELECT id FROM turns WHERE user_id = $1 AND created_at >= $2"
            " AND live_status NOT IN ('done','failed') ORDER BY created_at",
            user_id,
            since,
        )
        return [r["id"] for r in rows]

    async def request_of(self, turn_id: UUID) -> dict | None:
        """A request as `live.RequestStatus.state` has it, rebuilt from Postgres."""
        turn = await self._pool.fetchrow(
            "SELECT id, user_id, conversation_id, channel, live_status, status FROM turns"
            " WHERE id = $1",
            turn_id,
        )
        if turn is None:
            return None
        runs = await self._pool.fetch(
            "SELECT * FROM agent_runs WHERE turn_id = $1 ORDER BY started_at, id", turn_id
        )
        finished = turn["live_status"] in ("done", "failed")
        return {
            "turn_id": str(turn["id"]),
            "user_id": str(turn["user_id"]),
            "conversation_id": str(turn["conversation_id"]),
            "channel": turn["channel"],
            "status": turn["live_status"],
            "outcome": turn["status"] if finished else None,
            "agents": [
                {
                    "run_id": str(r["id"]),
                    "parent_run_id": str(r["parent_run_id"]) if r["parent_run_id"] else None,
                    "task": r["task"],
                    "role": r["role"],
                    "model": r["model"],
                    "data_class": r["data_class"],
                    "status": r["status"],
                }
                for r in runs
            ],
        }

    async def fail_unfinished(self) -> int:
        """At start-up: a request a crash left running is over. It never finished."""
        done = await self._pool.execute(
            "UPDATE turns SET live_status = 'failed' WHERE live_status NOT IN ('done','failed')"
        )
        return int(done.rsplit(" ", 1)[-1])

    async def conversations(self, user: User) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT c.id, c.channel, c.last_at,"
            " (SELECT input_text FROM turns t WHERE t.conversation_id = c.id"
            "  ORDER BY t.created_at LIMIT 1) AS first_message"
            " FROM conversations c WHERE c.user_id = $1"
            # a home routine's runs are in History; here they would push real chats off the list
            " AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.conversation_id = c.id"
            "  AND t.channel = 'routine' AND t.input_text LIKE 'routine: %')"
            " ORDER BY c.last_at DESC LIMIT 50",
            user.id,
        )
        return [dict(r) for r in rows]

    async def history(self, conversation_id: UUID) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT id, input_text, reply_text, status, data_class, used_fake_data, created_at,"
            " channel, sources FROM turns WHERE conversation_id = $1 ORDER BY created_at",
            conversation_id,
        )
        return [{**r, "sources": json.loads(r["sources"])} for r in rows]
