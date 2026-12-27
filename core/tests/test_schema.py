"""Production migrates nothing: its login can't. It stops if the schema is behind."""

import os
import shutil
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import asyncpg
import pytest

from yeti import db
from yeti.settings import BadSetting

SUPER = os.environ.get("BACKUP_TEST_PG")  # a superuser on a scratch server, as CI has
FILES = sorted(f.name.split("_")[0] for f in db.MIGRATIONS.glob("*.sql"))


@pytest.fixture
def applied(monkeypatch):
    """Pretend the database has these versions. dbmate must not run at all."""

    def set_(versions):
        class Connection:
            async def fetch(self, sql):
                if versions is None:
                    raise RuntimeError("relation schema_migrations does not exist")
                return [{"version": v} for v in versions]

            async def close(self):
                pass

        async def connect(dsn):
            return Connection()

        async def no_dbmate(*args, **kwargs):
            raise AssertionError("production ran dbmate")

        monkeypatch.setattr(db.asyncpg, "connect", connect)
        monkeypatch.setattr(db.asyncio, "create_subprocess_exec", no_dbmate)

    return set_


def production(make_settings):
    return make_settings(yeti_env="production", litellm_api_key=None)


async def test_a_schema_that_is_up_to_date_starts(applied, make_settings):
    applied(FILES)
    await db.run_migrations(production(make_settings))


async def test_a_database_ahead_of_this_code_is_accepted(applied, make_settings):
    applied([*FILES, "99999999999999"])  # rolled-back code must still start
    await db.run_migrations(production(make_settings))


@pytest.mark.skipif(not SUPER, reason="needs a throwaway Postgres")
async def test_an_older_images_migrate_accepts_a_newer_database(tmp_path, monkeypatch):
    """The runbook's "Roll back": the older `yeti-migrate` runs first, with fewer files than the
    database has applied, and must exit 0. Then the older core starts."""
    scratch = f"rb_{uuid4().hex[:8]}"
    url = f"{SUPER.rsplit('/', 1)[0]}/{scratch}"
    older = tmp_path / "migrations"
    older.mkdir()
    for file in sorted(db.MIGRATIONS.glob("*.sql"))[:-1]:
        shutil.copy(file, older)

    def migrate(folder):  # what deploy/migrate.Dockerfile runs
        command = [
            "dbmate",
            "--migrations-dir",
            str(folder),
            "--no-dump-schema",
            "--wait",
            "migrate",
        ]
        env = os.environ | {
            "DATABASE_URL": url.replace("postgresql", "postgres") + "?sslmode=disable"
        }
        return subprocess.run(command, env=env, capture_output=True, text=True)

    admin = await asyncpg.connect(SUPER)
    try:
        await admin.execute(f"CREATE DATABASE {scratch}")
        fresh = await asyncpg.connect(url)  # as db-database.sql does, before any migration
        await fresh.execute("CREATE EXTENSION vector")
        await fresh.close()
        new = migrate(db.MIGRATIONS)
        assert new.returncode == 0, new.stderr
        old = migrate(older)
        assert old.returncode == 0, old.stderr
        monkeypatch.setattr(db, "MIGRATIONS", older)
        await db.check_schema(SimpleNamespace(asyncpg_dsn=url))
    finally:
        await admin.execute(f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE)")
        await admin.close()


@pytest.mark.parametrize("have", [[], None, FILES[:-1], FILES[1:]])
async def test_a_schema_that_is_behind_stops_core(applied, make_settings, have):
    applied(have)
    with pytest.raises(BadSetting, match="yeti-migrate"):
        await db.run_migrations(production(make_settings))
