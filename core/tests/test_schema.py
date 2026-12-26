"""Production migrates nothing: its login can't. It stops if the schema is behind."""

import pytest

from yeti import db
from yeti.settings import BadSetting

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
    applied([*FILES, "99999999999999"])  # a newer one: rolled-back code must still start
    await db.run_migrations(production(make_settings))


@pytest.mark.parametrize("have", [[], None, FILES[:-1], FILES[1:]])
async def test_a_schema_that_is_behind_stops_core(applied, make_settings, have):
    applied(have)
    with pytest.raises(BadSetting, match="yeti-migrate"):
        await db.run_migrations(production(make_settings))
