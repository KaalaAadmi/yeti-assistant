"""The invite SQL on real Postgres: of two joins at once one wins, a failed join leaves the invite
unused, and a moved-out person's invite goes with them.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It deletes what it makes.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.access import PgAccess

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


@pytest.fixture
async def world():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=2, max_size=4)
    owner = uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'invite test', 'owner')", owner
    )
    yield pool, PgAccess(pool), owner
    await pool.execute("DELETE FROM invites WHERE created_by = $1", owner)
    await pool.execute("DELETE FROM approval_grants WHERE granted_by = $1", owner)
    await pool.execute("DELETE FROM users WHERE display_name LIKE 'invite test%'")
    await pool.execute("DELETE FROM users WHERE id = $1", owner)
    await pool.close()


async def invite(access, owner, token, grants=()):
    invite_id = await access.add_invite(
        "invite test sam", "flatmate", list(grants), NOW + timedelta(hours=24), owner
    )
    assert await access.set_invite_token(invite_id, token, NOW)
    return invite_id


async def test_of_two_joins_at_once_exactly_one_wins(world):
    pool, access, owner = world
    token = uuid4().hex
    await invite(access, owner, token, ["shared_lists"])
    got = await asyncio.gather(*(access.redeem_invite(token, "composed", NOW) for _ in range(2)))
    assert [g for g in got if g] == [{"display_name": "invite test sam", "role": "flatmate"}]
    assert await access.open_invites(NOW) == []


async def test_a_failed_join_leaves_the_invite_unused(world):
    pool, access, owner = world
    token = uuid4().hex
    await invite(access, owner, token, ["not-a-grant"])  # the grant insert is refused
    with pytest.raises(Exception, match="check|violates"):
        await access.redeem_invite(token, "composed", NOW)
    assert len(await access.open_invites(NOW)) == 1
    assert not await pool.fetchval("SELECT 1 FROM users WHERE display_name = 'invite test sam'")


async def test_expiry_cancel_and_moving_out(world):
    pool, access, owner = world
    token = uuid4().hex
    invite_id = await invite(access, owner, token)
    assert not await access.redeem_invite(token, "composed", NOW + timedelta(hours=24))
    assert await access.redeem_invite(token, "composed", NOW)
    assert not await access.cancel_invite(invite_id, NOW)
    person = await pool.fetchval("SELECT person_id FROM invites WHERE id = $1", invite_id)
    await access.purge_person(person)
    assert not await pool.fetchval("SELECT 1 FROM invites WHERE id = $1", invite_id)


async def test_a_cancelled_link_is_dead(world):
    pool, access, owner = world
    token = uuid4().hex
    invite_id = await invite(access, owner, token)
    assert await access.cancel_invite(invite_id, NOW)
    assert not await access.redeem_invite(token, "composed", NOW)
    assert not await access.set_invite_token(invite_id, uuid4().hex, NOW)
    assert await access.open_invites(NOW) == []


async def test_the_usage_counts_and_the_database_ping(world):
    pool, access, owner = world
    cid, later = uuid4(), NOW + timedelta(days=4000)  # no real turn is that late
    await pool.execute(
        "INSERT INTO conversations (id, user_id, channel) VALUES ($1, $2, 'web')", cid, owner
    )
    for data_class in ("private", "private", "public"):
        await pool.execute(
            "INSERT INTO turns (id, conversation_id, user_id, channel, input_text, model_role,"
            " data_class, status, created_at) VALUES ($1, $2, $3, 'web', 'x', 'yeti-fast', $4,"
            " 'ok', $5)",
            uuid4(), cid, owner, data_class, later,
        )  # fmt: skip
    try:
        await access.ping()
        got = sorted(await access.turn_counts(later))
        assert got == [("yeti-fast", "private", 2), ("yeti-fast", "public", 1)]
    finally:
        await pool.execute("DELETE FROM conversations WHERE id = $1", cid)
