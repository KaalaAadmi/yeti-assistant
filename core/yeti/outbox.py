"""Messages core wants the Discord bot to send, one row each.

The bot polls `unsent`, sends, then `ack`s. An ack is compare-and-set on `sent_at IS NULL`, so two
bots, or a retry, send a message once. The text is private to its person, so a row is only ever
a direct message to that person, never a channel post.
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from yeti import clock as clk


class OutboxStore(Protocol):
    async def add(self, user_id: UUID, body: str, at: datetime) -> UUID: ...
    async def unsent(self, limit: int) -> list[dict]: ...
    async def ack(self, outbox_id: UUID, at: datetime) -> bool: ...
    async def delete_of(self, user_id: UUID) -> None: ...


class Outbox:
    def __init__(self, store: OutboxStore, users, clock: clk.Clock):
        self.store, self.users, self.clock = store, users, clock

    async def dm(self, user_id: UUID, body: str) -> UUID:
        return await self.store.add(user_id, body, self.clock())

    async def pending(self, owner_discord_id: str | None, limit: int = 20) -> list[dict]:
        """Unsent messages with the Discord id to send each to. A person with no Discord id (not
        linked) has nothing to send to, so their row is left for when they link."""
        out = []
        for row in await self.store.unsent(limit):
            user = await self.users.by_id(row["user_id"])
            discord_id = owner_discord_id if user and user.role == "owner" else None
            discord_id = discord_id or (user.discord_id if user else None)
            if discord_id:
                out.append({"id": str(row["id"]), "discord_id": discord_id, "body": row["body"]})
        return out

    async def ack(self, outbox_id: UUID) -> bool:
        return await self.store.ack(outbox_id, self.clock())


class MemoryOutbox:
    def __init__(self):
        self.rows: list[dict] = []

    async def add(self, user_id, body, at):
        row = {"id": uuid4(), "user_id": user_id, "body": body, "created_at": at, "sent_at": None}
        self.rows.append(row)
        return row["id"]

    async def unsent(self, limit):
        return [dict(r) for r in self.rows if r["sent_at"] is None][:limit]

    async def ack(self, outbox_id, at):
        for row in self.rows:
            if row["id"] == outbox_id and row["sent_at"] is None:
                row["sent_at"] = at
                return True
        return False

    async def delete_of(self, user_id):
        self.rows = [r for r in self.rows if r["user_id"] != user_id]


class PgOutbox:
    def __init__(self, pool):
        self._pool = pool

    async def add(self, user_id, body, at):
        return await self._pool.fetchval(
            "INSERT INTO outbox (id, user_id, kind, body, created_at)"
            " VALUES ($1, $2, 'discord_dm', $3, $4) RETURNING id",
            uuid4(),
            user_id,
            body,
            at,
        )

    async def unsent(self, limit):
        rows = await self._pool.fetch(
            "SELECT id, user_id, body, created_at FROM outbox WHERE sent_at IS NULL"
            " ORDER BY created_at LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]

    async def ack(self, outbox_id, at):
        got = await self._pool.fetchval(
            "UPDATE outbox SET sent_at = $2 WHERE id = $1 AND sent_at IS NULL RETURNING id",
            outbox_id,
            at,
        )
        return got is not None

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM outbox WHERE user_id = $1", user_id)
