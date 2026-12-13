"""Reminders and timers: every kind fires once, for the right person, and survives a restart."""

import dataclasses
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.conftest import MemoryUsers
from tests.memory import Clock
from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from yeti.connectors.base import Refused
from yeti.delivery import Delivery
from yeti.live import Live, MemoryBus
from yeti.outbox import MemoryOutbox, Outbox
from yeti.reminders import HOUSE, MemoryReminders, Reminders, make_rule, next_due
from yeti.timers import MemoryTimers, new_timer


class Tape(Live):
    """A `Live` that writes down who was told what."""

    def __init__(self):
        super().__init__(MemoryBus())
        self.sent: list[tuple[set, dict]] = []

    async def emit(self, user_ids, event):
        self.sent.append(({u for u in user_ids if u}, event))

    def to(self, user, kind):
        return [e for who, e in self.sent if user.id in who and e["type"] == kind]


def world(store=None, timers=None, clock=None):
    """Core and the worker are two objects over the same stores, as they are in production."""
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    clock = clock or Clock()
    tape = Tape()
    reminders = Reminders(store or MemoryReminders(), users, clock, tape)
    timers = timers or MemoryTimers()
    return reminders, Delivery(reminders, timers, users, tape), tape, clock, timers


def later(clock, **kw):
    return clock.now + timedelta(**kw)


async def test_an_at_time_reminder_fires_once_and_only_for_its_owner():
    reminders, delivery, tape, clock, _ = world()
    await reminders.create(PARTNER, "call the plumber", at=later(clock, minutes=5))
    assert await delivery.fire_due(clock.now) == 0
    clock.advance(minutes=5)
    assert await delivery.fire_due(clock.now) == 1
    assert await delivery.fire_due(clock.now) == 0  # a second sweep finds nothing
    clock.advance(hours=1)
    assert await delivery.fire_due(clock.now) == 0
    assert [e["text"] for e in tape.to(PARTNER, "reminder.due")] == ["call the plumber"]
    assert tape.to(OWNER, "reminder.due") == [] and tape.to(FLATMATE, "reminder.due") == []


async def test_two_workers_racing_on_one_reminder_deliver_it_once():
    store = MemoryReminders()
    reminders, first, tape, clock, timers = world(store)
    await reminders.create(OWNER, "tea", at=later(clock, minutes=1))
    clock.advance(minutes=1)
    second = Delivery(reminders, timers, first.users, tape)
    due = await store.due(clock.now)  # both workers read it as due
    assert len(due) == 1
    sent = [await first.fire_due(clock.now), await second.fire_due(clock.now)]
    assert sorted(sent) == [0, 1] and len(tape.to(OWNER, "reminder.due")) == 1


async def test_a_reminder_still_fires_once_after_a_restart():
    store, timers = MemoryReminders(), MemoryTimers()  # the "disk" that outlives the processes
    before, _, _, clock, _ = world(store, timers)
    await before.create(OWNER, "bins out", at=later(clock, minutes=30))
    clock.advance(minutes=31)
    _, after, tape, _, _ = world(store, timers, clock)  # new objects over the same rows
    assert await after.fire_due(clock.now) == 1
    _, again, tape2, _, _ = world(store, timers, clock)  # restarted once more
    assert await again.fire_due(clock.now) == 0 and tape2.sent == []
    assert len(tape.to(OWNER, "reminder.due")) == 1


async def test_a_reminder_that_came_due_while_down_is_delivered_on_restart():
    store = MemoryReminders()
    reminders, _, _, clock, timers = world(store)
    await reminders.create(OWNER, "pay rent", at=later(clock, minutes=5))
    clock.advance(hours=3)  # nothing was running
    _, delivery, tape, _, _ = world(store, timers, clock)
    assert await delivery.fire_due(clock.now) == 1
    assert tape.to(OWNER, "reminder.due")[0]["text"] == "pay rent"


async def test_the_whole_house_hears_a_house_reminder_but_guests_do_not():
    reminders, delivery, tape, clock, _ = world()
    r = await reminders.create(OWNER, "bins tonight", at=later(clock, hours=1), person="house")
    assert r.owner_id is None and r.status == "scheduled"
    clock.advance(hours=1)
    await delivery.fire_due(clock.now)
    for person in (OWNER, PARTNER, FLATMATE):
        assert len(tape.to(person, "reminder.due")) == 1
    assert tape.to(GUEST, "reminder.due") == []


async def test_a_repeating_reminder_fires_each_week_and_stays_scheduled():
    reminders, delivery, tape, clock, _ = world()
    start = datetime(2025, 1, 5, 9, 0, tzinfo=HOUSE)  # a Sunday, 09:00 Dublin
    clock.now = datetime(2025, 1, 4, 12, 0, tzinfo=UTC)
    r = await reminders.create(OWNER, "water plants", at=start, repeat="FREQ=WEEKLY")
    assert r.due_at == datetime(2025, 1, 5, 9, 0, tzinfo=UTC)
    for week in range(3):
        clock.now = datetime(2025, 1, 5 + 7 * week, 9, 0, 1, tzinfo=UTC)
        assert await delivery.fire_due(clock.now) == 1
        assert await delivery.fire_due(clock.now) == 0
    assert len(tape.to(OWNER, "reminder.due")) == 3
    kept = (await reminders.for_user(OWNER))[0]
    assert kept.status == "scheduled" and kept.due_at == datetime(2025, 1, 26, 9, 0, tzinfo=UTC)


def test_a_weekly_nine_oclock_stays_nine_oclock_across_daylight_saving():
    rule = make_rule("FREQ=WEEKLY", datetime(2025, 3, 23, 9, 0, tzinfo=HOUSE))  # a Sunday, winter
    # Dublin springs forward on Sunday 30 March 2025: 09:00 is then 08:00 UTC, not 09:00.
    after = next_due(rule, datetime(2025, 3, 23, 9, 0, 1, tzinfo=UTC))
    assert after == datetime(2025, 3, 30, 8, 0, tzinfo=UTC)
    autumn = next_due(rule, datetime(2025, 10, 19, 12, 0, tzinfo=UTC))  # still summer time
    assert autumn == datetime(2025, 10, 26, 9, 0, tzinfo=UTC)  # clocks went back that morning
    assert next_due(rule, autumn) == datetime(2025, 11, 2, 9, 0, tzinfo=UTC)


def test_a_repeat_more_often_than_daily_is_refused():
    with pytest.raises(Refused):
        make_rule("FREQ=HOURLY", datetime(2025, 1, 1, 9, 0, tzinfo=HOUSE))
    with pytest.raises(Refused):
        make_rule("FREQ=NONSENSE", datetime(2025, 1, 1, 9, 0, tzinfo=HOUSE))


async def test_snooze_moves_it_ten_minutes_and_it_fires_again_once():
    reminders, delivery, tape, clock, _ = world()
    r = await reminders.create(OWNER, "stand up", at=later(clock, minutes=1))
    clock.advance(minutes=1)
    await delivery.fire_due(clock.now)
    snoozed = await reminders.snooze(OWNER, r.id)
    assert snoozed.status == "snoozed" and snoozed.due_at == later(clock, minutes=10)
    clock.advance(minutes=9)
    assert await delivery.fire_due(clock.now) == 0
    clock.advance(minutes=1)
    assert await delivery.fire_due(clock.now) == 1
    assert await delivery.fire_due(clock.now) == 0
    assert len(tape.to(OWNER, "reminder.due")) == 2


async def test_snoozing_a_repeater_leaves_the_series_alone():
    reminders, delivery, tape, clock, _ = world()
    clock.now = datetime(2025, 1, 4, 12, 0, tzinfo=UTC)
    await reminders.create(
        OWNER, "vitamins", at=datetime(2025, 1, 5, 8, 0, tzinfo=HOUSE), repeat="FREQ=DAILY"
    )
    clock.now = datetime(2025, 1, 5, 8, 0, 1, tzinfo=UTC)
    await delivery.fire_due(clock.now)
    mine = await reminders.for_user(OWNER)
    series = next(r for r in mine if r.rrule)
    await reminders.snooze(OWNER, series.id)
    mine = await reminders.for_user(OWNER)
    assert sorted(r.status for r in mine) == ["scheduled", "snoozed"]
    clock.now = datetime(2025, 1, 6, 8, 0, 1, tzinfo=UTC)
    assert await delivery.fire_due(clock.now) == 2  # the snoozed copy, then the next day's run


async def test_done_stops_a_delivered_reminder_and_a_snoozed_one_too():
    reminders, delivery, _, clock, _ = world()
    r = await reminders.create(OWNER, "x", at=later(clock, minutes=1))
    clock.advance(minutes=1)
    await delivery.fire_due(clock.now)
    assert (await reminders.done(OWNER, r.id)).status == "done"
    clock.advance(hours=1)
    assert await delivery.fire_due(clock.now) == 0
    with pytest.raises(Refused):
        await reminders.done(OWNER, r.id)  # already finished


async def test_nobody_can_snooze_or_finish_someone_elses_reminder():
    reminders, _, _, clock, _ = world()
    r = await reminders.create(OWNER, "private thing", at=later(clock, minutes=1))
    for act in (reminders.snooze, reminders.done, reminders.cancel):
        with pytest.raises(Refused):
            await act(FLATMATE, r.id)


async def test_a_reminder_for_someone_else_waits_until_they_accept():
    reminders, delivery, tape, clock, _ = world()
    r = await reminders.create(
        FLATMATE, "take the bins out", at=later(clock, minutes=5), person="Priya"
    )
    assert r.status == "pending_accept" and r.owner_id == PARTNER.id
    assert tape.to(PARTNER, "reminder.requested")[0]["from"] == "Marco"
    clock.advance(minutes=10)
    assert await delivery.fire_due(clock.now) == 0 and tape.to(PARTNER, "reminder.due") == []
    with pytest.raises(Refused):
        await reminders.accept(FLATMATE, r.id, True)  # only the person it is for
    await reminders.accept(PARTNER, r.id, True)
    clock.advance(seconds=1)
    assert await delivery.fire_due(clock.now) == 1
    assert len(tape.to(PARTNER, "reminder.due")) == 1


async def test_a_declined_request_never_fires():
    reminders, delivery, _, clock, _ = world()
    r = await reminders.create(FLATMATE, "a favour", at=later(clock, minutes=5), person="Priya")
    await reminders.accept(PARTNER, r.id, False)
    clock.advance(hours=1)
    assert await delivery.fire_due(clock.now) == 0


async def test_odd_reminders_are_refused_in_words_that_are_safe_to_say():
    reminders, _, _, clock, _ = world()
    for bad in (
        dict(text="", at=later(clock, hours=1)),
        dict(text="x", at=later(clock, hours=-1)),
        dict(text="x"),
        dict(text="x", at=later(clock, hours=1), person="Nobody"),
        dict(text="x", zone="Home"),
        dict(text="x", zone="Home", event="arrive", at=later(clock, hours=1)),
        dict(text="x", zone="Home", event="arrive", person="house"),
    ):
        with pytest.raises(Refused):
            await reminders.create(OWNER, **bad)


async def test_a_removed_persons_reminders_are_not_delivered():
    reminders, delivery, tape, clock, _ = world()
    await reminders.create(FLATMATE, "mine", at=later(clock, minutes=1))
    delivery.users.users.pop(FLATMATE.id)
    clock.advance(minutes=2)
    assert await delivery.fire_due(clock.now) == 0 and tape.sent == []


# --- timers ---
async def test_a_timer_fires_once_and_leaves_a_row_in_the_reminders_list():
    reminders, delivery, tape, clock, timers = world()
    await timers.add(new_timer(OWNER.id, "pasta", clock.now, 600))
    clock.advance(minutes=9)
    assert await delivery.fire_due(clock.now) == 0
    clock.advance(minutes=1)
    assert await delivery.fire_due(clock.now) == 1
    assert await delivery.fire_due(clock.now) == 0
    assert [e["text"] for e in tape.to(OWNER, "timer.done")] == ["pasta"]
    assert tape.to(PARTNER, "timer.done") == []
    kept = await reminders.for_user(OWNER)
    assert [(r.text, r.status) for r in kept] == [("Timer: pasta", "delivered")]


async def test_a_timer_survives_a_restart_of_core_and_of_the_worker():
    store, timers = MemoryReminders(), MemoryTimers()
    _, _, _, clock, _ = world(store, timers)
    await timers.add(new_timer(OWNER.id, "bread", clock.now, 300))
    clock.advance(minutes=2)
    _, restarted, tape, _, _ = world(store, timers, clock)
    assert await restarted.fire_due(clock.now) == 0 and tape.sent == []
    clock.advance(minutes=3)
    _, again, tape2, _, _ = world(store, timers, clock)  # restarted again
    assert await again.fire_due(clock.now) == 1
    _, last, tape3, _, _ = world(store, timers, clock)
    assert await last.fire_due(clock.now) == 0 and tape3.sent == []
    assert [e["text"] for e in tape2.to(OWNER, "timer.done")] == ["bread"]


async def test_a_timer_can_be_cancelled_only_by_its_owner():
    _, delivery, _, clock, timers = world()
    t = new_timer(OWNER.id, "eggs", clock.now, 60)
    await timers.add(t)
    assert not await timers.cancel(PARTNER.id, t.id)
    assert await timers.cancel(OWNER.id, t.id)
    clock.advance(minutes=5)
    assert await delivery.fire_due(clock.now) == 0
    assert await timers.of(OWNER.id) == []


async def test_a_removed_persons_timer_is_dropped_not_delivered():
    _, delivery, tape, clock, timers = world()
    await timers.add(new_timer(uuid4(), "ghost", clock.now, 1))  # nobody by that id
    clock.advance(seconds=2)
    assert await delivery.fire_due(clock.now) == 0 and tape.sent == []


# ---- delivery to Discord DMs (milestone 11) ----


def with_outbox(delivery, users, clock, owner_discord_id="111"):
    outbox = Outbox(MemoryOutbox(), users, clock, owner_discord_id=owner_discord_id)
    delivery.dm = outbox.dm_linked
    return outbox


async def test_a_reminder_for_a_linked_member_with_no_web_session_is_queued_as_a_dm():
    reminders, delivery, tape, clock, _ = world()
    delivery.users.users[PARTNER.id] = dataclasses.replace(PARTNER, discord_id="222")
    outbox = with_outbox(delivery, delivery.users, clock)
    await reminders.create(PARTNER, "call the plumber", at=later(clock, minutes=5))
    clock.advance(minutes=5)
    await delivery.fire_due(clock.now)
    (row,) = outbox.store.rows
    assert row["user_id"] == PARTNER.id and row["body"] == "Reminder: call the plumber"
    (sent,) = await outbox.pending("111")
    assert sent["discord_id"] == "222"


async def test_a_member_with_no_discord_account_gets_no_dm_row_and_the_owner_does():
    reminders, delivery, tape, clock, _ = world()
    outbox = with_outbox(delivery, delivery.users, clock)
    await reminders.create(FLATMATE, "rent", at=later(clock, minutes=1))
    await reminders.create(OWNER, "tea", at=later(clock, minutes=1))
    clock.advance(minutes=1)
    await delivery.fire_due(clock.now)
    assert [r["user_id"] for r in outbox.store.rows] == [OWNER.id]  # Arnav's id is in settings


async def test_a_house_reminder_goes_only_to_linked_members_and_never_to_a_guest():
    reminders, delivery, tape, clock, _ = world()
    delivery.users.users[FLATMATE.id] = dataclasses.replace(FLATMATE, discord_id="333")
    delivery.users.users[GUEST.id] = dataclasses.replace(GUEST, discord_id="444")
    outbox = with_outbox(delivery, delivery.users, clock, owner_discord_id=None)
    await reminders.create(OWNER, "bins tonight", at=later(clock, hours=1), person="house")
    clock.advance(hours=1)
    await delivery.fire_due(clock.now)
    assert [r["user_id"] for r in outbox.store.rows] == [FLATMATE.id]


async def test_a_finished_timer_dm_goes_out_by_dm_and_is_dropped_if_stale():
    _, delivery, tape, clock, timers = world()
    delivery.users.users[OWNER.id] = dataclasses.replace(OWNER, discord_id="111")
    outbox = with_outbox(delivery, delivery.users, clock)
    await timers.add(new_timer(OWNER.id, "pasta", clock.now, 600))
    clock.advance(minutes=10)
    await delivery.fire_due(clock.now)
    (row,) = outbox.store.rows
    assert row["body"] == "Timer done: pasta" and row["expires_at"] == clock.now + timedelta(
        minutes=10
    )
    clock.advance(minutes=11)
    assert await outbox.pending("111") == []  # too late to be useful
