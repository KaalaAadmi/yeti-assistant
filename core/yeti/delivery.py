"""Getting a due reminder or a finished timer to a person.

`fire_due` is what the worker runs every second. A reminder is claimed first (`ReminderStore.claim`)
and delivered second, so it goes out at most once however many workers run. The event goes only to
the person's own channel `events:<user_id>`, never a shared one, and a toast in the web app is the
delivery. Push is `Notifier`: a log line until the phone app exists (milestone 12). The log line
carries the kind and the id, never the words of a reminder.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from yeti.live import Live
from yeti.reminders import Reminder, Reminders, next_due
from yeti.timers import TimerStore

log = logging.getLogger("yeti.delivery")
PLACE_ONCE = timedelta(minutes=1)  # a place reminder doesn't fire twice for one visit


class Notifier(Protocol):
    async def push(self, user_id: UUID, kind: str, ref: UUID | int) -> None: ...


class LogNotifier:
    async def push(self, user_id, kind, ref):
        log.info("push %s %s for %s", kind, ref, user_id)  # no text, ever


TIMER_DM_TTL = timedelta(minutes=10)  # a finished timer is worthless to read an hour later


class Delivery:
    def __init__(
        self,
        reminders: Reminders,
        timers: TimerStore,
        users,
        live: Live,
        notifier: Notifier | None = None,
        open_items: Callable[[UUID], Awaitable[list[str]]] | None = None,
        dm: Callable[[UUID, str, timedelta | None], Awaitable] | None = None,
        outbox=None,
    ):
        self.reminders, self.timers, self.users, self.live = reminders, timers, users, live
        self.notifier = notifier or LogNotifier()
        self.open_items = open_items
        self.dm = dm  # `Outbox.dm_linked`: a Discord DM for a linked person, nothing for others
        self.outbox = outbox

    async def _people(self, owner_id: UUID | None) -> list[UUID]:
        """Who is told: the owner, or for a whole-house reminder every member but guests."""
        if owner_id is not None:
            return [owner_id] if await self.users.by_id(owner_id) else []  # removed: nobody
        return [u.id for u in await self.users.all() if u.id and u.role != "guest"]

    async def _tell(self, kind: str, r: Reminder, text: str) -> None:
        people = await self._people(r.owner_id)
        event = {"type": kind, "reminder_id": str(r.id), "text": text, "status": r.status}
        await self.live.emit(people, event)
        for person in people:
            await self.notifier.push(person, kind, r.id)
            if self.outbox and kind == "reminder.due":
                await self.outbox.notify(
                    person,
                    "reminder",
                    r.id,
                    f"Reminder: {text}",
                    action_data={"reminder_id": str(r.id)},
                )
            elif self.dm:  # their own words, to their own DMs, never to a channel
                words = f"Timer done: {text}" if kind == "timer.done" else f"Reminder: {text}"
                await self.dm(person, words, TIMER_DM_TTL if kind == "timer.done" else None)

    async def fire_due(self, now: datetime) -> int:
        """Timers, then reminders. Returns how many went out."""
        sent = 0
        for timer in await self.timers.claim_due(now):
            if await self.users.by_id(timer.owner_id) is None:
                continue  # a removed person's timer is dropped
            row = await self.reminders.timer_finished(timer)
            await self._tell("timer.done", row, timer.label)
            sent += 1
        for r in await self.reminders.store.due(now):
            if r.owner_id and await self.users.by_id(r.owner_id) is None:
                continue  # a removed person's reminders wait, and are deleted with them
            again = next_due(r.rrule, now) if r.rrule else None
            claimed = await self.reminders.store.claim(
                r.id,
                status=r.status,
                due_at=r.due_at,
                to_status="scheduled" if again else "delivered",
                to_due_at=again or r.due_at,
                now=now,
                via="app",
            )
            if claimed is None:
                continue  # another worker has it
            await self._tell("reminder.due", claimed, claimed.text)
            sent += 1
        return sent

    async def place(self, user_id: UUID, zone: str, event: str, now: datetime) -> int:
        """A zone event happened for this person. Run only when the event row was new."""
        sent = 0
        for r in await self.reminders.store.at_place(user_id, zone, event):
            text = r.text
            if r.list_id:  # the shop reminder: only with something to buy
                items = await self.open_items(r.list_id) if self.open_items else []
                if not items:
                    continue
                text = f"{r.text}: {', '.join(items)}"
            claimed = await self.reminders.store.claim(
                r.id,
                status="scheduled",
                due_at=None,
                to_status="scheduled" if r.list_id else "delivered",
                to_due_at=None,
                now=now,
                via="app",
                not_since=now - PLACE_ONCE,
            )
            if claimed is None:
                continue
            await self._tell("reminder.due", claimed, text)
            sent += 1
        return sent
