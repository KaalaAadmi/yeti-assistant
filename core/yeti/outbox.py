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
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from yeti import clock as clk
from yeti.push import APPROVAL_KINDS, GONE, RETRY

CHANNEL = "outbox:new"
WAIT_SECONDS = 25
RECLAIM = timedelta(minutes=2)
KEEP = timedelta(days=7)
# A push Apple could not take is tried again after each wait here, then given up on (5 tries).
PUSH_BACKOFF = [
    timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10), timedelta(hours=1)
]  # fmt: skip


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
    async def due(self, limit: int, now: datetime, *, push: bool = False) -> list[dict]: ...
    async def retry_later(self, outbox_id: UUID, retry_at: datetime) -> None: ...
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
        badge: Callable[[UUID], Awaitable[int]] | None = None,
    ):
        self.store, self.users, self.clock, self.bus = store, users, clock, bus
        self.owner_discord_id = owner_discord_id
        self.access = access
        self.push_sender = push_sender
        self.badge = badge  # the person's waiting approvals, asked at send time
        self.wait_seconds = WAIT_SECONDS

    async def push(
        self, user_id: UUID, kind: str, notice_id: UUID, *, ttl: timedelta | None = None
    ) -> int:
        """Queue one push row for each of the person's phones, then try them once. A row that
        Apple could not take stays queued for `send_pushes`. Returns how many rows were queued."""
        tokens = await self.access.active_push_tokens(user_id) if self.access else []
        now = self.clock()
        for token in tokens:
            body = json.dumps({"kind": kind, "notice_id": str(notice_id), "token": token})
            await self.store.add(user_id, body, now, now + ttl if ttl else None, kind=PUSH)
        if tokens:
            await self.send_pushes()
        return len(tokens)

    async def send_pushes(self, limit: int = 50) -> int:
        """Send every push row that is due. 410 clears the token. Anything else that fails is tried
        again later, and given up on after the last wait. Returns how many were delivered."""
        if not self.push_sender:
            return 0
        sent, now = 0, self.clock()
        for row in await self.store.due(limit, now, push=True):
            if not await self.store.claim(row["id"], now):
                continue
            data = json.loads(row["body"])
            badge = await self.badge(row["user_id"]) if self.badge else 0
            result = await self.push_sender.send(
                data["token"], data["kind"], UUID(data["notice_id"]), badge
            )
            if result == GONE:
                await self.access.clear_push_token(data["token"])
                await self.store.ack(row["id"], now)
            elif result == RETRY:
                attempts = row["attempts"] + 1
                if attempts > len(PUSH_BACKOFF):
                    await self.store.fail(row["id"], now)
                else:
                    await self.store.retry_later(row["id"], now + PUSH_BACKOFF[attempts - 1])
            else:
                await self.store.ack(row["id"], now)
                sent += 1
        return sent

    async def announce(self, user_id: UUID, text: str) -> None:
        """A change to the person's approval phones, told everywhere they can see it: the web
        toast, a push to their other active phones, and a Discord DM when they have one linked.
        The push line is fixed. `text` is the web and Discord wording."""
        notice_id = uuid4()
        if self.access:
            await self.access.create_notice(notice_id, user_id, "device_announcement", text)
            await self.push(user_id, "device_announcement", notice_id)
        await self.dm_linked(user_id, text)

    async def notify(
        self,
        user_id: UUID,
        kind: str,
        notice_id: UUID,
        summary: str,
        *,
        buttons: dict | None = None,
        ttl: timedelta | None = None,
        action_data: dict | None = None,
        queue_unlinked: bool = False,
    ) -> None:
        """Send a notice by the person's choice for this kind: 'phone', 'discord' or 'both'. With
        no choice, an active phone with a token gets a push and otherwise Discord gets a DM. A
        phone choice with no phone to reach falls back to Discord. An approval always goes to the
        approver's phones and goes to Discord only when they chose 'both'. The badge is worked out
        when each push is sent. `queue_unlinked` queues the Discord message even for a person with
        no Discord account yet (the routines always did)."""
        discord = self.dm if queue_unlinked else self.dm_linked
        if not self.access:
            await discord(user_id, summary, ttl=ttl, buttons=buttons)
            return
        await self.access.create_notice(notice_id, user_id, kind, summary, action_data)
        choice = (await self.access.get_notice_settings(user_id)).get(kind)
        has_phone = bool(await self.access.active_push_tokens(user_id))
        if kind in APPROVAL_KINDS:
            await self.push(user_id, kind, notice_id, ttl=ttl)
            if choice == "both":
                await discord(user_id, summary, ttl=ttl, buttons=buttons)
            return
        channel = choice or ("phone" if has_phone else "discord")
        if channel == "phone" and not has_phone:
            channel = "discord"
        if channel in ("phone", "both"):
            await self.push(user_id, kind, notice_id, ttl=ttl)
        if channel in ("discord", "both"):
            await discord(user_id, summary, ttl=ttl, buttons=buttons)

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
    waited = row.get("retry_at") is None or row["retry_at"] <= now
    live = row["expires_at"] is None or row["expires_at"] > now
    return _open(row) and lapsed and waited and live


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
            "attempts": 0, "retry_at": None,
        }  # fmt: skip
        self.rows.append(row)
        return row["id"]

    async def unsent(self, limit):
        return [dict(r) for r in self.rows if _open(r)][:limit]

    async def due(self, limit, now, *, push=False):
        return [dict(r) for r in self.rows if _due(r, now) and (r["kind"] == PUSH) == push][:limit]

    async def retry_later(self, outbox_id, retry_at):
        for row in self.rows:
            if row["id"] == outbox_id:
                row.update(attempts=row["attempts"] + 1, retry_at=retry_at, claimed_at=None)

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
        " AND (retry_at IS NULL OR retry_at <= $1)"
        " AND (expires_at IS NULL OR expires_at > $1)"
    )

    async def due(self, limit, now, *, push=False):
        rows = await self._pool.fetch(
            "SELECT id, user_id, kind, body, created_at, channel_id, reply_to_id, buttons,"
            " discord_id, attempts"
            f" FROM outbox WHERE {self._DUE} AND (kind = 'push') = $3 ORDER BY created_at LIMIT $2",
            now,
            limit,
            push,
        )
        return [{**r, "buttons": json.loads(r["buttons"]) if r["buttons"] else None} for r in rows]

    async def retry_later(self, outbox_id, retry_at):
        await self._pool.execute(
            "UPDATE outbox SET attempts = attempts + 1, retry_at = $2, claimed_at = NULL"
            " WHERE id = $1",
            outbox_id,
            retry_at,
        )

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
