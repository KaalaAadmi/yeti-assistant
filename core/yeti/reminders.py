"""Reminders: at a time, repeating, or by place. Nothing here talks to a phone or a socket.

One table, three shapes (docs/13-m6-plan.md):
- at a time: `due_at`;
- repeating: `due_at` is the next run and `rrule` holds the rule, anchored in Dublin wall time
  so "every Sunday at 09:00" stays 09:00 across daylight saving;
- by place: `zone` and `zone_event`, no `due_at`; it fires from a zone event, never from the clock.

Delivery is at most once. `ReminderStore.claim` is one atomic "still in the state I read" step, the
way `ApprovalStore.claim` is for approvals. Only the caller that wins it delivers.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from dateutil import rrule as rr

from yeti.auth import User
from yeti.connectors.base import Refused
from yeti.live import Live
from yeti.reach import reaches_others

HOUSE = ZoneInfo("Europe/Dublin")
SNOOZE = timedelta(minutes=10)
MAX_TEXT = 500
EVENTS = ("arrive", "leave")
WAITING = ("delivered", "snoozed")  # what Snooze and Done act on
OPEN = ("pending_accept", "scheduled", "delivered", "snoozed")

NO_NAME = "I don't know who that is."
NOT_YOURS = "That isn't one of your reminders."
NO_MATCH = "I can't find a reminder like that."
PAST = "That time has already passed."


@dataclass(frozen=True)
class Reminder:
    id: UUID
    owner_id: UUID | None  # None: the whole house
    created_by: UUID
    text: str
    due_at: datetime | None
    rrule: str | None
    zone: str | None
    zone_event: str | None
    list_id: UUID | None
    status: str
    delivered_via: str | None
    delivered_at: datetime | None
    created_at: datetime


class ReminderStore(Protocol):
    async def insert(self, r: Reminder, *, if_new: bool = False) -> None: ...
    async def get(self, reminder_id: UUID) -> Reminder | None: ...
    async def visible_to(self, user_id: UUID) -> list[Reminder]: ...  # own and house, not cancelled
    async def due(self, now: datetime) -> list[Reminder]: ...  # scheduled or snoozed, due_at <= now
    async def at_place(self, user_id: UUID, zone: str, event: str) -> list[Reminder]: ...
    async def claim(
        self,
        reminder_id: UUID,
        *,
        status: str,
        due_at: datetime | None,
        to_status: str,
        to_due_at: datetime | None,
        now: datetime,
        via: str,
        not_since: datetime | None = None,
    ) -> Reminder | None:
        """One atomic step: only if the reminder is still in `status` with `due_at` (and, when
        `not_since` is given, was not delivered since then). None means someone else got it."""
        ...

    async def move(
        self, reminder_id: UUID, from_statuses: tuple[str, ...], to_status: str, due_at=None
    ) -> Reminder | None: ...
    async def delete_of(self, user_id: UUID) -> None: ...


# --- repeat rules -------------------------------------------------------------------------------
def local(moment: datetime) -> datetime:
    return moment.astimezone(HOUSE).replace(tzinfo=None)


def utc(wall: datetime) -> datetime:
    """A Dublin wall time as a moment. An ambiguous autumn hour is the first one; a time the spring
    clock skips lands an hour later."""
    return wall.replace(tzinfo=HOUSE).astimezone(UTC)


def make_rule(repeat: str, start: datetime) -> str:
    body = repeat.strip().removeprefix("RRULE:")
    text = f"DTSTART:{local(start):%Y%m%dT%H%M%S}\nRRULE:{body}"
    try:
        rule = rr.rrulestr(text)
    except (ValueError, TypeError, KeyError):
        raise Refused("I couldn't read that repeat rule.") from None
    if not isinstance(rule, rr.rrule) or rule._freq > rr.DAILY:  # noqa: SLF001
        raise Refused("A reminder can repeat daily, weekly, monthly or yearly, not more often.")
    return text


def next_due(rule: str, after: datetime) -> datetime | None:
    """The first run strictly after `after`, or None when the rule has run out."""
    found = rr.rrulestr(rule).after(local(after))
    return utc(found) if found else None


# --- the stores ---------------------------------------------------------------------------------
class MemoryReminders:
    """`PgReminders` in memory. Every method that decides has no `await` inside, so it is atomic on
    the event loop, as the SQL UPDATE is in Postgres."""

    def __init__(self):
        self.rows: dict[UUID, Reminder] = {}

    async def insert(self, r, *, if_new=False):
        if not (if_new and r.id in self.rows):
            self.rows[r.id] = r

    async def get(self, reminder_id):
        return self.rows.get(reminder_id)

    async def visible_to(self, user_id):
        return [
            r
            for r in self.rows.values()
            if r.status != "cancelled" and r.owner_id in (user_id, None)
        ]

    async def due(self, now):
        return [
            r
            for r in self.rows.values()
            if r.status in ("scheduled", "snoozed") and r.due_at and r.due_at <= now
        ]

    async def at_place(self, user_id, zone, event):
        return [
            r
            for r in self.rows.values()
            if r.status == "scheduled"
            and r.owner_id == user_id
            and r.zone
            and r.zone.lower() == zone.lower()
            and r.zone_event == event
        ]

    async def claim(
        self, reminder_id, *, status, due_at, to_status, to_due_at, now, via, not_since=None
    ):
        r = self.rows.get(reminder_id)
        if r is None or r.status != status or r.due_at != due_at:
            return None
        if not_since and r.delivered_at and r.delivered_at >= not_since:
            return None
        self.rows[reminder_id] = won = replace(
            r, status=to_status, due_at=to_due_at, delivered_via=via, delivered_at=now
        )
        return won

    async def move(self, reminder_id, from_statuses, to_status, due_at=None):
        r = self.rows.get(reminder_id)
        if r is None or r.status not in from_statuses:
            return None
        self.rows[reminder_id] = moved = replace(r, status=to_status, due_at=due_at or r.due_at)
        return moved

    async def delete_of(self, user_id):
        self.rows = {
            k: r for k, r in self.rows.items() if user_id not in (r.owner_id, r.created_by)
        }


COLUMNS = (
    "id, owner_id, created_by, text, due_at, rrule, zone, zone_event, list_id, status,"
    " delivered_via, delivered_at, created_at"
)


class PgReminders:
    def __init__(self, pool):
        self._pool = pool

    @staticmethod
    def _one(row) -> Reminder | None:
        return Reminder(**dict(row)) if row else None

    async def insert(self, r, *, if_new=False):
        await self._pool.execute(
            f"INSERT INTO reminders ({COLUMNS}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)"
            + (" ON CONFLICT (id) DO NOTHING" if if_new else ""),
            r.id, r.owner_id, r.created_by, r.text, r.due_at, r.rrule, r.zone, r.zone_event,
            r.list_id, r.status, r.delivered_via, r.delivered_at, r.created_at,
        )  # fmt: skip

    async def get(self, reminder_id):
        row = await self._pool.fetchrow(
            f"SELECT {COLUMNS} FROM reminders WHERE id = $1", reminder_id
        )
        return self._one(row)

    async def visible_to(self, user_id):
        rows = await self._pool.fetch(
            f"SELECT {COLUMNS} FROM reminders WHERE status <> 'cancelled'"
            " AND (owner_id = $1 OR owner_id IS NULL) ORDER BY due_at NULLS LAST, created_at",
            user_id,
        )
        return [Reminder(**dict(r)) for r in rows]

    async def due(self, now):
        rows = await self._pool.fetch(
            f"SELECT {COLUMNS} FROM reminders WHERE status IN ('scheduled','snoozed')"
            " AND due_at <= $1 ORDER BY due_at",
            now,
        )
        return [Reminder(**dict(r)) for r in rows]

    async def at_place(self, user_id, zone, event):
        rows = await self._pool.fetch(
            f"SELECT {COLUMNS} FROM reminders WHERE status = 'scheduled' AND owner_id = $1"
            " AND lower(zone) = lower($2) AND zone_event = $3",
            user_id, zone, event,
        )  # fmt: skip
        return [Reminder(**dict(r)) for r in rows]

    async def claim(
        self, reminder_id, *, status, due_at, to_status, to_due_at, now, via, not_since=None
    ):
        row = await self._pool.fetchrow(
            f"UPDATE reminders SET status = $4, due_at = $5, delivered_via = $6, delivered_at = $7"
            f" WHERE id = $1 AND status = $2 AND due_at IS NOT DISTINCT FROM $3"
            f" AND ($8::timestamptz IS NULL OR delivered_at IS NULL OR delivered_at < $8)"
            f" RETURNING {COLUMNS}",
            reminder_id, status, due_at, to_status, to_due_at, via, now, not_since,
        )  # fmt: skip
        return self._one(row)

    async def move(self, reminder_id, from_statuses, to_status, due_at=None):
        row = await self._pool.fetchrow(
            f"UPDATE reminders SET status = $3, due_at = COALESCE($4, due_at)"
            f" WHERE id = $1 AND status = ANY($2::text[]) RETURNING {COLUMNS}",
            reminder_id, list(from_statuses), to_status, due_at,
        )  # fmt: skip
        return self._one(row)

    async def delete_of(self, user_id):
        await self._pool.execute(
            "DELETE FROM reminders WHERE owner_id = $1 OR created_by = $1", user_id
        )


# --- the service --------------------------------------------------------------------------------
class Reminders:
    def __init__(
        self,
        store: ReminderStore,
        users,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        live: Live | None = None,
    ):
        self.store, self.users, self.clock, self.live = store, users, clock, live

    async def _owner(self, creator: User, person: str | None) -> tuple[UUID | None, User | None]:
        """Who the reminder is for: (owner id, that person). `(None, None)` is the whole house."""
        wanted = (person or "me").strip().lower()
        if wanted in ("me", "myself", "", creator.display_name.lower(), creator.called.lower()):
            return creator.id, creator
        if wanted in ("house", "everyone", "everybody", "all", "the house"):
            return None, None
        for u in await self.users.all():
            if u.id and u.role != "guest" and wanted in (u.display_name.lower(), u.called.lower()):
                return u.id, u
        raise Refused(NO_NAME)

    async def create(
        self,
        creator: User,
        text: str,
        *,
        at: datetime | None = None,
        repeat: str | None = None,
        zone: str | None = None,
        event: str | None = None,
        person: str | None = None,
        list_id: UUID | None = None,
    ) -> Reminder:
        """Raises `Refused` with a message that is safe to say. A reminder for another person waits
        as `pending_accept`; nothing reaches them until they accept it in their app."""
        text = " ".join(text.split())
        if not text or len(text) > MAX_TEXT or creator.id is None:
            raise Refused("I need the words of the reminder, in under 500 characters.")
        owner_id, owner = await self._owner(creator, person)
        now = self.clock()
        rule = None
        if zone:
            if at or repeat:
                raise Refused("A reminder is either at a time or at a place, not both.")
            if event not in EVENTS:
                raise Refused("Say whether it is for arriving or for leaving.")
            if owner_id is None:
                raise Refused("A place reminder is for one person, not the whole house.")
            due = None
        else:
            if at is None:
                raise Refused("I need a time, or a place, for a reminder.")
            if at.tzinfo is None:
                at = at.replace(tzinfo=HOUSE)
            if repeat:
                rule = make_rule(repeat, at)
                due = next_due(rule, now)
                if due is None:
                    raise Refused("That repeat rule never happens again.")
            elif at <= now:
                raise Refused(PAST)
            else:
                due = at.astimezone(UTC)
        other = owner_id is not None and owner_id != creator.id
        row = Reminder(
            id=uuid4(), owner_id=owner_id, created_by=creator.id, text=text, due_at=due, rrule=rule,
            zone=zone.strip() if zone else None, zone_event=event if zone else None,
            list_id=list_id, status="pending_accept" if other else "scheduled",
            delivered_via=None, delivered_at=None, created_at=now,
        )  # fmt: skip
        await self.store.insert(row)
        if other and self.live:
            await self.live.emit(
                [owner_id],
                {"type": "reminder.requested", "reminder_id": str(row.id), "from": creator.called},
            )
        return row

    async def for_user(self, user: User) -> list[Reminder]:
        return await self.store.visible_to(user.id) if user.id else []

    async def _mine(self, user: User, reminder_id: UUID) -> Reminder:
        r = await self.store.get(reminder_id)
        if r is None or user.id is None or r.owner_id not in (user.id, None):
            raise Refused(NOT_YOURS)
        return r

    async def find(self, user: User, words: str) -> Reminder:
        """The one open reminder of this person's whose text contains `words`."""
        wanted = " ".join(words.lower().split())
        hits = [
            r for r in await self.for_user(user) if r.status in OPEN and wanted in r.text.lower()
        ]
        if len(hits) != 1:
            raise Refused(NO_MATCH if not hits else "More than one reminder matches. Say more.")
        return hits[0]

    async def snooze(self, user: User, reminder_id: UUID, minutes: int | None = None) -> Reminder:
        r = await self._mine(user, reminder_id)
        wait = timedelta(minutes=minutes) if minutes else SNOOZE
        if r.rrule:  # ponytail: the series carries on; a snooze is a one-off copy of this run
            once = replace(
                r, id=uuid4(), rrule=None, due_at=self.clock() + wait, status="snoozed",
                delivered_at=None, delivered_via=None,
            )  # fmt: skip
            await self.store.insert(once)
            return once
        moved = await self.store.move(r.id, WAITING, "snoozed", self.clock() + wait)
        if moved is None:
            raise Refused("That reminder isn't waiting for you.")
        return moved

    async def done(self, user: User, reminder_id: UUID) -> Reminder:
        r = await self._mine(user, reminder_id)
        if r.rrule:  # this run is dealt with; the series carries on until it is cancelled
            return r
        done = await self.store.move(r.id, OPEN, "done")
        if done is None:
            raise Refused("That reminder is already finished.")
        return done

    async def cancel(self, user: User, reminder_id: UUID) -> Reminder:
        r = await self._mine(user, reminder_id)
        if not reaches_others(user) and user.id not in (r.owner_id, r.created_by):
            raise Refused(NOT_YOURS)
        gone = await self.store.move(r.id, OPEN, "cancelled")
        if gone is None:
            raise Refused("That reminder is already finished.")
        return gone

    async def timer_finished(self, timer) -> Reminder:
        """A timer that rang leaves a delivered row, so a missed one stays in the app's list."""
        now = self.clock()
        row = Reminder(
            id=timer.id, owner_id=timer.owner_id, created_by=timer.owner_id,
            text=f"Timer: {timer.label}",
            due_at=timer.due_at, rrule=None, zone=None, zone_event=None, list_id=None,
            status="delivered", delivered_via="app", delivered_at=now, created_at=now,
        )  # fmt: skip
        await self.store.insert(row, if_new=True)
        return row

    async def accept(self, user: User, reminder_id: UUID, accept: bool) -> Reminder:
        """Only the person it is for, and only while it waits."""
        r = await self.store.get(reminder_id)
        if r is None or r.owner_id != user.id:
            raise Refused(NOT_YOURS)
        moved = await self.store.move(
            r.id, ("pending_accept",), "scheduled" if accept else "cancelled"
        )
        if moved is None:
            raise Refused("That request is not waiting for you.")
        return moved
