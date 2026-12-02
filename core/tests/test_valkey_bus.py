"""The real Valkey client keeps the same contract as MemoryBus. Skipped without VALKEY_TEST_URL."""

import asyncio
import os

import pytest

from yeti.live import ValkeyBus

URL = os.environ.get("VALKEY_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set VALKEY_TEST_URL to run against a real Valkey")


async def test_publish_reaches_a_subscriber_and_values_are_taken_once():
    bus = ValkeyBus(URL)
    try:
        async with bus.subscribe("t:chan") as messages:
            await bus.publish("t:chan", "hello")
            assert await asyncio.wait_for(anext(messages), 2) == "hello"
        await bus.set("t:key", "v", 5)
        assert await bus.get("t:key") == "v"
        assert await bus.take("t:key") == "v"
        assert await bus.take("t:key") is None
    finally:
        await bus.close()


async def test_a_subscriber_waiting_longer_than_the_default_read_timeout_still_gets_the_event():
    bus = ValkeyBus(URL)
    try:
        async with bus.subscribe("t:slow") as messages:
            waiting = asyncio.create_task(anext(messages))  # reading, so a read timeout would hit
            await asyncio.sleep(6)  # the client's default read timeout is 5 s
            await bus.publish("t:slow", "late")
            assert await asyncio.wait_for(waiting, 2) == "late"
    finally:
        await bus.close()
