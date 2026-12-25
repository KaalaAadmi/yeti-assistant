"""Moving out. Removing a person only starts a clock, and the deleting happens seven days later.

At once: `users.removed_at` is set. Every user query hides a removed person, so they cannot sign in,
chat or be recalled, and the reminder sweep skips them. Nothing is deleted, so undo works.
After seven days `purge_due` deletes the memory bank, personal notes, reminders, personal lists,
location events, the Google sign-in (revoked at Google first) and shares, then devices and grants,
and last it anonymises the row, takes their name out of approvals, the command log and invites,
and sets `purged_at`. Every step can be repeated. If one fails,
`purged_at` stays empty and the next hourly run starts again. A Hindsight outage never leaves a
half-forgotten person marked as done.
"""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

log = logging.getLogger("yeti.removal")
WAIT = timedelta(days=7)
FORMER = "a former member"


def without_name(value, name: str):
    """`value` with the name, as a whole word and as written, replaced. In a tool's input only the
    values change, never a key."""
    if isinstance(value, str):
        return re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", FORMER, value)
    if isinstance(value, dict):
        return {k: without_name(v, name) for k, v in value.items()}
    if isinstance(value, list):
        return [without_name(v, name) for v in value]
    return value


def deletes_at(removed_at: datetime) -> datetime:
    return removed_at + WAIT


def export_link(web_url: str | None) -> str:
    """Where the person downloads their notes and memories before they go. It asks them to sign
    in, so the link alone gives nobody anything."""
    return f"{(web_url or '').rstrip('/')}/export"


class Removal:
    def __init__(
        self,
        access,
        memory,
        notes,
        reminders,
        lists,
        location,
        clock: Callable = None,
        google=None,
        routines=None,
    ):
        self.access, self.memory, self.notes = access, memory, notes
        self.reminders, self.lists, self.location = reminders, lists, location
        self.clock = clock or (lambda: datetime.now(UTC))
        self.google, self.routines = google, routines

    async def waiting(self) -> list[dict]:
        return [
            {**p, "deletes_at": deletes_at(p["removed_at"])}
            for p in await self.access.removed_people()
        ]

    async def purge_due(self) -> int:
        """Delete everyone whose seven days are over. Returns how many are now fully gone."""
        done = 0
        for person in await self.access.removed_people():
            if deletes_at(person["removed_at"]) > self.clock():
                continue
            try:
                await self._delete(person["id"])
            except (
                Exception
            ):  # boundary: one person failing must not stop the rest, or the next hour
                log.exception("Deleting a removed person failed; trying again next run")
                continue
            done += 1
        return done

    async def _delete(self, user_id: UUID) -> None:
        if self.memory:
            await self.memory.forget_person(user_id)
        await self.notes.store.delete_personal_of(user_id)
        await self.reminders.store.delete_of(user_id)
        await self.lists.store.delete_of(user_id)
        await self.location.store.delete_of(user_id)
        if self.routines:
            await self.routines.store.delete_of(user_id)
        if self.google:  # revoke at Google first: if it is down the whole step is tried again
            await self.google.disconnect(user_id)
        await self.access.purge_person(user_id)
