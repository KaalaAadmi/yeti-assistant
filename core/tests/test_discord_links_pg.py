"""Two sweeps at once send one DM, on real Postgres (READ COMMITTED).

Skipped without DATABASE_TEST_URL, a migrated scratch database, for example
`postgresql://yeti_dev:yeti_dev@localhost:5433/yeti_scratch`. It deletes what it makes.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.discord_links import EXPIRES, DiscordLinks, LinkRequest, PgDiscordLinks

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")

ROUNDS = 25


class CountingOutbox:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    async def dm_account(self, discord_id, text):
        await asyncio.sleep(0)  # let the other sweep run while this one "sends"
        self.sent.append((discord_id, text))


@pytest.fixture
async def pool():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=2, max_size=4)
    user_id = uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'link-race', 'flatmate')", user_id
    )
    try:
        yield pool, user_id
    finally:
        await pool.execute("DELETE FROM users WHERE id = $1", user_id)  # cascades the requests
        await pool.close()


async def old_request(pool, user_id, discord_id):
    now = datetime.now(UTC)
    request = LinkRequest(
        uuid4(), discord_id, "race#1", user_id, "pending", now - EXPIRES - timedelta(minutes=1)
    )
    assert await PgDiscordLinks(pool).add(request)
    return request


async def test_two_sweeps_at_once_send_one_dm_each_round(pool):
    pool, user_id = pool
    outbox = CountingOutbox()
    links = DiscordLinks(PgDiscordLinks(pool), None, outbox, None, lambda: datetime.now(UTC), {})
    for i in range(ROUNDS):
        outbox.sent.clear()
        request = await old_request(pool, user_id, f"race-{i}")
        counts = await asyncio.gather(links.expire(), links.expire())
        assert sorted(counts) == [0, 1], f"round {i}: {counts}"
        assert [d for d, _ in outbox.sent] == [request.discord_id]


async def test_the_second_update_waits_for_the_first_then_finds_nothing_pending(pool):
    pool, user_id = pool
    request = await old_request(pool, user_id, "race-lock")
    update = (
        "UPDATE discord_link_requests SET status = 'expired'"
        " WHERE status = 'pending' AND created_at <= $1 AND id = $2 RETURNING id"
    )
    since = datetime.now(UTC) - EXPIRES
    async with pool.acquire() as first, pool.acquire() as second:
        tx = first.transaction()
        await tx.start()
        assert await first.fetch(update, since, request.id)  # holds the row lock
        waiting = asyncio.create_task(second.fetch(update, since, request.id))
        await asyncio.sleep(0.3)
        assert not waiting.done(), "the second UPDATE should be waiting on the row lock"
        await tx.commit()
        assert await asyncio.wait_for(waiting, 5) == []


async def test_people_shows_the_handle_of_the_account_that_is_linked_now(pool):
    from yeti.access import PgAccess

    pool, user_id = pool
    old, new = f"old{uuid4().hex[:8]}", f"new{uuid4().hex[:8]}"
    now = datetime.now(UTC)
    for discord_id, name, at in (
        (old, "old#1", now - timedelta(days=2)),
        (new, "new#2", now - timedelta(days=1)),
    ):
        await pool.execute(
            "INSERT INTO discord_link_requests"
            " (id, discord_id, discord_name, user_id, status, created_at, decided_at)"
            " VALUES ($1, $2, $3, $4, 'approved', $5, $5)",
            uuid4(), discord_id, name, user_id, at,
        )  # fmt: skip

    async def row():
        return next(p for p in await PgAccess(pool).people() if p["id"] == user_id)

    assert (await row())["discord_name"] is None  # approved once, but not linked now
    await pool.execute("UPDATE users SET discord_id = $2 WHERE id = $1", user_id, new)
    assert (await row())["discord_name"] == "new#2" and (await row())["discord_linked"] is True
    await pool.execute("UPDATE users SET discord_id = $2 WHERE id = $1", user_id, old)
    assert (await row())["discord_name"] == "old#1"  # the request for the account that is linked
