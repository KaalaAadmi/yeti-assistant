"""The worker and the bot serve nothing, so a healthcheck asks when they last reported in."""

import os
from types import SimpleNamespace

from procrastinate.testing import InMemoryConnector

from yeti import heartbeat
from yeti.jobs import make_jobs


def test_alive_only_with_a_recent_beat(tmp_path):
    path = tmp_path / "beat"
    assert not heartbeat.alive(path)
    heartbeat.beat(path)
    assert heartbeat.alive(path)
    os.utime(path, (0, 0))
    assert not heartbeat.alive(path)


async def test_the_workers_tick_beats_even_when_delivering_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(heartbeat, "PATH", tmp_path / "beat")

    async def broken(now):
        raise ConnectionError

    st = SimpleNamespace(delivery=SimpleNamespace(fire_due=broken))
    jobs = make_jobs(st, InMemoryConnector())
    try:
        await jobs.tasks["tick"].func(timestamp=0)
    except ConnectionError:
        pass
    assert heartbeat.alive()
