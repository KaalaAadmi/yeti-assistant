"""The phone-key SQL on real Postgres: one key per person and kind of phone, a removed phone that
has decided approvals, and the web passkeys staying apart.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It deletes what it makes.
"""

import os
from uuid import uuid4

import pytest

from yeti.access import PgAccess
from yeti.device_keys import stored

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

KEY = stored(b"\x04" + bytes(range(64)))
OTHER = stored(b"\x04" + bytes(range(64, 128)))


@pytest.fixture
async def world():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=3)
    ids = [uuid4(), uuid4()]
    for i, user_id in enumerate(ids):
        await pool.execute(
            "INSERT INTO users (id, display_name, role) VALUES ($1, $2, 'flatmate')",
            user_id,
            f"phone-test-{i}",
        )
    try:
        yield PgAccess(pool), pool, ids
    finally:
        for user_id in ids:
            await pool.execute("DELETE FROM users WHERE id = $1", user_id)  # cascades devices
        await pool.close()


async def test_registering_again_keeps_one_row_and_swaps_the_key(world):
    access, pool, (me, _) = world
    first = await access.replace_phone_key(me, "ios", KEY)
    second = await access.replace_phone_key(me, "ios", OTHER)
    assert first == second  # the same device row, so what it decided stays linked
    (key,) = await access.phone_keys_of(me)
    assert key.public_key == b"\x04" + bytes(range(64, 128))
    android = await access.replace_phone_key(me, "android", KEY)
    assert android != first and len(await access.phone_keys_of(me)) == 2


async def test_removing_a_phone_that_decided_an_approval_keeps_the_approval(world):
    access, pool, (me, _) = world
    device = await access.replace_phone_key(me, "ios", KEY)
    approval = uuid4()
    await pool.execute(
        "INSERT INTO approvals (id, approver_id, summary, action, status, expires_at,"
        " decided_by, decided_device, decided_at)"
        " VALUES ($1, $2, 'test', '{}', 'approved', now() + interval '1 hour', $2, $3, now())",
        approval,
        me,
        device,
    )
    try:
        await access.remove_phone(device)  # the foreign key must not stop this
        row = await pool.fetchrow(
            "SELECT status, decided_device FROM approvals WHERE id = $1", approval
        )
        assert row["status"] == "approved" and row["decided_device"] is None
        assert await access.phone_keys_of(me) == []
    finally:
        await pool.execute("DELETE FROM approvals WHERE id = $1", approval)


async def test_a_web_passkey_is_not_a_phone_and_a_phone_is_not_a_passkey(world):
    access, _, (me, _) = world
    await access.add_passkey(me, '{"credential_id":"x","public_key":"AA","sign_count":0}')
    assert await access.phone_keys_of(me) == [] and await access.phones(me) == []
    await access.replace_phone_key(me, "ios", KEY)
    assert len(await access.passkeys_of(me)) == 1
    assert [p["platform"] for p in await access.phones(me)] == ["ios"]


async def test_remove_phone_only_removes_phones(world):
    access, pool, (me, _) = world
    passkey = await access.add_passkey(me, '{"credential_id":"x","public_key":"AA","sign_count":0}')
    await access.remove_phone(passkey)
    assert len(await access.passkeys_of(me)) == 1
    assert await access.phone_owner(passkey) is None
