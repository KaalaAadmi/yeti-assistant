"""The push outbox rows and the notice action claim on real Postgres.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It deletes what it makes.
"""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.access import PgAccess
from yeti.outbox import PUSH, PgOutbox

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

NOW = datetime(2026, 3, 3, 9, 0, tzinfo=UTC)


@pytest.fixture
async def world():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=3)
    user = uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'push-test', 'flatmate')", user
    )
    try:
        yield pool, user
    finally:
        await pool.execute("DELETE FROM users WHERE id = $1", user)  # cascades outbox and notices
        await pool.close()


async def test_a_push_row_is_kept_apart_from_discord_and_waits_for_its_retry_time(world):
    pool, user = world
    store = PgOutbox(pool)
    push = await store.add(user, "{}", NOW, kind=PUSH)
    dm = await store.add(user, "hello", NOW)
    assert [r["id"] for r in await store.due(10, NOW, push=True)] == [push]
    assert [r["id"] for r in await store.due(10, NOW)] == [dm]
    await store.retry_later(push, NOW + timedelta(seconds=30))
    assert await store.due(10, NOW + timedelta(seconds=29), push=True) == []
    (row,) = await store.due(10, NOW + timedelta(seconds=30), push=True)
    assert row["attempts"] == 1


async def test_only_the_first_action_on_a_notice_wins(world):
    pool, user = world
    access = PgAccess(pool)
    notice = uuid4()
    await access.create_notice(notice, user, "reminder", "x")
    assert await access.record_notice_action(notice, "done", user) is True
    assert await access.record_notice_action(notice, "done", user) is False
    assert await access.record_notice_action(notice, "in_1_hour", user) is False
    assert (
        await pool.fetchval("SELECT count(*) FROM notice_actions WHERE notice_id = $1", notice) == 1
    )


async def test_a_push_token_is_on_one_row_and_can_be_taken_off(world):
    pool, user = world
    access, old, new = PgAccess(pool), uuid4(), uuid4()
    token = f"test-{uuid4()}"
    for device, platform in ((old, "ios"), (new, "android")):  # one active key a platform
        await pool.execute(
            "INSERT INTO devices (id, user_id, platform) VALUES ($1, $2, $3)",
            device,
            user,
            platform,
        )

    async def held():
        rows = await pool.fetch("SELECT id, push_token FROM devices WHERE user_id = $1", user)
        return {r["id"]: r["push_token"] for r in rows}

    await access.set_push_token(old, token)
    await access.set_push_token(new, token)
    assert await held() == {old: token, new: token}  # the same person's phone, registered twice
    await access.set_push_token(new, None)  # sign-out names one row, and the handset goes quiet
    assert await held() == {old: None, new: None}
    await access.set_push_token(old, token)

    other, theirs = uuid4(), uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'push-test', 'flatmate')", other
    )
    try:
        await pool.execute(
            "INSERT INTO devices (id, user_id, platform) VALUES ($1, $2, 'ios')", theirs, other
        )
        await access.set_push_token(theirs, token)
        assert await held() == {old: None, new: None}
    finally:
        await pool.execute("DELETE FROM users WHERE id = $1", other)
