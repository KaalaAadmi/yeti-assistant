"""A new box has no bus or Luas timetable until Monday 04:00, so the worker fetches one itself."""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from procrastinate.testing import InMemoryConnector

from yeti import day, heartbeat, worker
from yeti.connectors import tfi
from yeti.connectors.registry import Mode
from yeti.jobs import make_jobs

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)


@pytest.fixture
def run(monkeypatch):
    """Run the catch-up, with the real loader, against a timetable loaded at `loaded_at`. `owners`
    is what each look for the owner gives, the last one from then on; `download` may be an error.
    Returns how many downloads were tried."""

    async def run(loaded_at, owners=("arnav",), download=None):
        tried, left = [], list(owners)

        async def when():
            return loaded_at

        async def fetch(url, path):
            tried.append(url)
            if download:
                raise download

        async def nothing(*args):
            return None

        async def owner(role):
            got = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(got, Exception):
                raise got
            return got

        async def registry():
            return SimpleNamespace(mode=lambda name: Mode.LIVE)

        async def routine(user, name):
            return {
                "config": {"commute": {"board": "a", "change": "b", "alight": "c", "buses": []}}
            }

        table = SimpleNamespace(loaded_at=when, replace=nothing)
        monkeypatch.setattr(day, "PgTimetable", lambda pool: table)
        monkeypatch.setattr(tfi, "fetch_zip", fetch)
        monkeypatch.setattr(tfi, "load_zip", lambda *args: SimpleNamespace(stops={}))
        st = SimpleNamespace(
            pool=None,
            clock=lambda: NOW,
            sources=SimpleNamespace(registry=registry),
            users=SimpleNamespace(by_role=owner),
            routines=SimpleNamespace(get=routine),
            settings=SimpleNamespace(tfi_static_url="https://x", tfi_stop_ids=[]),
        )
        await asyncio.wait_for(day.catch_up_timetable(st, pause=0), 5)
        return len(tried)

    return run


async def test_no_timetable_is_fetched_once(run):
    assert await run(None) == 1


@pytest.mark.parametrize("age", [timedelta(), timedelta(days=8)])
async def test_a_fresh_one_is_left_alone(run, age):
    assert await run(NOW - age) == 0


async def test_a_stale_one_is_fetched_again(run):
    assert await run(NOW - timedelta(days=8, seconds=1)) == 1


async def test_a_failed_download_is_logged_and_not_tried_again(run, caplog):
    assert await run(None, download=RuntimeError("no network")) == 1
    assert "Timetable load failed" in caplog.text


async def test_it_waits_for_an_owner_then_fetches_once(run):
    assert await run(None, owners=(None, None, "arnav")) == 1


async def test_an_error_before_any_download_is_looked_past(run, caplog):
    """Postgres restarting while a new box waits for its owner must not end the wait."""
    assert await run(None, owners=(None, OSError("connection lost"), "arnav")) == 1
    assert "Could not tell whether to load" in caplog.text


async def test_the_worker_does_not_wait_for_it(tmp_path, monkeypatch):
    monkeypatch.setattr(heartbeat, "PATH", tmp_path / "beat")
    jobs = make_jobs(SimpleNamespace(), InMemoryConnector())
    jobs.periodic_registry.periodic_tasks.clear()
    ran, started, cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()

    @jobs.task(name="quick")
    async def quick():
        ran.set()

    async def never_ends():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async with jobs.open_async():
        await quick.defer_async()
        running = asyncio.create_task(worker.run(jobs, never_ends()))
        try:
            await asyncio.wait_for(started.wait(), 5)
            await asyncio.wait_for(ran.wait(), 5)
        finally:
            running.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await running
    await asyncio.wait_for(cancelled.wait(), 1)


async def test_the_worker_starts_the_catch_up(monkeypatch):
    seen = []

    async def nothing():
        return None

    async def catch_up(st):
        seen.append("caught up")

    async def build_state(settings):
        st = SimpleNamespace(settings=settings, pool=SimpleNamespace(close=nothing))
        st.bus = st.timers = SimpleNamespace(close=nothing)
        return SimpleNamespace(state=st)

    async def run(jobs, at_start=None):
        await at_start

    monkeypatch.setattr(worker, "redact_logs", lambda: None)
    monkeypatch.setattr(worker, "load_settings", SimpleNamespace)
    monkeypatch.setattr(worker, "build_state", build_state)
    monkeypatch.setattr(worker, "connector_for", lambda settings: InMemoryConnector())
    monkeypatch.setattr(worker, "catch_up_timetable", catch_up)
    monkeypatch.setattr(worker, "run", run)
    await worker.main()
    assert seen == ["caught up"]
