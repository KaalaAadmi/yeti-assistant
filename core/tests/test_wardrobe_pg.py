"""The outfit log on real Postgres. Skipped without DATABASE_TEST_URL (a migrated scratch one)."""

import os
from datetime import date
from uuid import uuid4

import pytest

from yeti.wardrobe import PgOutfits

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")


async def test_what_was_worn_is_read_back_from_a_day_on_and_only_its_owners():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=2)
    user = uuid4()
    await pool.execute(
        "INSERT INTO users (id, display_name, role) VALUES ($1, 'outfit-test', 'flatmate')", user
    )
    try:
        log = PgOutfits(pool)
        await log.add(user, date(2026, 12, 20), ["w1", "w4"], True)
        await log.add(user, date(2026, 12, 1), ["w2"], False)
        assert await log.since(user, date(2026, 12, 15)) == [(date(2026, 12, 20), ["w1", "w4"])]
        assert await log.since(uuid4(), date(2026, 1, 1)) == []
    finally:
        await pool.execute("DELETE FROM users WHERE id = $1", user)  # cascades the log
        await pool.close()
