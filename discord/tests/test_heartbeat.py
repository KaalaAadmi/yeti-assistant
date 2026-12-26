import asyncio
from types import SimpleNamespace

import pytest

from yeti_discord import __main__ as entry
from yeti_discord import bot as glue
from yeti_discord.__main__ import keep_beating


async def test_the_bot_beats_only_while_it_is_connected(monkeypatch):
    beats = []
    monkeypatch.setattr("yeti.heartbeat.beat", lambda: beats.append(1))
    bot = SimpleNamespace(is_ready=lambda: ready, is_closed=lambda: False, connected=True)
    ready = False
    task = asyncio.create_task(keep_beating(bot, pause=0))
    await asyncio.sleep(0.01)
    assert not beats
    ready = True
    await asyncio.sleep(0.01)
    assert beats
    task.cancel()


async def test_a_dropped_gateway_stops_the_beat(monkeypatch):
    """discord.py stays "ready" through a disconnect, so the bot keeps its own note."""
    rules = SimpleNamespace(config=SimpleNamespace(guild_id="1"))
    bot = glue.build(SimpleNamespace(core=None), rules)
    assert bot.connected is False
    await bot.on_resumed()
    assert bot.connected is True
    await bot.on_disconnect()
    assert bot.connected is False
    beats = []
    monkeypatch.setattr("yeti.heartbeat.beat", lambda: beats.append(1))
    bot.is_ready = lambda: True
    task = asyncio.create_task(keep_beating(bot, pause=0))
    await asyncio.sleep(0.01)
    task.cancel()
    assert not beats


async def test_the_bot_redacts_its_logs_before_anything_else(monkeypatch):
    done = []
    monkeypatch.setattr(entry, "redact_logs", lambda: done.append("redacted"))

    def stop():
        done.append("settings")
        raise SystemExit

    monkeypatch.setattr(entry, "load_settings", stop)
    with pytest.raises(SystemExit):
        await entry.main()
    assert done == ["redacted", "settings"]
