import os
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

import pytest

from yeti.auth import ROLES, Account, User
from yeti.credentials import CachedRow
from yeti.reach import from_tailnet
from yeti.settings import Settings

SECRET_KEY = "k" * 64
BW_CLIENTSECRET = "client-secret-0123456789"
BW_PASSWORD = "master-password-0123456789"
HA_TOKEN = "ha-long-lived-token-abcdef123456"
EMAIL_PASSWORD = "yahoo-app-password-xyz987654"
ALL_SECRETS = (SECRET_KEY, BW_CLIENTSECRET, BW_PASSWORD, HA_TOKEN, EMAIL_PASSWORD)


@pytest.fixture
def from_tailscale():
    """For a test that calls a service directly: stands for a request that came over Tailscale."""
    token = from_tailnet.set(True)
    yield
    from_tailnet.reset(token)


# what production does not start without
PRODUCTION = dict(
    yeti_web_url="https://yeti.example",
    oidc_issuer_url="https://auth.example/application/o/yeti/",
    oidc_client_id="yeti",
    webauthn_rp_id="yeti.example",
    webauthn_origin="https://yeti.example",
    yeti_owner_email="arnav@example.test",
    yeti_trusted_proxy="172.20.0.5",
    yeti_tunnel_address="172.20.0.9",
    yeti_box_callers="172.20.0.7,172.20.0.1",  # the bot, and the host's callers
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Tests never read the developer's environment or .env."""
    for key in list(os.environ):
        if key.isupper() and key.startswith(
            (
                "YETI_",
                "BW_",
                "DATABASE_",
                "VALKEY_",
                "LITELLM_",
                "CONNECTORS_",
                "DEV_",
                "HINDSIGHT_",
                "OIDC_",
                "WEBAUTHN_",
            )
        ):
            monkeypatch.delenv(key)


# the permission rules hold whichever way someone signed in, so these modules run twice
BOTH_SIGN_INS = {
    "test_brain",
    "test_calendar",
    "test_chat",
    "test_daily",
    "test_day",
    "test_device_approval",
    "test_device_keys",
    "test_discord_links",
    "test_discord_privacy",
    "test_home",
    "test_home_routines",
    "test_house_api",
    "test_invites",
    "test_light_set",
    "test_list_place",
    "test_live",
    "test_location",
    "test_masking",
    "test_me",
    "test_media_api",
    "test_mornings",
    "test_permissions",
    "test_push",
    "test_removal",
    "test_stale_person",
    "test_today_cards",
    "test_voice_api",
    "test_wake",
    "test_wardrobe",
}
# `@pytest.mark.dev_only` keeps to one run a test of what only the dev login does


def pytest_generate_tests(metafunc):
    if metafunc.module.__name__.split(".")[-1] not in BOTH_SIGN_INS:
        return
    if metafunc.definition.get_closest_marker("dev_only"):
        return
    metafunc.parametrize("sign_in", ["dev", "token"], indirect=True)


@pytest.fixture(autouse=True)  # autouse: set up before any fixture that boots core
def sign_in(request, monkeypatch):
    """How `X-Dev-User: role` reaches core in this run: as it is, or as that person's token."""
    mode = getattr(request, "param", "dev")
    monkeypatch.setattr("tests.memory.SIGN_IN", mode)
    return mode


@pytest.fixture
def make_settings():
    def make(**overrides) -> Settings:
        values = dict(
            yeti_secret_key=SECRET_KEY,
            database_url="postgresql+asyncpg://u:p@localhost/db",
            valkey_url="redis://localhost:6379/1",
            litellm_base_url="http://homelab:4000",
            litellm_api_key="sk-dev-key-0123456789",
            bw_server="https://vault.example",
            bw_clientid="user.abc",
            bw_clientsecret=BW_CLIENTSECRET,
            bw_password=BW_PASSWORD,
        )
        values.update(overrides)
        if values.get("yeti_env") == "production":
            for name, value in PRODUCTION.items():
                values.setdefault(name, value)
        return Settings(_env_file=None, **values)

    return make


class MemoryCache:
    def __init__(self):
        self.rows: list[CachedRow] = []

    async def load(self):
        return list(self.rows)

    async def replace(self, rows):
        self.rows = list(rows)


def login_item(name, password, *, username=None, uris=()):
    return {
        "name": name,
        "login": {"username": username, "password": password, "uris": [{"uri": u} for u in uris]},
    }


class FakeBw:
    """Stands in for the `bw` subprocess: records every call, answers from a table."""

    def __init__(self, items=None, collections=None, fail=False):
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.items = items or []
        self.collections = collections or [
            {"id": "c-other", "name": "Other"},
            {"id": "c-yeti", "name": "YETI"},
        ]
        self.fail = fail

    async def __call__(self, args, env):
        from yeti.credentials import CredentialsUnavailable

        self.calls.append((list(args), dict(env)))
        if self.fail:
            raise CredentialsUnavailable("bw login failed: connection refused")
        import json

        match args:
            case ["unlock", *_]:
                return "SESSION-TOKEN-0123456789\n"
            case ["list", "collections"]:
                return json.dumps(self.collections)
            case ["list", "items", "--collectionid", cid]:
                return json.dumps(self.items if cid == "c-yeti" else [])
            case _:
                return ""


NOW = datetime(2025, 1, 1)


class MemoryUsers:
    def __init__(self):
        self.users: dict = {}
        self.linked: dict = {}  # discord id -> User
        self.subs: dict = {}  # sub -> user id
        self.gone: dict = {}  # user id -> (User, removed_at): moving out
        self.role_subs = False

    async def by_sub(self, sub):
        if self.role_subs and sub.startswith("role:"):  # the token twin of X-Dev-User
            role = sub.removeprefix("role:")
            if user := await self.by_role(role):
                return Account(user)
            return next((Account(u, at) for u, at in self.gone.values() if u.role == role), None)
        if (uid := self.subs.get(sub)) is None:
            return None
        if uid in self.gone:
            return Account(*self.gone[uid])
        return Account(self.users[uid]) if uid in self.users else None

    async def has_owner(self):
        return any(u.role == "owner" for u in self.users.values())

    async def claim_owner(self, sub, email, name, personality):
        if found := await self.by_sub(sub):
            return found.user
        if await self.has_owner():
            return None
        user = User(uuid4(), name, "owner", personality)
        self.users[user.id], self.subs[sub] = user, user.id
        return user

    async def add_missing(self, users):
        for u in users:
            self.users.setdefault(u.id, u)

    async def by_role(self, role):
        return next((u for u in self.users.values() if u.role == role), None)

    async def by_discord_id(self, discord_id):
        found = self.linked.get(discord_id)
        return found if found and found.id in self.users else None  # a removed person is hidden

    async def by_id(self, user_id):
        return self.users.get(user_id)

    async def set_discord(self, user_id, discord_id):
        self.linked = {d: u for d, u in self.linked.items() if u.id != user_id and d != discord_id}
        user = replace(self.users[user_id], discord_id=discord_id)
        self.users[user_id] = user
        if discord_id is not None:
            self.linked[discord_id] = user

    async def set_settings(self, user_id, personality, address):
        self.users[user_id] = replace(self.users[user_id], personality=personality, address=address)

    async def all(self):
        return sorted(self.users.values(), key=lambda u: ROLES.index(u.role))


def users_in(*roles):
    """A MemoryUsers already holding one fake user per role named."""
    store = MemoryUsers()
    for role in roles:
        user = User(uuid4(), role.title(), role)
        store.users[user.id] = user
    return store
