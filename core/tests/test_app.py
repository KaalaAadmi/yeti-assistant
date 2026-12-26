import pytest
from fastapi.testclient import TestClient

from tests.conftest import PRODUCTION, FakeBw, MemoryCache, MemoryUsers, login_item
from tests.memory import with_sign_in
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials
from yeti.live import MemoryBus
from yeti.main import create_app
from yeti.settings import load_settings

REQUIRED = {
    "YETI_SECRET_KEY": "k" * 64,
    "DATABASE_URL": "postgresql+asyncpg://u:p@h/d",
    "VALKEY_URL": "redis://h/1",
    "LITELLM_BASE_URL": "http://h:4000",
    "LITELLM_API_KEY": "sk-x" * 5,
}


@pytest.mark.parametrize("missing", list(REQUIRED))
def test_each_missing_required_setting_exits_with_one_line_naming_it(
    missing, monkeypatch, tmp_path
):
    for key, value in REQUIRED.items():
        if key != missing:
            monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit) as exit_:
        load_settings(tmp_path / "no.env")
    assert str(exit_.value) == f"Missing required setting: {missing}"


def test_env_is_found_from_any_folder_and_bw_settings_are_optional(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "\n".join(f"{k}={v}" for k, v in REQUIRED.items())
        + "\nBW_CLIENTID=\nCONNECTORS_LIVE=a, b\n"
    )
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    monkeypatch.chdir(other_dir)
    settings = load_settings(env)
    assert settings.connectors_live == ["a", "b"] and not settings.bw_configured


def test_the_example_env_loads_once_its_pasted_lines_are_filled(monkeypatch, tmp_path):
    from yeti.settings import REPO_ROOT

    text = (REPO_ROOT / ".env.example").read_text()
    for key, value in REQUIRED.items():
        text = text.replace(f"\n{key}=\n", f"\n{key}={value}\n")
    env = tmp_path / ".env"
    env.write_text(text)
    assert load_settings(env).bw_collection == "YETI"


def test_the_env_file_is_gitignored_and_the_example_has_none_of_the_removed_settings():
    from yeti.settings import REPO_ROOT

    assert ".env" in (REPO_ROOT / ".gitignore").read_text().splitlines()
    example = (REPO_ROOT / ".env.example").read_text()
    for gone in (
        "HOME_ASSISTANT_URL",
        "HOME_ASSISTANT_TOKEN",
        "HA_VACUUM_ENTITY_ID",
        "MUSIC_ASSISTANT_URL",
        "SHERPA_API_URL",
        "SHERPA_API_TOKEN",
        "TFI_API_KEY",
        "MINIFLUX_URL",
        "MINIFLUX_API_KEY",
        "DISCORD_BOT_TOKEN",
        "OIDC_CLIENT_SECRET",
        "FIREFLY_",
        "PAPERLESS_URL",
        "YETI_STT_URL",
        "GITHUB_TOKEN",
    ):
        assert gone not in example


@pytest.fixture
def client(make_settings, monkeypatch):
    """The real routes, with the database and Vaultwarden replaced."""
    settings = make_settings(yeti_dev_login=True, connectors_live=["sherpa"])
    creds = Credentials(
        settings,
        MemoryCache(),
        run=FakeBw([login_item("sherpa", "t" * 20, uris=["http://homelab:8320"])]),
    )
    app = create_app(settings)

    async def reachable(url):
        return True

    async def noop_lifespan_setup(app_):
        await creds.load()
        app_.state.credentials = creds
        app_.state.registry = await build_registry(settings, creds, reachable)

    monkeypatch.setattr("yeti.main.run_migrations", lambda s: _done())
    monkeypatch.setattr("yeti.main.connect", lambda s: _pool())
    users = MemoryUsers()
    monkeypatch.setattr("yeti.main.PgUserStore", lambda pool: users)
    monkeypatch.setattr("yeti.main.refresh", noop_lifespan_setup)
    with with_sign_in(TestClient(app), users) as test_client:
        yield test_client


async def _done():
    return None


async def _pool():
    class Pool:
        async def close(self):
            return None

        async def execute(self, *args):  # the start-up sweep
            return "UPDATE 0"

    return Pool()


@pytest.mark.parametrize("sign_in", ["dev", "token"], indirect=True)
def test_connectors_endpoint_is_owner_only_and_never_shows_values(client):
    assert client.get("/v1/health/connectors").status_code == 401
    assert client.get("/v1/health/connectors", headers={"X-Dev-User": "nobody"}).status_code == 401
    assert (
        client.get("/v1/health/connectors", headers={"X-Dev-User": "flatmate"}).status_code == 403
    )
    response = client.get("/v1/health/connectors", headers={"X-Dev-User": "owner"})
    assert response.status_code == 200
    assert {"name": "sherpa", "state": "live (read-only)", "host": "homelab"} in response.json()
    assert "t" * 20 not in response.text


@pytest.mark.parametrize("sign_in", ["dev", "token"], indirect=True)
def test_reload_is_owner_only(client):
    assert (
        client.post("/v1/admin/credentials/reload", headers={"X-Dev-User": "partner"}).status_code
        == 403
    )
    response = client.post("/v1/admin/credentials/reload", headers={"X-Dev-User": "owner"})
    assert response.status_code == 200 and response.json()["items"] == ["sherpa"]
    assert "t" * 20 not in response.text


def test_dev_header_is_ignored_outside_development(make_settings, monkeypatch):
    # from Tailscale, so it is the sign-in that refuses and not the network rule
    app = create_app(make_settings(yeti_env="production"))
    monkeypatch.setattr("yeti.main.run_migrations", lambda s: _done())
    monkeypatch.setattr("yeti.main.connect", lambda s: _pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda pool: MemoryUsers())

    async def nothing(app_):
        app_.state.registry = await build_registry(
            app_.state.settings, Credentials(app_.state.settings, MemoryCache()), _up
        )

    monkeypatch.setattr("yeti.main.refresh", nothing)
    monkeypatch.setattr("yeti.main.check_roles", lambda gateway: _done())  # no gateway here
    monkeypatch.setattr("yeti.main.ValkeyBus", lambda url: MemoryBus())  # nor a Valkey
    with TestClient(app, client=("100.64.0.1", 1)) as test_client:
        assert (
            test_client.get("/v1/health/connectors", headers={"X-Dev-User": "owner"}).status_code
            == 401
        )


async def _up(url):
    return True


@pytest.mark.parametrize(
    "server,ok",
    [
        ("https://vault.example", True),
        ("https://localhost:8222", True),
        ("http://localhost:8222", False),
        ("http://127.0.0.1:8222", False),
        ("http://vault.example", False),
        ("ftp://localhost", False),
    ],
)
def test_bw_server_must_be_https_even_on_localhost(make_settings, server, ok):
    if ok:
        assert make_settings(bw_server=server).bw_server == server
    else:
        with pytest.raises(ValueError):
            make_settings(bw_server=server)


def test_litellm_key_is_required_in_development_only(make_settings, monkeypatch, tmp_path):
    for key, value in REQUIRED.items():
        if key != "LITELLM_API_KEY":
            monkeypatch.setenv(key, value)
    monkeypatch.setenv("YETI_ENV", "production")
    with pytest.raises(SystemExit) as no_web:
        load_settings(tmp_path / "no.env")
    assert str(no_web.value) == "Missing required setting: YETI_WEB_URL"
    for name, value in PRODUCTION.items():
        monkeypatch.setenv(name.upper(), value)
    assert load_settings(tmp_path / "no.env").litellm_api_key is None
    monkeypatch.setenv("YETI_ENV", "development")
    with pytest.raises(SystemExit) as exit_:
        load_settings(tmp_path / "no.env")
    assert str(exit_.value) == "Missing required setting: LITELLM_API_KEY"


def test_production_ignores_dev_settings_and_names_them(make_settings):
    dev_only = dict(connectors_live=["sherpa"], dev_email_to="a@b.c")
    prod = make_settings(yeti_env="production", litellm_api_key=None, **dev_only)
    assert (prod.connectors_live, prod.dev_email_to, prod.dev_login_enabled) == ([], None, False)
    assert prod.ignored_in_production == ["CONNECTORS_LIVE", "DEV_EMAIL_TO"]
    assert make_settings(yeti_env="production").ignored_in_production == []
    assert make_settings(**dev_only).connectors_live == ["sherpa"]  # development keeps them


def test_production_startup_logs_one_warning_about_ignored_settings(
    make_settings, monkeypatch, caplog
):
    import logging

    settings = make_settings(
        yeti_env="production",
        connectors_live=["sherpa"],
        yeti_tunnel_address="172.20.0.9",
        bw_server=None,
        bw_clientid=None,
    )
    monkeypatch.setattr("yeti.main.run_migrations", lambda s: _done())
    monkeypatch.setattr("yeti.main.connect", lambda s: _pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda pool: MemoryUsers())
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda pool: MemoryCache())
    monkeypatch.setattr("yeti.main.build_registry", lambda s, c: _registry(s, c))
    monkeypatch.setattr("yeti.main.refresh_forever", _never)
    monkeypatch.setattr("yeti.main.litellm_api_key", lambda s, c: "sk-from-the-vault")
    monkeypatch.setattr("yeti.main.check_roles", lambda gateway: _done())  # no gateway here
    caplog.set_level(logging.INFO, logger="yeti")
    with TestClient(create_app(settings)):
        pass
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["Ignored in production: CONNECTORS_LIVE"]
    assert not [r for r in caplog.records if "Vaultwarden unavailable" in r.getMessage()]


def test_startup_without_bw_settings_logs_one_line_and_never_calls_bw(
    make_settings, monkeypatch, caplog
):
    import logging

    calls = []

    async def no_bw(args, env):
        calls.append(args)
        return ""

    settings = make_settings(bw_server=None, bw_clientid=None)
    monkeypatch.setattr("yeti.credentials.run_bw", no_bw)
    monkeypatch.setattr("yeti.main.run_migrations", lambda s: _done())
    monkeypatch.setattr("yeti.main.connect", lambda s: _pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda pool: MemoryUsers())
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda pool: MemoryCache())
    monkeypatch.setattr("yeti.main.build_registry", lambda s, c: _registry(s, c))
    started = []
    monkeypatch.setattr("yeti.main.refresh_forever", lambda app: started.append(1))
    caplog.set_level(logging.INFO, logger="yeti")
    with TestClient(create_app(settings)):
        pass
    assert calls == [] and started == []
    lines = [r.getMessage() for r in caplog.records if "Credentials are off" in r.getMessage()]
    assert lines == ["Credentials are off (no BW_* settings): every connector is fake"]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


async def _registry(settings, creds):
    return await build_registry(settings, creds, _up)


async def _never(app):
    return None


def test_the_gateway_reads_its_master_key_from_the_environment_and_binds_locally():
    from yeti.settings import REPO_ROOT

    config = (REPO_ROOT / "dev" / "litellm.yaml").read_text()
    assert "master_key: os.environ/LITELLM_MASTER_KEY" in config
    assert not [line for line in config.splitlines() if "sk-" in line and "#" not in line]
    assert "--host 127.0.0.1" in config


DESCRIPTIONS = ("/openapi.json", "/docs", "/redoc")


@pytest.mark.parametrize("env", [{"yeti_env": "production"}, {"yeti_dev_login": False}])
def test_the_api_describes_itself_only_while_dev_login_is_on(make_settings, env):
    hidden = TestClient(create_app(make_settings(**env)))
    assert [hidden.get(p).status_code for p in DESCRIPTIONS] == [404, 404, 404]
    shown = TestClient(create_app(make_settings(yeti_dev_login=True)))
    assert [shown.get(p).status_code for p in DESCRIPTIONS] == [200, 200, 200]


def test_production_does_not_start_without_the_web_apps_address(make_settings):
    with pytest.raises(ValueError, match="YETI_WEB_URL"):
        make_settings(yeti_env="production", yeti_web_url=None)
    assert make_settings().yeti_web_url == "http://localhost:3000"
