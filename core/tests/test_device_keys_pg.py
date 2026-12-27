"""The phone-key SQL on real Postgres: one active key per person and kind of phone, a removed phone
that has decided approvals, and the web passkeys staying apart.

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


async def test_activating_a_new_key_removes_the_old_one_of_that_platform_only(world):
    access, pool, (me, _) = world
    first = await access.add_phone_key(me, "ios", KEY)
    second = await access.add_phone_key(me, "ios", OTHER, status="pending")
    assert [k.device_id for k in await access.phone_keys_of(me)] == [first]  # pending signs nothing
    android = await access.add_phone_key(me, "android", KEY)
    await access.activate_phone_key(second, me)
    active = {k.device_id for k in await access.phone_keys_of(me)}
    assert active == {second, android}
    status = await pool.fetchval("SELECT status FROM devices WHERE id = $1", first)
    assert status == "removed"


async def test_two_active_keys_for_one_platform_are_refused_by_the_index(world):
    access, _, (me, _) = world
    await access.add_phone_key(me, "ios", KEY)
    with pytest.raises(Exception, match="devices_one_active_phone_key"):
        await access.add_phone_key(me, "ios", OTHER)


async def test_removing_a_phone_that_decided_an_approval_keeps_the_approval(world):
    access, pool, (me, _) = world
    device = await access.add_phone_key(me, "ios", KEY)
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
        await access.remove_phone(device)
        row = await pool.fetchrow(
            "SELECT status, decided_device FROM approvals WHERE id = $1", approval
        )
        # the row is soft-removed, so the approval still says which key signed it
        assert row["status"] == "approved" and row["decided_device"] == device
        assert await access.phone_keys_of(me) == []
    finally:
        await pool.execute("DELETE FROM approvals WHERE id = $1", approval)


async def test_a_web_passkey_is_not_a_phone_and_a_phone_is_not_a_passkey(world):
    access, _, (me, _) = world
    await access.add_passkey(me, '{"credential_id":"x","public_key":"AA","sign_count":0}')
    assert await access.phone_keys_of(me) == [] and await access.phones(me) == []
    await access.add_phone_key(me, "ios", KEY)
    assert len(await access.passkeys_of(me)) == 1
    assert [p["platform"] for p in await access.phones(me)] == ["ios"]


async def test_remove_phone_only_removes_phones(world):
    access, pool, (me, _) = world
    passkey = await access.add_passkey(me, '{"credential_id":"x","public_key":"AA","sign_count":0}')
    await access.remove_phone(passkey)
    assert len(await access.passkeys_of(me)) == 1
    assert await access.phone_owner(passkey) is None


async def test_a_pending_passkey_cannot_approve_and_activating_it_keeps_the_others(world):
    access, _, (me, other) = world
    stored = '{"credential_id":"%s","public_key":"AA","sign_count":0}'
    first = await access.add_passkey(me, stored % "a")
    await access.add_passkey(me, stored % "old", "pending")
    second = await access.add_passkey(me, stored % "b", "pending")  # replaces the one waiting
    assert [p.device_id for p in await access.passkeys_of(me)] == [first]
    assert await access.activate_passkey(second, other) is False  # not theirs
    assert await access.activate_passkey(second, me) is True
    assert {p.device_id for p in await access.passkeys_of(me)} == {first, second}
    assert await access.activate_passkey(second, me) is False


async def test_a_removed_passkey_is_kept_as_a_row_and_approves_nothing(world):
    access, pool, (me, _) = world
    device = await access.add_passkey(me, '{"credential_id":"x","public_key":"AA","sign_count":0}')
    assert await access.passkey_owner(device) == me
    assert [r["id"] for r in await access.passkey_rows(me)] == [device]
    await access.remove_passkey(device)
    assert await access.passkeys_of(me) == [] and await access.passkey_rows(me) == []
    assert await access.passkey_owner(device) is None
    status = await pool.fetchval("SELECT status FROM devices WHERE id = $1", device)
    assert status == "removed"
