"""A new box has no bus or Luas timetable until Monday 04:00, so the worker fetches one itself."""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from procrastinate.testing import InMemoryConnector

from yeti import day, heartbeat, worker
from yeti.jobs import make_jobs

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)


@pytest.fixture
def run(monkeypatch):
    """Run the catch-up against a timetable loaded at `loaded_at`, where each call to the real
    loader gives the next of `results`. Returns how many times it was asked."""

    async def run(loaded_at, *results):
        asked, left = [], list(results)

        async def when():
            return loaded_at

        async def load(st, now):
            asked.append(now)
            got = left.pop(0)
            if isinstance(got, Exception):
                raise got
            return got

        monkeypatch.setattr(day, "PgTimetable", lambda pool: SimpleNamespace(loaded_at=when))
        monkeypatch.setattr(day, "load_timetable", load)
        await day.catch_up_timetable(SimpleNamespace(pool=None, clock=lambda: NOW), pause=0)
        return len(asked)

    return run


async def test_no_timetable_is_fetched_once(run):
    assert await run(None, 12) == 1


@pytest.mark.parametrize("age", [timedelta(), timedelta(days=8)])
async def test_a_fresh_one_is_left_alone(run, age):
    assert await run(NOW - age) == 0


async def test_a_stale_one_is_fetched_again(run):
    assert await run(NOW - timedelta(days=8, seconds=1), 12) == 1


async def test_a_failed_download_is_logged_and_not_tried_again(run, caplog):
    assert await run(None, RuntimeError("no network"), 12) == 1
    assert "Timetable load failed" in caplog.text


async def test_it_waits_for_an_owner_then_fetches_once(run):
    """`load_timetable` answers None while there is nobody whose stops to keep."""
    assert await run(None, None, None, 12) == 3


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
