"""Production refuses to start rather than run with sign-in half set up."""

import re
from pathlib import Path

import pytest

from tests.conftest import PRODUCTION, SECRET_KEY
from tests.memory import boot
from tests.test_chat import Models
from yeti.settings import load_settings

GOOD = dict(
    YETI_ENV="production",
    YETI_SECRET_KEY=SECRET_KEY,
    DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
    VALKEY_URL="redis://localhost:6379/1",
    LITELLM_BASE_URL="http://litellm:4000",
) | {name.upper(): value for name, value in PRODUCTION.items()}


def start(monkeypatch, **changed):
    for name, value in (GOOD | changed).items():
        monkeypatch.setenv(name, value)
    return load_settings(env_file=None)


def test_a_complete_production_setup_starts(monkeypatch):
    assert not start(monkeypatch).dev_login_enabled


@pytest.mark.parametrize(
    "name,value,said",
    [
        ("YETI_DEV_LOGIN", "true", "Invalid setting: YETI_DEV_LOGIN"),
        ("OIDC_ISSUER_URL", "", "Missing required setting: OIDC_ISSUER_URL"),
        ("OIDC_CLIENT_ID", "", "Missing required setting: OIDC_CLIENT_ID"),
        ("WEBAUTHN_RP_ID", "localhost", "Invalid setting: WEBAUTHN_RP_ID"),
        ("WEBAUTHN_ORIGIN", "http://localhost:3000", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("WEBAUTHN_ORIGIN", "http://127.0.0.1:3000", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("WEBAUTHN_ORIGIN", "http://yeti.example", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("WEBAUTHN_ORIGIN", "https://[::1]", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("WEBAUTHN_ORIGIN", "https://0.0.0.0", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("WEBAUTHN_ORIGIN", "https://elsewhere.example", "Invalid setting: WEBAUTHN_ORIGIN"),
        ("OIDC_ISSUER_URL", "http://auth.example/o/yeti/", "Invalid setting: OIDC_ISSUER_URL"),
        ("OIDC_CLIENT_ID", "  ", "Missing required setting: OIDC_CLIENT_ID"),
        ("YETI_TRUSTED_PROXY", "", "Missing required setting: YETI_TRUSTED_PROXY"),
        ("YETI_WEB_URL", "", "Missing required setting: YETI_WEB_URL"),
        ("YETI_TUNNEL_ADDRESS", "", "Missing required setting: YETI_TUNNEL_ADDRESS"),
        ("YETI_BOX_CALLERS", "", "Missing required setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", " , ", "Missing required setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "172.20.0.7,172.20.0.5", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "172.20.0.9", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "::ffff:172.20.0.5", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "100.100.1.1", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "fd7a:115c:a1e0::9", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "yeti-discord", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_BOX_CALLERS", "172.20.0.0/24", "Invalid setting: YETI_BOX_CALLERS"),
        ("YETI_TRUSTED_PROXY", "caddy", "Invalid setting: YETI_TRUSTED_PROXY"),
        ("YETI_TRUSTED_PROXY", "172.20.0.0/16", "Invalid setting: YETI_TRUSTED_PROXY"),
    ],
)
def test_each_bad_setting_stops_start_up_and_is_named(monkeypatch, name, value, said):
    with pytest.raises(SystemExit) as stopped:
        start(monkeypatch, **{name: value})
    assert str(stopped.value).startswith(said)


def test_production_will_not_run_as_root(monkeypatch):
    monkeypatch.setattr("os.geteuid", lambda: 0)
    with pytest.raises(SystemExit, match="must not run as root"):
        start(monkeypatch)


@pytest.mark.parametrize("name", ["WEBAUTHN_RP_ID", "WEBAUTHN_ORIGIN"])
def test_webauthn_left_at_its_default_is_refused(monkeypatch, name):
    for key, value in GOOD.items():
        if key != name:
            monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit) as stopped:
        load_settings(env_file=None)
    assert name in str(stopped.value)


def test_no_owner_and_no_owner_email_stops_start_up(make_settings, monkeypatch):
    client, _, _ = boot(
        make_settings,
        monkeypatch,
        yeti_env="production",
        yeti_dev_login=False,
        yeti_owner_email=None,
    )
    with pytest.raises(Exception, match="YETI_OWNER_EMAIL"), client:
        pass


def test_a_blank_owner_email_is_no_owner_email(make_settings, monkeypatch):
    client, _, _ = boot(
        make_settings,
        monkeypatch,
        yeti_env="production",
        yeti_dev_login=False,
        yeti_owner_email="   ",
    )
    with pytest.raises(Exception, match="YETI_OWNER_EMAIL"), client:
        pass


ROLES_THERE = {"yeti-fast", "yeti-private", "yeti-embed", "yeti-stt", "yeti-tts"}


def production(make_settings, monkeypatch, served):
    class Gateway(Models):
        async def served(self):
            if isinstance(served, Exception):
                raise served
            return served

    monkeypatch.setattr("yeti.startup.PAUSE", 0)
    client, *_ = boot(
        make_settings,
        monkeypatch,
        models=Gateway(None),
        yeti_env="production",
        yeti_dev_login=False,
    )
    return client


def test_production_starts_when_the_gateway_lists_every_role(make_settings, monkeypatch):
    with production(make_settings, monkeypatch, ROLES_THERE):
        pass


@pytest.mark.parametrize("role", ["yeti-fast", "yeti-private", "yeti-embed"])
def test_a_missing_role_stops_start_up_and_is_named(make_settings, monkeypatch, role):
    client = production(make_settings, monkeypatch, ROLES_THERE - {role})
    with pytest.raises(Exception, match=f"LiteLLM does not list {role}"), client:
        pass


@pytest.mark.parametrize("role", ["yeti-stt", "yeti-tts"])
def test_a_missing_speech_role_only_warns(make_settings, monkeypatch, caplog, role):
    with production(make_settings, monkeypatch, ROLES_THERE - {role}):
        pass
    assert f"Voice is off: LiteLLM does not list {role}" in caplog.text


def test_a_gateway_that_cannot_be_reached_is_said_as_that(make_settings, monkeypatch):
    client = production(make_settings, monkeypatch, ConnectionError("refused"))
    with pytest.raises(Exception, match="LITELLM_BASE_URL") as stopped, client:
        pass
    assert "yeti-private" not in str(stopped.value)


def test_no_gateway_key_stops_start_up(make_settings, monkeypatch):
    client = production(make_settings, monkeypatch, ROLES_THERE)

    async def keyless(app):
        app.state.registry, app.state.chat.models = None, None

    monkeypatch.setattr("yeti.main.refresh", keyless)
    with pytest.raises(Exception, match="litellm"), client:
        pass


def test_a_role_the_code_calls_is_one_it_checks_for():
    """A new use of `yeti-deep` or the like must be added to the start-up check."""
    code = Path(__file__).parents[1] / "yeti"
    skipped = {"models.py", "settings.py"}
    used = {
        name
        for file in code.rglob("*.py")
        if file.name not in skipped and "evals" not in file.parts
        for name in re.findall(r"\b(DEEP|CODER|WRITER|VISION)\b", file.read_text())
    }
    assert used == set()
