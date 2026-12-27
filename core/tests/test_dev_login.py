from fastapi.testclient import TestClient

from tests.conftest import MemoryCache, MemoryUsers
from yeti.auth import ROLES
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials
from yeti.dev_seed import DEV_USERS, seed_dev_users
from yeti.live import MemoryBus
from yeti.main import create_app


def test_the_seed_is_one_fake_user_per_role_with_stable_ids():
    assert [u.role for u in DEV_USERS] == list(ROLES)
    assert len({u.id for u in DEV_USERS}) == 4


async def test_seed_adds_the_four_users_in_development_and_is_safe_to_repeat(make_settings):
    store = MemoryUsers()
    assert await seed_dev_users(make_settings(), store) is True
    await seed_dev_users(make_settings(), store)
    assert [u.role for u in await store.all()] == list(ROLES)


async def test_seed_never_runs_outside_development(make_settings):
    store = MemoryUsers()
    assert await seed_dev_users(make_settings(yeti_env="production"), store) is False
    assert await store.all() == []


async def test_seed_keeps_a_user_that_already_exists(make_settings):
    store = MemoryUsers()
    renamed = DEV_USERS[0].__class__(DEV_USERS[0].id, "Someone Else", "owner")
    store.users[renamed.id] = renamed
    await seed_dev_users(make_settings(), store)
    assert store.users[renamed.id].display_name == "Someone Else"


async def _noop():
    return None


async def _up(url):
    return True


def booted(make_settings, monkeypatch, **overrides):
    """The real app and routes. Only the database is swapped for in-memory stores."""
    settings = make_settings(**overrides)
    users = MemoryUsers()

    async def pool():
        class Pool:
            async def close(self):
                return None

            async def execute(self, *args):  # the start-up sweep
                return "UPDATE 0"

        return Pool()

    async def refresh(app):
        app.state.registry = await build_registry(
            settings, Credentials(settings, MemoryCache()), _up
        )

    monkeypatch.setattr("yeti.main.run_migrations", lambda s: _noop())
    monkeypatch.setattr("yeti.main.connect", lambda s: pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda p: users)
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda p: MemoryCache())
    monkeypatch.setattr("yeti.main.refresh", refresh)

    async def roles_are_there(gateway):  # tests/test_startup.py covers the check
        return None

    monkeypatch.setattr("yeti.main.check_roles", roles_are_there)
    monkeypatch.setattr("yeti.main.ValkeyBus", lambda url: MemoryBus())  # no Valkey here
    return TestClient(create_app(settings), client=("100.64.0.1", 1)), users


def test_startup_seeds_the_picker_and_each_user_can_sign_in(make_settings, monkeypatch):
    client, _ = booted(make_settings, monkeypatch, yeti_dev_login=True)
    with client:
        listed = client.get("/v1/dev/users").json()
        assert [u["role"] for u in listed] == list(ROLES)
        assert [u["display_name"] for u in listed] == ["Arnav", "Priya", "Marco", "Jess"]
        for role in ROLES:
            expected = 200 if role == "owner" else 403
            got = client.get("/v1/health/connectors", headers={"X-Dev-User": role}).status_code
            assert got == expected


def test_in_production_nothing_is_seeded_and_there_is_no_picker(make_settings, monkeypatch):
    client, users = booted(make_settings, monkeypatch, yeti_env="production")
    with client:
        assert users.users == {}
        assert client.get("/v1/dev/users").status_code == 404
        assert client.post("/v1/dev/sign-in", headers={"X-Dev-User": "owner"}).status_code == 404
        sign_in = client.get("/v1/health/connectors", headers={"X-Dev-User": "owner"})
        assert (sign_in.status_code, sign_in.json()["detail"]) == (401, "Sign in first")


def test_with_the_flag_off_in_development_there_is_no_picker_either(make_settings, monkeypatch):
    client, _ = booted(make_settings, monkeypatch, yeti_dev_login=False)
    with client:
        assert client.get("/v1/dev/users").status_code == 404
        assert client.post("/v1/dev/sign-in", headers={"X-Dev-User": "owner"}).status_code == 404
        assert (
            client.get("/v1/health/connectors", headers={"X-Dev-User": "owner"}).status_code == 501
        )


def test_only_the_listed_web_origin_may_call_core(make_settings, monkeypatch):
    client, _ = booted(
        make_settings,
        monkeypatch,
        yeti_dev_login=True,
        yeti_allowed_origins=["http://localhost:3000"],
    )
    with client:
        ask = {
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-dev-user",
        }
        ok = client.options("/v1/chat", headers={"Origin": "http://localhost:3000", **ask})
        assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
        other = client.options("/v1/chat", headers={"Origin": "http://evil.example", **ask})
        assert "access-control-allow-origin" not in other.headers


def test_the_web_app_may_use_every_method_core_serves(make_settings, monkeypatch):
    """A browser asks before a PUT or DELETE; a method missing from CORS fails only in a browser."""
    client, _ = booted(make_settings, monkeypatch, yeti_allowed_origins=["http://localhost:3000"])
    served = {m.upper() for ops in client.app.openapi()["paths"].values() for m in ops}
    with client:
        for method in sorted(served):
            ask = {"Origin": "http://localhost:3000", "Access-Control-Request-Method": method}
            assert client.options("/v1/chat", headers=ask).status_code == 200, method
