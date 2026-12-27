"""The background worker: `uv run python -m yeti.worker`. Core serves requests, this runs the clock.

It builds the same stores as core over the same Postgres and Valkey, then runs the Procrastinate
jobs in `yeti.jobs`. Run one, or two for a test: they never send a reminder twice.
"""

import asyncio
import logging
from types import SimpleNamespace

from yeti import heartbeat
from yeti.access import PgAccess
from yeti.approvals import ApprovalService
from yeti.connectors.fake_home import make_fake_house
from yeti.credentials import REFRESH_SECONDS, Credentials
from yeti.day import catch_up_timetable
from yeti.db import PgCacheStore, PgChatStore, PgUserStore, connect, run_migrations
from yeti.home import PgRooms
from yeti.jobs import connector_for, make_jobs
from yeti.live import Live, ValkeyBus
from yeti.location import Location, PgLocation
from yeti.logs import redact_logs
from yeti.main import build_brain, build_daily, refresh_models
from yeti.prompts import default_prompts
from yeti.push import make_sender
from yeti.removal import Removal
from yeti.settings import load_settings

log = logging.getLogger("yeti.worker")


async def build_state(settings) -> SimpleNamespace:
    st = SimpleNamespace(settings=settings)
    app = SimpleNamespace(state=st)
    default_prompts()
    await run_migrations(settings)
    st.pool = pool = await connect(settings)
    st.users = PgUserStore(pool)
    st.access = PgAccess(pool)
    st.location = Location(PgLocation(pool), st.users)
    st.rooms = PgRooms(pool)
    st.fake_house = make_fake_house()  # so a fade on the fake house sees its own last step
    st.bus = ValkeyBus(settings.valkey_url)
    st.live = live = Live(st.bus)
    st.chat = SimpleNamespace(models=None)  # the closer reads the gateway from here
    st.chat_store = PgChatStore(pool)  # the brief is stored as a turn
    await build_brain(app, pool, live)
    # ponytail: the worker only expires approvals. It never decides one, so it has no executor and
    # no verifiers.
    st.approvals = ApprovalService(st.access, st.users, None, {}, live=live)
    st.push_sender = make_sender(settings)
    await build_daily(app, pool, live)
    st.removal = Removal(
        st.access,
        st.memory,
        st.notes,
        st.reminders,
        st.lists,
        st.location,
        google=st.google,
        routines=st.home_routines,
    )
    st.credentials = Credentials(settings, PgCacheStore(pool))
    await st.credentials.load()
    refresh_models(app)
    return app


async def keep_fresh(app) -> None:
    while True:
        await asyncio.sleep(REFRESH_SECONDS)
        try:
            await app.state.credentials.load()
            refresh_models(app)
        except Exception:  # keep the loop alive: the next round tries again
            log.exception("Credential refresh failed")


async def keep_beating(pause: float) -> None:
    """For the container's healthcheck. Its own task, not a job: four slow jobs must not look
    dead, or a homelab that restarts unhealthy containers would kill them. A task and not a
    thread, so a loop that is stuck does go quiet."""
    while True:
        heartbeat.beat()
        await asyncio.sleep(pause)


async def run(jobs, at_start=None, pause: float = 15) -> None:
    """`at_start` is a coroutine to run beside the jobs: they don't wait for it."""
    beating = asyncio.create_task(keep_beating(pause))
    beside = asyncio.create_task(at_start) if at_start else None
    try:
        await jobs.run_worker_async(concurrency=4, delete_jobs="always", wait=True)
    finally:
        beating.cancel()
        if beside:
            beside.cancel()


async def main() -> None:
    redact_logs()
    app = await build_state(load_settings())
    st = app.state
    jobs = make_jobs(st, connector_for(st.settings))
    refresher = asyncio.create_task(keep_fresh(app))
    try:
        async with jobs.open_async():
            log.info("Worker running")
            await run(jobs, catch_up_timetable(st))
    finally:
        refresher.cancel()
        await st.bus.close()
        await st.timers.close()
        await st.pool.close()


if __name__ == "__main__":
    asyncio.run(main())
