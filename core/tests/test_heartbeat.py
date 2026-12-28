"""The worker and the bot serve nothing, so a healthcheck asks when they last reported in."""

import asyncio
import contextlib
import os
from types import SimpleNamespace

from procrastinate.testing import InMemoryConnector

from yeti import heartbeat, worker
from yeti.jobs import make_jobs


def test_alive_only_with_a_recent_beat(tmp_path):
    path = tmp_path / "beat"
    assert not heartbeat.alive(path)
    heartbeat.beat(path)
    assert heartbeat.alive(path)
    os.utime(path, (0, 0))
    assert not heartbeat.alive(path)


async def test_the_worker_beats_with_all_four_job_slots_busy(tmp_path, monkeypatch):
    """A homelab may restart an unhealthy container, which would kill the jobs filling it."""
    monkeypatch.setattr(heartbeat, "PATH", tmp_path / "beat")
    jobs = make_jobs(SimpleNamespace(), InMemoryConnector())
    jobs.periodic_registry.periodic_tasks.clear()  # only the four below run
    busy, release, full = [], asyncio.Event(), asyncio.Event()

    @jobs.task(name="slow")
    async def slow():
        busy.append(1)
        if len(busy) == 4:
            full.set()
        await release.wait()

    async with jobs.open_async():
        for _ in range(4):
            await slow.defer_async()
        running = asyncio.create_task(worker.run(jobs, pause=0.01))
        try:
            await asyncio.wait_for(full.wait(), 5)
            heartbeat.PATH.unlink(missing_ok=True)
            await asyncio.sleep(0.05)
            assert heartbeat.alive(), "no beat while every slot was busy"
        finally:
            release.set()
            running.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await running
