"""Messages core wants the Discord bot to send, one row each.

The bot asks `GET /v1/discord/outbox`, which waits up to 25 seconds for a row (a long poll, woken by
Valkey pub/sub), sends each message, then `ack`s it. Four rules keep a message from being lost,
doubled or late:

- A row is handed to the bot with a claim. An ack is compare-and-set on `sent_at IS NULL`, so two
  bots, or a retry, send a message once. A claim not acked within two minutes lapses and the row
  goes out again.
- A row may carry `expires_at`. A "leave now" reminder is worthless later, so an expired row is
  never handed out.
- A DM that Discord refuses (closed DMs) is marked failed. The caller falls back to the web toast
  and the push log line.
- Rows that finished (sent, failed or expired) are deleted after seven days.

A row is a direct message to one person (`discord_dm`), or a short reply in the channel where a
request was made (`discord_reply`). A reply's words are fixed phrases with no person's data in them
(see `discord_out`). Its channel and message ids are cleared when it is sent or fails.
"""

import asyncio
import contextlib
import json
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from yeti import clock as clk

CHANNEL = "outbox:new"
WAIT_SECONDS = 25
RECLAIM = timedelta(minutes=2)
KEEP = timedelta(days=7)


DM, REPLY, PUSH = "discord_dm", "discord_reply", "push"


class OutboxStore(Protocol):
    async def add(
        self,
        user_id: UUID,
        body: str,
        at: datetime,
        expires_at: datetime | None = None,
        *,
        kind: str = DM,
        channel_id: str | None = None,
        reply_to_id: str | None = None,
        buttons: dict | None = None,
        discord_id: str | None = None,
    ) -> UUID: ...
    async def unsent(self, limit: int) -> list[dict]: ...
    async def due(self, limit: int, now: datetime) -> list[dict]: ...
    async def claim(self, outbox_id: UUID, now: datetime) -> bool: ...
    async def ack(self, outbox_id: UUID, at: datetime) -> bool: ...
    async def fail(self, outbox_id: UUID, at: datetime) -> dict | None: ...
    async def purge(self, cutoff: datetime) -> int: ...
    async def delete_of(self, user_id: UUID) -> None: ...


class Outbox:
    def __init__(
        self,
        store: OutboxStore,
        users,
        clock: clk.Clock,
        bus=None,
        owner_discord_id: str | None = None,
        access=None,
        push_sender=None,
    ):
        self.store, self.users, self.clock, self.bus = store, users, clock, bus
        self.owner_discord_id = owner_discord_id
        self.access = access
        self.push_sender = push_sender
        self.wait_seconds = WAIT_SECONDS

    async def push(
        self,
        user_id: UUID,
        kind: str,
        notice_id: UUID,
        *,
        badge: int = 0,
        ttl: timedelta | None = None,
    ) -> UUID:
        now = self.clock()
        body = json.dumps({"kind": kind, "notice_id": str(notice_id), "badge": badge})
        row_id = await self.store.add(
            user_id, body, now, now + ttl if ttl else None, kind=PUSH
        )
        if self.push_sender and self.access:
            tokens = await self.access.active_push_tokens(user_id)
            for token in tokens:
                delivered = await self.push_sender.send(token, kind, notice_id, badge)
                if not delivered:
                    await self.access.clear_push_token(token)
            await self.store.ack(row_id, now)
        elif self.bus:
            await self.bus.publish(CHANNEL, "new")
        return row_id

    async def notify(
        self,
        user_id: UUID,
        kind: str,
        notice_id: UUID,
        summary: str,
        *,
        buttons: dict | None = None,
        ttl: timedelta | None = None,
        badge: int = 0,
        action_data: dict | None = None,
    ) -> None:
        """Send a notice according to routing rules:
        - If setting is 'phone', sends push if active push token exists.
        - If setting is 'discord', sends Discord DM.
        - If setting is 'both', sends both.
        - If no setting, defaults to phone if active push token exists, else Discord.
        - Approvals always go to all active phones.
        """
        if self.access:
            await self.access.create_notice(notice_id, user_id, kind, summary, action_data)
            settings = await self.access.get_notice_settings(user_id)
            tokens = await self.access.active_push_tokens(user_id)
            channel = settings.get(kind)
            if not channel:
                channel = "phone" if tokens else "discord"

            is_approval = kind in ("approval", "approval_needed", "add_device")
            if is_approval or channel in ("phone", "both"):
                if tokens:
                    await self.push(user_id, kind, notice_id, badge=badge, ttl=ttl)
            if (channel in ("discord", "both")) and not (is_approval and channel != "both"):
                await self.dm_linked(user_id, summary, ttl=ttl, buttons=buttons)
        else:
            await self.dm_linked(user_id, summary, ttl=ttl, buttons=buttons)

    async def dm(
        self, user_id: UUID, body: str, ttl: timedelta | None = None, buttons: dict | None = None
    ) -> UUID:
        """`buttons` is `{says, day, options: [{label, value}]}`: Discord buttons under the DM."""
        now = self.clock()
        row_id = await self.store.add(
            user_id, body, now, now + ttl if ttl else None, buttons=buttons
        )
        if self.bus:
            await self.bus.publish(CHANNEL, "new")  # wakes a waiting long poll, in any process
        return row_id

    async def dm_account(self, discord_id: str, body: str) -> UUID:
        """A DM to a Discord account that may have no person yet: the answer to a link request."""
        row_id = await self.store.add(None, body, self.clock(), discord_id=discord_id)
        if self.bus:
            await self.bus.publish(CHANNEL, "new")
        return row_id

    async def reply(self, user_id: UUID, body: str, channel_id: str, reply_to_id: str) -> UUID:
        """A short reply in the channel where `user_id` made a request, under their message."""
        row_id = await self.store.add(
            user_id, body, self.clock(), kind=REPLY, channel_id=channel_id, reply_to_id=reply_to_id
        )
        if self.bus:
            await self.bus.publish(CHANNEL, "new")
        return row_id

    async def dm_linked(
        self, user_id: UUID, body: str, ttl: timedelta | None = None, buttons: dict | None = None
    ) -> UUID | None:
        """`dm`, but only for someone the bot can reach: a person with no Discord account gets
        nothing queued (their web toast is the delivery)."""
        user = await self.users.by_id(user_id)
        owner = user is not None and user.role == "owner" and self.owner_discord_id
        if user is None or not (owner or user.discord_id):
            return None
        return await self.dm(user_id, body, ttl, buttons)

    async def pending(self, owner_discord_id: str | None, limit: int = 20) -> list[dict]:
        """Messages to send now, each claimed for this bot, with the Discord id to send it to. A
        person with no Discord id (not linked) has nothing to send to, so their row is left for when
        they link."""
        out, now = [], self.clock()
        for row in await self.store.due(limit, now):
            if row["kind"] == REPLY:  # for a channel, not a person: no Discord id to look up
                if await self.store.claim(row["id"], now):
                    out.append(
                        {
                            "id": str(row["id"]),
                            "kind": REPLY,
                            "discord_id": None,
                            "body": row["body"],
                            "channel_id": row["channel_id"],
                            "reply_to_id": row["reply_to_id"],
                            "buttons": None,
                        }  # fmt: skip
                    )
                continue
            if row.get("discord_id"):  # an account with no person: send to that account
                discord_id = row["discord_id"]
            else:
                user = await self.users.by_id(row["user_id"])
                discord_id = owner_discord_id if user and user.role == "owner" else None
                discord_id = discord_id or (user.discord_id if user else None)
            if discord_id and await self.store.claim(row["id"], now):
                out.append(
                    {
                        "id": str(row["id"]),
                        "kind": DM,
                        "discord_id": discord_id,
                        "body": row["body"],
                        "channel_id": None,
                        "reply_to_id": None,
                        "buttons": row.get("buttons"),
                    }  # fmt: skip
                )
        return out

    async def poll(self, owner_discord_id: str | None) -> list[dict]:
        """`pending`, waiting up to `wait_seconds` for a row to arrive. Subscribes first and looks
        second, so a row added between the two is not missed."""
        if not self.bus:
            return await self.pending(owner_discord_id)
        async with self.bus.subscribe(CHANNEL) as messages:
            if rows := await self.pending(owner_discord_id):
                return rows
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self.wait_seconds):
                    async for _ in messages:
                        if rows := await self.pending(owner_discord_id):
                            return rows
        return []

    async def ack(self, outbox_id: UUID) -> bool:
        return await self.store.ack(outbox_id, self.clock())

    async def fail(self, outbox_id: UUID) -> dict | None:
        """Discord refused it. The row (to say who and what) if it was still open, else None."""
        return await self.store.fail(outbox_id, self.clock())

    async def purge(self, now: datetime) -> int:
        return await self.store.purge(now - KEEP)


def _open(row: dict) -> bool:
    return row["sent_at"] is None and row["failed_at"] is None


def _due(row: dict, now: datetime) -> bool:
    lapsed = row["claimed_at"] is None or now - row["claimed_at"] >= RECLAIM
    return _open(row) and lapsed and (row["expires_at"] is None or row["expires_at"] > now)


class MemoryOutbox:
    def __init__(self):
        self.rows: list[dict] = []

    async def add(
        self, user_id, body, at, expires_at=None, *, kind=DM, channel_id=None, reply_to_id=None,
        buttons=None, discord_id=None,
    ):  # fmt: skip
        row = {
            "discord_id": discord_id,
            "id": uuid4(), "user_id": user_id, "kind": kind, "body": body, "created_at": at,
            "sent_at": None, "claimed_at": None, "expires_at": expires_at, "failed_at": None,
            "channel_id": channel_id, "reply_to_id": reply_to_id, "buttons": buttons,
        }  # fmt: skip
        self.rows.append(row)
        return row["id"]

    async def unsent(self, limit):
        return [dict(r) for r in self.rows if _open(r)][:limit]

    async def due(self, limit, now):
        return [dict(r) for r in self.rows if _due(r, now)][:limit]

    async def claim(self, outbox_id, now):
        for row in self.rows:
            if row["id"] == outbox_id and _due(row, now):
                row["claimed_at"] = now
                return True
        return False

    async def ack(self, outbox_id, at):
        for row in self.rows:
            if row["id"] == outbox_id and row["sent_at"] is None:
                row.update(sent_at=at, channel_id=None, reply_to_id=None)
                return True
        return False

    async def fail(self, outbox_id, at):
        for row in self.rows:
            if row["id"] == outbox_id and _open(row):
                row["failed_at"] = at
                kept = dict(row)
                row.update(channel_id=None, reply_to_id=None)
                return kept
        return None

    async def purge(self, cutoff):
        keep = [
            r for r in self.rows
            if (r["sent_at"] or r["failed_at"] or r["expires_at"] or cutoff) >= cutoff
        ]  # fmt: skip
        gone, self.rows = len(self.rows) - len(keep), keep
        return gone

    async def delete_of(self, user_id):
        self.rows = [r for r in self.rows if r["user_id"] != user_id]


class PgOutbox:
    def __init__(self, pool):
        self._pool = pool

    async def add(
        self, user_id, body, at, expires_at=None, *, kind=DM, channel_id=None, reply_to_id=None,
        buttons=None, discord_id=None,
    ):  # fmt: skip
        return await self._pool.fetchval(
            "INSERT INTO outbox (id, user_id, kind, body, created_at, expires_at, channel_id,"
            " reply_to_id, buttons, discord_id)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10) RETURNING id",
            uuid4(),
            user_id,
            kind,
            body,
            at,
            expires_at,
            channel_id,
            reply_to_id,
            json.dumps(buttons) if buttons else None,
            discord_id,
        )

    async def unsent(self, limit):
        rows = await self._pool.fetch(
            "SELECT id, user_id, body, created_at FROM outbox"
            " WHERE sent_at IS NULL AND failed_at IS NULL ORDER BY created_at LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]

    _DUE = (
        "sent_at IS NULL AND failed_at IS NULL"
        " AND (claimed_at IS NULL OR claimed_at <= $1::timestamptz - interval '2 minutes')"
        " AND (expires_at IS NULL OR expires_at > $1)"
    )

    async def due(self, limit, now):
        rows = await self._pool.fetch(
            "SELECT id, user_id, kind, body, created_at, channel_id, reply_to_id, buttons,"
            " discord_id"
            f" FROM outbox WHERE {self._DUE} ORDER BY created_at LIMIT $2",
            now,
            limit,
        )
        return [{**r, "buttons": json.loads(r["buttons"]) if r["buttons"] else None} for r in rows]

    async def claim(self, outbox_id, now):
        got = await self._pool.fetchval(
            f"UPDATE outbox SET claimed_at = $1 WHERE id = $2 AND {self._DUE} RETURNING id",
            now,
            outbox_id,
        )
        return got is not None

    async def ack(self, outbox_id, at):
        got = await self._pool.fetchval(
            "UPDATE outbox SET sent_at = $2, channel_id = NULL, reply_to_id = NULL"
            " WHERE id = $1 AND sent_at IS NULL RETURNING id",
            outbox_id,
            at,
        )
        return got is not None

    async def fail(self, outbox_id, at):
        row = await self._pool.fetchrow(
            "WITH old AS (SELECT id, user_id, kind, body FROM outbox WHERE id = $1"
            " AND sent_at IS NULL AND failed_at IS NULL FOR UPDATE)"
            " UPDATE outbox o SET failed_at = $2, channel_id = NULL, reply_to_id = NULL"
            " FROM old WHERE o.id = old.id RETURNING old.id, old.user_id, old.kind, old.body",
            outbox_id,
            at,
        )
        return dict(row) if row else None

    async def purge(self, cutoff):
        done = await self._pool.execute(
            "DELETE FROM outbox WHERE COALESCE(sent_at, failed_at, expires_at) < $1", cutoff
        )
        return int(done.split()[-1])

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM outbox WHERE user_id = $1", user_id)
