"""Production refuses to start rather than run with sign-in half set up."""

import pytest

from tests.conftest import PRODUCTION, SECRET_KEY
from tests.memory import boot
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
        ("YETI_TRUSTED_PROXY", "caddy", "Invalid setting: YETI_TRUSTED_PROXY"),
        ("YETI_TRUSTED_PROXY", "172.20.0.0/16", "Invalid setting: YETI_TRUSTED_PROXY"),
    ],
)
def test_each_bad_setting_stops_start_up_and_is_named(monkeypatch, name, value, said):
    with pytest.raises(SystemExit) as stopped:
        start(monkeypatch, **{name: value})
    assert str(stopped.value).startswith(said)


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
