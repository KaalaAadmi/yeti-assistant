"""The first owner and the join binding on real Postgres, where the lock and the unique index are.

Skipped without DATABASE_TEST_URL, and on a database that already has an owner: it must not touch
one it did not make. It deletes what it makes.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.access import PgAccess
from yeti.db import PgUserStore

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
NAME = "first owner test"


@pytest.fixture
async def world():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=6, max_size=8)
    users = PgUserStore(pool)
    if await users.has_owner():
        await pool.close()
        pytest.skip("this database has an owner already")
    yield pool, users
    mine = "SELECT id FROM users WHERE display_name = $1"
    await pool.execute(f"DELETE FROM invites WHERE created_by IN ({mine})", NAME)
    await pool.execute("DELETE FROM users WHERE display_name = $1", NAME)
    await pool.close()


async def claim(users, sub):
    return await users.claim_owner(sub, "owner@example.test", NAME, "composed")


async def test_the_apps_requests_at_once_make_one_owner_and_all_get_it(world):
    _, users = world
    got = await asyncio.gather(*(claim(users, "sub-a") for _ in range(6)))
    assert len({u.id for u in got}) == 1
    assert (await users.by_sub("sub-a")).user.id == got[0].id


async def test_of_two_accounts_at_once_only_one_becomes_owner(world):
    pool, users = world
    got = await asyncio.gather(*(claim(users, f"sub-{n}") for n in range(6)))
    assert len([u for u in got if u]) == 1
    assert await pool.fetchval("SELECT count(*) FROM users WHERE role = 'owner'") == 1


async def test_a_join_by_an_account_that_is_taken_leaves_the_invite_unused(world):
    pool, users = world
    owner, access = await claim(users, "sub-owner"), PgAccess(pool)
    token = uuid4().hex
    invite = await access.add_invite(NAME, "flatmate", [], NOW + timedelta(hours=24), owner.id)
    assert await access.set_invite_token(invite, token, NOW)
    assert await access.redeem_invite(token, "composed", NOW, sub="sub-owner") is None
    assert await access.redeem_invite(token, "composed", NOW, sub="sub-new")
    assert (await users.by_sub("sub-new")).user.role == "flatmate"
