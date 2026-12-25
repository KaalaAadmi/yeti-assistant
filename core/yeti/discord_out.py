"""Telling Discord how an approval ended.

A request made in Discord that needs approval gets "Waiting for your approval in the app". The bot
then tells core where it said that (`origins`: turn, channel, message). When the approval is
decided and its action runs, fails, is rejected or expires, core posts the outcome where the
request was made.

What goes where:

- A private turn, or a request made in a DM, gets the outcome by DM, with the words (the summary and
  what the action answered). A person's own DM is the one place those words may go.
- Any other request gets a reply under the person's own message in the channel. It is one of four
  fixed phrases. It never has the summary, a tool name, the result, or anyone's name, so a channel
  learns only that something ended.

The channel and message ids are deleted when the outbox row is made (`take`), and the outbox row
clears them again when it is sent or fails. A request that never got an outcome loses its ids after
a day (`purge`). An approval nobody decides is expired by the worker, which is an outcome too
(`ApprovalService.expire_lapsed`).
"""

import logging
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from yeti.approvals import Approval

log = logging.getLogger("yeti.discord_out")

KEEP = timedelta(days=2)  # an approval lives 24 hours at most (a waiting routine)
WORDS = 1500  # a DM is 2000 characters; leave room for the summary

PHRASES = {
    "ran": "That's approved and done.",
    "failed": "That was approved, but it didn't go through.",
    "rejected": "That was rejected, so I didn't do it.",
    "expired": "That approval expired, so I didn't do it.",
}


def kind_of(a: Approval) -> str:
    if a.status == "rejected":
        return "rejected"
    if a.status == "expired":
        return "expired"
    return "ran" if a.outcome == "ran" else "failed"


def dm_words(a: Approval) -> str:
    """The outcome with its words, for the person's own DMs only."""
    what = f"“{a.summary}”"
    match kind_of(a):
        case "ran":
            return f"Approved and done: {what}. {a.result or ''}".strip()[:WORDS]
        case "failed":
            return f"Approved, but it didn't go through: {what}. {a.result or ''}".strip()[:WORDS]
        case "rejected":
            return f"Rejected, so I didn't do it: {what}."
        case _:
            return f"The approval for {what} expired, so I didn't do it."


class OriginStore(Protocol):
    async def add(
        self, turn_id: UUID, user_id: UUID, channel_id: str, message_id: str, dm: bool, at: datetime
    ) -> None: ...
    async def take(self, turn_id: UUID) -> dict | None:
        """The origin of this turn, deleted as it is read: it is used once."""
        ...

    async def purge(self, cutoff: datetime) -> int: ...


class MemoryOrigins:
    def __init__(self):
        self.rows: dict[UUID, dict] = {}

    async def add(self, turn_id, user_id, channel_id, message_id, dm, at):
        self.rows[turn_id] = dict(
            turn_id=turn_id, user_id=user_id, channel_id=channel_id, message_id=message_id,
            dm=dm, created_at=at,
        )  # fmt: skip

    async def take(self, turn_id):
        return self.rows.pop(turn_id, None)

    async def purge(self, cutoff):
        old = [t for t, r in self.rows.items() if r["created_at"] < cutoff]
        for t in old:
            del self.rows[t]
        return len(old)


class PgOrigins:
    def __init__(self, pool):
        self._pool = pool

    async def add(self, turn_id, user_id, channel_id, message_id, dm, at):
        await self._pool.execute(
            "INSERT INTO discord_origins (turn_id, user_id, channel_id, message_id, dm, created_at)"
            " VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (turn_id) DO UPDATE"
            " SET channel_id = $3, message_id = $4, dm = $5",
            turn_id, user_id, channel_id, message_id, dm, at,
        )  # fmt: skip

    async def take(self, turn_id):
        row = await self._pool.fetchrow(
            "DELETE FROM discord_origins WHERE turn_id = $1"
            " RETURNING turn_id, user_id, channel_id, message_id, dm",
            turn_id,
        )
        return dict(row) if row else None

    async def purge(self, cutoff):
        done = await self._pool.execute("DELETE FROM discord_origins WHERE created_at < $1", cutoff)
        return int(done.split()[-1])


class Outcomes:
    """Queues the outcome of an approval made from Discord. Built by core and by the worker."""

    def __init__(self, origins: OriginStore, outbox, clock):
        self.origins, self.outbox, self.clock = origins, outbox, clock

    async def remember(
        self, turn_id: UUID, user_id: UUID, channel_id: str, message_id: str, dm: bool
    ) -> None:
        await self.origins.add(turn_id, user_id, channel_id, message_id, dm, self.clock())

    async def closed(self, a: Approval) -> bool:
        """The approval ended. Queue the outcome if it was asked from Discord, once (reading the
        origin deletes it). Never raises: Discord being down must not undo a decision."""
        if a.turn_id is None or a.requested_by is None:
            return False
        try:
            origin = await self.origins.take(a.turn_id)
            if origin is None or origin["user_id"] != a.requested_by:
                return False
            if origin["dm"]:
                await self.outbox.dm_linked(a.requested_by, dm_words(a))
            else:
                await self.outbox.reply(
                    a.requested_by, PHRASES[kind_of(a)], origin["channel_id"], origin["message_id"]
                )
            return True
        except Exception:  # boundary: the decision stands whatever happens here
            log.warning("Could not queue an approval outcome for Discord", exc_info=True)
            return False

    async def purge(self, now: datetime) -> int:
        return await self.origins.purge(now - KEEP)
