"""The box's two logins (`deploy/db-logins.sql`): the app's reads and writes rows and nothing more.

Skipped without DATABASE_APP_URL: the `yeti_app` login on a scratch database that db-logins.sql and
then every migration (as `yeti`) have run on."""

import os
from uuid import uuid4

import asyncpg
import procrastinate
import pytest

from yeti.db import MIGRATIONS, as_user, check_schema

URL = os.environ.get("DATABASE_APP_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_APP_URL to run as the app's login")


@pytest.fixture
async def pool():
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=2)
    yield pool
    await pool.close()


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE sneaky (n int)",
        "ALTER TABLE users ADD COLUMN sneaky int",
        "DROP TABLE users",
        "TRUNCATE users",
        "ALTER TABLE household_notes DISABLE ROW LEVEL SECURITY",
        "DELETE FROM schema_migrations",
        "INSERT INTO schema_migrations VALUES ('1')",
        "CREATE ROLE sneaky",
        "SET ROLE yeti",
        "CREATE TEMP TABLE sneaky (n int)",
    ],
)
async def test_the_app_login_changes_no_schema(pool, sql):
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute(sql)


async def test_it_reads_that_every_migration_is_applied():
    await check_schema(type("S", (), {"asyncpg_dsn": URL}))
    assert list(MIGRATIONS.glob("*.sql"))


async def test_rows_and_sequences_work_and_row_security_still_holds(pool):
    me, other, note = uuid4(), uuid4(), uuid4()
    for user in (me, other):
        await pool.execute(
            "INSERT INTO users (id, display_name, role, personality)"
            " VALUES ($1, 'T', 'guest', 'composed')",
            user,
        )
    try:
        async with as_user(pool, me) as conn:
            await conn.execute(
                "INSERT INTO household_notes (id, scope, author_id, title, body)"
                " VALUES ($1, 'personal', $2, 't', 'b')",
                note,
                me,
            )
        async with as_user(pool, other) as conn:
            seen = "SELECT count(*) FROM household_notes WHERE id = $1"
            assert await conn.fetchval(seen, note) == 0
    finally:
        async with as_user(pool, me) as conn:
            await conn.execute("DELETE FROM household_notes WHERE id = $1", note)
        await pool.execute("DELETE FROM users WHERE id = ANY($1)", [me, other])


async def test_pgvector_works(pool):
    vector = "[" + ",".join(["0.1"] * 1024) + "]"
    assert await pool.fetchval("SELECT $1::text::vector <=> $1::text::vector", vector) < 1e-6


async def test_procrastinate_queues_and_runs_a_job():
    ran = []
    app = procrastinate.App(connector=procrastinate.PsycopgConnector(conninfo=URL))

    @app.task(name="t", queue="test-logins", queueing_lock="test-logins")
    async def t():
        ran.append(1)

    async with app.open_async():
        await t.defer_async()
        await app.run_worker_async(
            queues=["test-logins"], wait=False, delete_jobs="always", install_signal_handlers=False
        )
    assert ran == [1]
