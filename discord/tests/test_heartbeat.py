import asyncio
from types import SimpleNamespace

from yeti_discord.__main__ import keep_beating


async def test_the_bot_beats_only_while_it_is_connected(monkeypatch):
    beats = []
    monkeypatch.setattr("yeti.heartbeat.beat", lambda: beats.append(1))
    bot = SimpleNamespace(is_ready=lambda: ready, is_closed=lambda: False)
    ready = False
    task = asyncio.create_task(keep_beating(bot, pause=0))
    await asyncio.sleep(0.01)
    assert not beats
    ready = True
    await asyncio.sleep(0.01)
    assert beats
    task.cancel()
