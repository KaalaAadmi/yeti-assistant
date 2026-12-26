"""The periodic jobs, on Procrastinate (Postgres queue and scheduler).

ponytail: one sweep, not one job per reminder. `tick` runs every second and fires whatever is due,
so a restart loses nothing: the reminder is a row, and the next sweep finds it. `queueing_lock`
keeps a slow run from piling up behind itself, and two workers can't both send a reminder because
`ReminderStore.claim` is compare-and-set. Each job logs a failure and runs again next time.
"""

import logging
from datetime import UTC, datetime
from functools import partial

from procrastinate import App, PsycopgConnector

from yeti.backup import watch as watch_backup
from yeti.connectors import factory
from yeti.connectors.registry import build_registry
from yeti.day import load_timetable
from yeti.home import HomeService
from yeti.leave import leave_tick
from yeti.media_ready import announce_ready

log = logging.getLogger("yeti.jobs")

# name -> cron. Six fields: minute hour day month weekday second (seconds are last)
SCHEDULE = {
    "tick": "* * * * * *",  # every second
    "scan_vault": "* * * * * */30",
    "close_conversations": "* * * * * 0",  # every minute, at second 0
    "purge_location": "30 3 * * * 0",  # 03:30 daily
    "purge_removed": "0 * * * * 0",  # hourly
    "expire_approvals": "* * * * * 0",  # every minute: an undecided approval ends, Discord is told
    "purge_outbox": "45 3 * * * 0",  # 03:45 daily: sent, failed and expired messages after 7 days
    "send_pushes": "* * * * * */15",  # every 15 seconds: a push Apple refused is tried again
    "check_media": "*/15 * * * * 0",  # "it's ready": a finished media request, said once
    "sync_rooms": "*/5 * * * * 0",  # every 5 minutes: `rooms` follows Home Assistant's areas
    "routine_tick": "* * * * * 0",  # every minute: the night and evening routines, and waking up
    "leave_check": "*/2 * * * * 0",  # every 2 minutes: leave-by, its reminders and running late
    "check_backup": "*/10 * * * * 0",  # a failed or missing nightly backup: one notice to Arnav
    "load_timetable": "0 4 * * 1 0",  # Monday 04:00: the bus and Luas timetable
}


def connector_for(settings) -> PsycopgConnector:
    return PsycopgConnector(conninfo=settings.asyncpg_dsn)


def make_jobs(st, connector) -> App:
    """`st` holds the stores: what `main.build_brain` and `build_daily` make, plus `location` and
    `removal`. The worker and the tests build the same thing."""
    app = App(connector=connector)

    def job(name: str):
        def wrap(fn):
            task = app.task(name=name, queueing_lock=name)(fn)
            return app.periodic(cron=SCHEDULE[name])(task)

        return wrap

    @job("tick")
    async def tick(timestamp: int):
        await st.delivery.fire_due(datetime.fromtimestamp(timestamp, UTC))

    @job("scan_vault")
    async def scan_vault(timestamp: int):
        try:
            result = await st.vault.scan()
            if link_owner := getattr(st, "link_owner", None):
                await link_owner()  # the first owner may have signed in since this started
            if st.vault_memory:
                await st.vault_memory.sync(result)
        except Exception:  # boundary: an unreadable vault never stops the worker
            log.exception("Vault scan failed")

    @job("close_conversations")
    async def close_conversations(timestamp: int):
        try:
            await st.closer.run_once(datetime.fromtimestamp(timestamp, UTC))
        except Exception:
            log.exception("Closing conversations failed")

    @job("purge_location")
    async def purge_location(timestamp: int):
        gone = await st.location.purge(datetime.fromtimestamp(timestamp, UTC))
        log.info("Location events past 90 days deleted: %s", gone)

    @job("purge_removed")
    async def purge_removed(timestamp: int):
        await st.removal.purge_due()

    @job("purge_outbox")
    async def purge_outbox(timestamp: int):
        gone = await st.outbox.purge(datetime.fromtimestamp(timestamp, UTC))
        log.info("Outbox messages past 7 days deleted: %s", gone)

    @job("send_pushes")
    async def send_pushes(timestamp: int):
        try:
            await st.outbox.send_pushes()
        except Exception:  # boundary: one bad round never stops the worker
            log.exception("Sending pushes failed")

    @job("expire_approvals")
    async def expire_approvals(timestamp: int):
        try:
            await st.approvals.expire_lapsed()
            await st.links.expire()
            await st.outcomes.purge(datetime.fromtimestamp(timestamp, UTC))
        except Exception:  # boundary: one bad round never stops the worker
            log.exception("Expiring approvals failed")

    @job("sync_rooms")
    async def sync_rooms(timestamp: int):
        """Add the areas Home Assistant has gained. A room it lost stays, with its privacy. The
        registry is rebuilt each time so a changed connector mode applies without a restart."""
        try:
            registry = await build_registry(st.settings, st.credentials)
            home = factory.home_assistant(registry, st.credentials, room_store=st.rooms)
            await HomeService(home, st.rooms).sync_rooms()
        except Exception:  # boundary: Home Assistant being down never stops the worker
            log.exception("Rooms sync failed")

    @job("check_media")
    async def check_media(timestamp: int):
        """Tell people their finished requests are ready. The registry is rebuilt each time."""
        try:
            registry = await build_registry(st.settings, st.credentials)
            sherpa = factory.sherpa(
                registry, st.credentials, st.settings, getattr(st, "fake_sherpa", None)
            )
            if sherpa:
                await announce_ready(sherpa, st.users, st.announced, st.live)
        except Exception:  # boundary: Sherpa being down never stops the worker
            log.exception("Media check failed")

    async def each_person(name: str, now: datetime, fn) -> None:
        for user, _ in await st.routines.enabled_for(name, st.users):
            try:
                await fn(user, now)
            except Exception:  # boundary: one person's failure never stops the others
                log.exception("%s failed for %s", name, user.display_name)

    @job("check_backup")
    async def check_backup(timestamp: int):
        try:
            await watch_backup(st, datetime.fromtimestamp(timestamp, UTC))
        except Exception:  # boundary: Valkey down, or nobody to tell yet
            log.exception("Checking the backup failed")

    @job("routine_tick")
    async def routine_tick(timestamp: int):
        now = datetime.fromtimestamp(timestamp, UTC)
        try:
            await st.runner.tick(now)
            if getattr(st, "home_routines", None):
                await st.home_routines.tick(now)
            await each_person("morning", now, st.mornings.tick)
        except Exception:
            log.exception("Routine tick failed")

    @job("leave_check")
    async def leave_check(timestamp: int):
        await each_person(
            "morning", datetime.fromtimestamp(timestamp, UTC), partial(leave_tick, st)
        )

    @job("load_timetable")
    async def load_the_timetable(timestamp: int):
        try:
            kept = await load_timetable(st, datetime.fromtimestamp(timestamp, UTC))
            log.info("Timetable loaded: %s stops kept", kept)
        except Exception:  # boundary: a failed download leaves last week's timetable in place
            log.exception("Timetable load failed")

    return app
