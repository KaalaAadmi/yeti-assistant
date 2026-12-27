"""The worker's jobs: what runs, when, and that a real run through the queue does the work."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from procrastinate.testing import InMemoryConnector

from tests.conftest import MemoryUsers
from tests.memory import Clock
from tests.test_chat import FLATMATE, OWNER, PARTNER
from tests.test_reminders import Tape
from yeti.delivery import Delivery
from yeti.jobs import SCHEDULE, make_jobs
from yeti.reminders import MemoryReminders, Reminders
from yeti.timers import MemoryTimers


def state(**over):
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE)}
    clock, tape = Clock(), Tape()
    reminders = Reminders(MemoryReminders(), users, clock, tape)
    delivery = Delivery(reminders, MemoryTimers(), users, tape)
    return SimpleNamespace(reminders=reminders, delivery=delivery, tape=tape, clock=clock, **over)


def test_the_worker_runs_these_jobs_on_these_schedules():
    app = make_jobs(state(), InMemoryConnector())
    got = {pt.task.name: pt.cron for pt in app.periodic_registry.periodic_tasks.values()}
    assert got == SCHEDULE
    assert set(SCHEDULE) == {
        "tick",
        "scan_vault",
        "close_conversations",
        "purge_location",
        "purge_removed",
        "sync_rooms",
        "check_media",
        "routine_tick",
        "leave_check",
        "timetable_tick",
        "purge_outbox",
        "send_pushes",
        "expire_approvals",
        "check_backup",
    }


async def test_the_tick_job_delivers_a_due_reminder_through_the_queue():
    st = state()
    # the fake clock is in the past, so the reminder is long due by the queue's real timestamp
    await st.reminders.create(OWNER, "pay rent", at=st.clock.now + timedelta(minutes=1))
    app = make_jobs(st, InMemoryConnector())
    async with app.open_async():
        worker = asyncio.create_task(
            app.run_worker_async(wait=True, install_signal_handlers=False, concurrency=4)
        )
        for _ in range(60):
            if st.tape.to(OWNER, "reminder.due"):
                break
            await asyncio.sleep(0.1)
        worker.cancel()
    assert [e["text"] for e in st.tape.to(OWNER, "reminder.due")] == ["pay rent"]


async def test_a_vault_that_cannot_be_read_does_not_stop_the_closer():
    closed = []

    class Vault:
        async def scan(self):
            raise OSError("disk gone")

    class Closer:
        async def run_once(self, now):
            closed.append(now)

    st = state(vault=Vault(), vault_memory=None, closer=Closer())
    app = make_jobs(st, InMemoryConnector())
    scan = app.tasks["scan_vault"]
    close = app.tasks["close_conversations"]
    now = int(datetime.now(UTC).timestamp())
    await scan.func(timestamp=now)  # logs, does not raise
    await close.func(timestamp=now)
    assert len(closed) == 1


async def test_the_rooms_job_adds_a_new_area_and_keeps_what_was_private(make_settings):
    from tests.conftest import MemoryCache
    from yeti.credentials import Credentials
    from yeti.home import MemoryRooms

    settings = make_settings()
    rooms = MemoryRooms()
    old = await rooms.upsert_room("Living Room", "Living Room")
    await rooms.set_privacy(old.id, OWNER.id)
    st = state(settings=settings, credentials=Credentials(settings, MemoryCache()), rooms=rooms)
    app = make_jobs(st, InMemoryConnector())
    await app.tasks["sync_rooms"].func(timestamp=0)
    names = {r.name: r for r in await rooms.list_rooms()}
    assert {"Kitchen", "Garage", "Hall"} <= set(names)  # new areas appear
    assert names["Living Room"].private_to == OWNER.id and names["Living Room"].id == old.id


async def test_a_rooms_sync_that_fails_is_logged_and_does_not_raise():
    app = make_jobs(state(), InMemoryConnector())  # no settings: the job fails inside
    await app.tasks["sync_rooms"].func(timestamp=0)


async def test_the_media_job_announces_a_finished_request_once(make_settings):
    from tests.conftest import MemoryCache
    from yeti.connectors.factory import FAKE_SHERPA_TOKEN
    from yeti.connectors.fake_sherpa import FakeSherpa
    from yeti.credentials import Credentials
    from yeti.media_ready import MemoryAnnounced

    settings = make_settings()
    fake = FakeSherpa(FAKE_SHERPA_TOKEN)
    st = state(
        settings=settings,
        credentials=Credentials(settings, MemoryCache()),
        announced=MemoryAnnounced(),
        fake_sherpa=fake,
        users=MemoryUsers(),
    )
    st.users.users = {PARTNER.id: PARTNER}
    st.live = st.tape
    from yeti.connectors import factory
    from yeti.connectors.registry import build_registry

    async def _up(url):
        return True

    registry = await build_registry(settings, st.credentials, _up)
    sherpa = factory.sherpa(registry, st.credentials, settings, fake)
    await sherpa.search(PARTNER, "movie", "matrix")
    row = await sherpa.request(PARTNER, "movie", "movie:603")
    fake.make_available(row["id"])
    app = make_jobs(st, InMemoryConnector())
    await app.tasks["check_media"].func(timestamp=0)
    await app.tasks["check_media"].func(timestamp=0)
    assert [e["title"] for e in st.tape.to(PARTNER, "media.available")] == ["The Matrix"]


async def test_the_routine_tick_job_runs_the_home_routines():
    ticked = []

    class Runner:
        async def tick(self, now):
            pass

    class Mornings:
        async def tick(self, user, now):
            pass

    class HomeRoutines:
        async def tick(self, now):
            ticked.append(now)

    st = state(
        runner=Runner(), mornings=Mornings(), home_routines=HomeRoutines(), users=MemoryUsers()
    )
    app = make_jobs(st, InMemoryConnector())
    await app.tasks["routine_tick"].func(timestamp=0)
    assert ticked == [datetime.fromtimestamp(0, UTC)]
