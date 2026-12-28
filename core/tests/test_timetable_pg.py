"""The swap, the button and the one-run lock in Postgres, which the memory stores only imitate.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It leaves the tables empty."""

import os
from datetime import UTC, date, datetime, timedelta

import pytest

from yeti.connectors.tfi import CheckState, Loaded, PgTimetable, Row

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")
NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def file(stop: str, mode: str = "luas") -> Loaded:
    return Loaded(
        {stop: stop}, [Row("T", stop, "Red", mode, "WK", 1, 1)], {("WK", date(2026, 12, 28))}
    )


@pytest.fixture
async def table():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=5)

    async def clear():
        for name in ("tfi_stops", "tfi_trips", "tfi_services", "tfi_loaded", "tfi_check"):
            await pool.execute(f"DELETE FROM {name}")  # noqa: S608  (fixed names)
        await pool.execute("INSERT INTO tfi_check DEFAULT VALUES")

    await clear()
    yield PgTimetable(pool)
    await clear()
    await pool.close()


async def test_a_load_that_fails_half_way_leaves_the_old_one_whole(table):
    await table.replace(file("Old"), NOW, etag='"a"', dated=date(2026, 12, 27))
    with pytest.raises(Exception, match="check constraint"):
        await table.replace(file("New", mode="ferry"), NOW, etag='"b"')
    assert await table.stop_ids(["Old"]) == ["Old"] and await table.stop_ids(["New"]) == []
    assert await table.state() == CheckState(etag='"a"', dated=date(2026, 12, 27))


async def test_a_press_waits_once_and_not_while_a_run_is_on(table):
    await table.press(NOW)
    await table.press(NOW + timedelta(seconds=5))
    assert (await table.state()).requested_at == NOW
    await table.save(requested_at=None, running_since=NOW)
    await table.press(NOW + timedelta(minutes=1))
    assert (await table.state()).requested_at is None
    await table.press(NOW + timedelta(hours=1))  # that run was killed long ago
    assert (await table.state()).requested_at == NOW + timedelta(hours=1)


async def test_only_one_holds_the_lock(table):
    async with table.lock() as first, table.lock() as second:
        assert (first, second) == (True, False)
    async with table.lock() as again:
        assert again
