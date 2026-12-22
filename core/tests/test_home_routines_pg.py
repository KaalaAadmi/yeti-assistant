"""The routine store on real Postgres: the claim, the take and the drop.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It deletes what it makes.
"""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.access import PgAccess
from yeti.approvals import Approval
from yeti.auth import User
from yeti.closing import PgClosing
from yeti.db import PgChatStore
from yeti.home_routines import PgHomeRoutines, Routine, Run

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

NOW = datetime(2026, 3, 3, 9, 0, tzinfo=UTC)


@pytest.fixture
async def world():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=3)
    user = uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'routine-test', 'flatmate')", user
    )
    try:
        yield pool, user
    finally:
        await pool.execute("DELETE FROM approvals WHERE requested_by = $1", user)
        await pool.execute("DELETE FROM conversations WHERE user_id = $1", user)
        await pool.execute("DELETE FROM users WHERE id = $1", user)  # cascades routines and runs
        await pool.close()


async def test_a_routine_round_trips_and_each_run_is_claimed_and_taken_once(world):
    pool, user = world
    store = PgHomeRoutines(pool)
    r = Routine(uuid4(), user, {"name": "x"}, "own", user, True, NOW)
    await store.save(r)
    assert await store.get(r.id) == r and r in await store.enabled()
    assert await store.of(user) == [r]

    runs = [Run(r.id, "k", 0, NOW), Run(r.id, "k", 1, NOW + timedelta(hours=1))]
    assert await store.claim(runs) is True
    assert await store.claim(runs) is False
    (first,) = [x for x in await store.due(NOW) if x.routine_id == r.id]
    await store.keep(first, {"from": 1, "last": 2})
    (kept,) = [x for x in await store.due(NOW) if x.routine_id == r.id]
    assert kept.fade == {"from": 1, "last": 2}
    assert await store.done(kept, NOW) is True
    assert await store.done(kept, NOW) is False

    await store.drop(r.id, NOW)
    assert [x for x in await store.due(NOW + timedelta(hours=2)) if x.routine_id == r.id] == []
    assert await store.claim([Run(r.id, "k", 0, NOW), Run(r.id, "k", 2, NOW)]) is False
    await store.delete_of(user)
    assert await store.get(r.id) is None


async def test_waiting_saves_are_found_by_asker_and_server(world):
    pool, user = world
    access = PgAccess(pool)
    a = Approval(
        id=uuid4(),
        turn_id=None,
        requested_by=user,
        approver_id=user,
        category="own",
        area=None,
        summary="s",
        action={"server": "routines", "tool": "save_routine", "input": {}},
        status="pending",
        expires_at=NOW + timedelta(minutes=10),
    )
    await access.create_approval(a)
    assert [x.id for x in await access.asked_by(user, "routines", NOW)] == [a.id]
    assert await access.asked_by(user, "lists", NOW) == []


async def test_a_routine_conversation_is_never_idle_for_the_summariser(world):
    pool, user = world
    cid = uuid4()
    await pool.execute(
        "INSERT INTO conversations (id, user_id, channel, last_at) VALUES ($1, $2, 'routine', $3)",
        cid, user, NOW - timedelta(days=30),
    )  # fmt: skip
    idle = await PgClosing(pool).idle(NOW, NOW)
    assert cid not in [i.id for i in idle]


async def test_routine_runs_stay_out_of_the_conversation_list_and_briefs_stay_in(world):
    pool, user = world
    store = PgChatStore(pool)
    person = User(user, "routine-test", "flatmate")
    ids = {}
    for text in ("routine: Wind down", "morning brief"):
        ids[text] = await store.new_conversation(person, "routine")
        await store.begin_turn(uuid4(), ids[text], person, "routine", text)
    listed = [c["id"] for c in await store.conversations(person)]
    assert ids["morning brief"] in listed and ids["routine: Wind down"] not in listed
