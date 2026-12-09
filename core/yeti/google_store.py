"""Where a person's Google account and ticked calendars are kept. The tokens arrive already
encrypted: this module never sees one in the clear."""

from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

PROVIDER = "google"


class GoogleStore(Protocol):
    async def account(self, user_id: UUID) -> dict | None: ...
    async def save(
        self, user_id: UUID, scopes: list[str], token_enc: bytes, expires_at: datetime
    ) -> None: ...
    async def update_token(self, user_id: UUID, token_enc: bytes, expires_at: datetime) -> None: ...
    async def mark_lost(self, user_id: UUID, at: datetime) -> bool: ...
    async def delete(self, user_id: UUID) -> None: ...
    async def ticks(self, user_id: UUID) -> list[dict]: ...
    async def set_ticks(self, user_id: UUID, ticks: list[dict]) -> None: ...


class MemoryGoogleStore:
    def __init__(self):
        self.accounts: dict[UUID, dict] = {}
        self._ticks: dict[UUID, list[dict]] = {}

    async def account(self, user_id):
        row = self.accounts.get(user_id)
        return dict(row) if row else None

    async def save(self, user_id, scopes, token_enc, expires_at):
        self.accounts[user_id] = {
            "scopes": list(scopes), "token_enc": token_enc, "expires_at": expires_at,
            "disconnected_at": None,
        }  # fmt: skip

    async def update_token(self, user_id, token_enc, expires_at):
        if row := self.accounts.get(user_id):
            row.update(token_enc=token_enc, expires_at=expires_at)

    async def mark_lost(self, user_id, at):
        row = self.accounts.get(user_id)
        if not row or row["disconnected_at"]:
            return False
        row["disconnected_at"] = at
        return True

    async def delete(self, user_id):
        self.accounts.pop(user_id, None)
        self._ticks.pop(user_id, None)

    async def ticks(self, user_id):
        return [dict(t) for t in self._ticks.get(user_id, [])]

    async def set_ticks(self, user_id, ticks):
        self._ticks[user_id] = [dict(t) for t in ticks]


class PgGoogleStore:
    def __init__(self, pool):
        self._pool = pool

    async def account(self, user_id):
        row = await self._pool.fetchrow(
            "SELECT scopes, token_enc, expires_at, disconnected_at FROM connector_accounts"
            " WHERE user_id = $1 AND provider = $2",
            user_id,
            PROVIDER,
        )
        return dict(row) if row else None

    async def save(self, user_id, scopes, token_enc, expires_at):
        await self._pool.execute(
            "INSERT INTO connector_accounts (id, user_id, provider, scopes, token_enc, expires_at)"
            " VALUES ($1, $2, $3, $4, $5, $6)"
            " ON CONFLICT (user_id, provider) DO UPDATE SET scopes = $4, token_enc = $5,"
            " expires_at = $6, disconnected_at = NULL",
            uuid4(),
            user_id,
            PROVIDER,
            scopes,
            token_enc,
            expires_at,
        )

    async def update_token(self, user_id, token_enc, expires_at):
        await self._pool.execute(
            "UPDATE connector_accounts SET token_enc = $3, expires_at = $4"
            " WHERE user_id = $1 AND provider = $2",
            user_id,
            PROVIDER,
            token_enc,
            expires_at,
        )

    async def mark_lost(self, user_id, at):
        got = await self._pool.fetchval(
            "UPDATE connector_accounts SET disconnected_at = $3 WHERE user_id = $1"
            " AND provider = $2 AND disconnected_at IS NULL RETURNING id",
            user_id,
            PROVIDER,
            at,
        )
        return got is not None

    async def delete(self, user_id):
        await self._pool.execute(
            "DELETE FROM connector_accounts WHERE user_id = $1 AND provider = $2",
            user_id,
            PROVIDER,
        )
        await self._pool.execute("DELETE FROM calendar_ticks WHERE user_id = $1", user_id)

    async def ticks(self, user_id):
        rows = await self._pool.fetch(
            "SELECT calendar_id, summary FROM calendar_ticks WHERE user_id = $1 ORDER BY summary",
            user_id,
        )
        return [dict(r) for r in rows]

    async def set_ticks(self, user_id, ticks):
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM calendar_ticks WHERE user_id = $1", user_id)
            for t in ticks:
                await conn.execute(
                    "INSERT INTO calendar_ticks (user_id, calendar_id, summary)"
                    " VALUES ($1, $2, $3)",
                    user_id,
                    t["calendar_id"],
                    t["summary"],
                )
