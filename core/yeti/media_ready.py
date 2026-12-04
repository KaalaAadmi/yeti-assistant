"""Telling a person their media is ready, once.

Every 15 minutes the worker asks Sherpa for each person's finished requests. A request is claimed
first (an insert that only one caller wins) and announced second, so it goes out at most once
however many workers run, and never again on a later run. Only requests made through YETI carry a
`yeti_user_id`, so the list Sherpa gives is already "this person's YETI requests". The notice is
the `media.available` event (a toast) and a `Notifier` log line with the kind and id, never the
title.
"""

import logging
from typing import Protocol
from uuid import UUID

from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.sherpa import Sherpa
from yeti.delivery import LogNotifier, Notifier
from yeti.live import Live

log = logging.getLogger("yeti.media_ready")


class AnnouncedStore(Protocol):
    async def claim(self, request_id: int, user_id: UUID) -> bool: ...


class MemoryAnnounced:
    def __init__(self):
        self.claimed: dict[int, UUID] = {}

    async def claim(self, request_id, user_id):
        if request_id in self.claimed:
            return False
        self.claimed[request_id] = user_id
        return True


class PgAnnounced:
    def __init__(self, pool):
        self._pool = pool

    async def claim(self, request_id, user_id):
        row = await self._pool.fetchrow(
            "INSERT INTO media_announced (request_id, user_id) VALUES ($1, $2)"
            " ON CONFLICT (request_id) DO NOTHING RETURNING request_id",
            request_id,
            user_id,
        )
        return row is not None


async def announce_ready(
    sherpa: Sherpa,
    users,
    store: AnnouncedStore,
    live: Live,
    notifier: Notifier | None = None,
) -> int:
    """Returns how many notices went out."""
    notifier = notifier or LogNotifier()
    sent = 0
    for person in await users.all():
        if person.role == "guest" or person.id is None:
            continue
        try:
            ready = await sherpa.available_for(person)
        except (ConnectorError, Refused):
            continue  # Sherpa being down for one person is not a reason to skip the rest
        for row in ready:
            request_id = row.get("id")
            if not isinstance(request_id, int) or not await store.claim(request_id, person.id):
                continue
            title = str(row.get("title") or "Your request")[:200]
            await live.emit(
                [person.id],
                {
                    "type": "media.available",
                    "request_id": request_id,
                    "kind": row.get("kind"),
                    "title": title,
                },
            )
            await notifier.push(person.id, "media.available", request_id)
            sent += 1
    return sent
