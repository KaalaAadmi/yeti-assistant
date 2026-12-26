import asyncio
import logging

import pytest

from tests.conftest import (
    ALL_SECRETS,
    BW_CLIENTSECRET,
    HA_TOKEN,
    FakeBw,
    MemoryCache,
    login_item,
)
from yeti.credentials import (
    BW_DATA_DIR,
    Credentials,
    CredentialsUnavailable,
    mask,
    parse_items,
    run_bw,
)

ITEMS = [
    login_item(
        "home-assistant",
        HA_TOKEN,
        username="yeti",
        uris=["http://homelab:8123/api/mcp/assist", "http://second"],
    ),
    login_item(
        "email",
        "yahoo-app-password-xyz987654",
        username="yeti@yahoo.com",
        uris=["smtps://smtp.mail.yahoo.com:465"],
    ),
    login_item("sherpa", "sherpa-token-0123456789", uris=["http://homelab:8320"]),
    login_item("somebody-elses-bank", "never-read-this-0123456789"),
]


def test_item_name_maps_to_username_secret_and_first_uri():
    creds = {c.name: c for c in parse_items(ITEMS)}
    ha = creds["home-assistant"]
    assert (ha.username, ha.secret, ha.base_url) == (
        "yeti",
        HA_TOKEN,
        "http://homelab:8123/api/mcp/assist",
    )
    assert creds["sherpa"].username is None


def test_unknown_item_names_are_ignored():
    assert "somebody-elses-bank" not in {c.name for c in parse_items(ITEMS)}


async def test_collection_is_picked_by_name_and_items_come_from_it(make_settings):
    bw = FakeBw(ITEMS)
    creds = Credentials(make_settings(), MemoryCache(), run=bw)
    await creds.load()
    assert creds.names == ["email", "home-assistant", "sherpa"]
    assert ["list", "items", "--collectionid", "c-yeti"] in [c[0] for c in bw.calls]
    assert creds.source == "vaultwarden"


async def test_missing_collection_falls_back_instead_of_reading_another(make_settings):
    bw = FakeBw(ITEMS, collections=[{"id": "c-other", "name": "Other"}])
    creds = Credentials(make_settings(), MemoryCache(), run=bw)
    await creds.load()
    assert creds.names == [] and creds.source == "none"


async def test_cli_gets_its_own_data_folder_and_secrets_only_via_environment(make_settings):
    bw = FakeBw(ITEMS)
    await Credentials(make_settings(), MemoryCache(), run=bw).load()
    for args, env in bw.calls:
        assert env["BITWARDENCLI_APPDATA_DIR"] == str(BW_DATA_DIR)
        assert str(BW_DATA_DIR).endswith(".cache/yeti/bw")
        for arg in args:
            assert not any(secret in arg for secret in ALL_SECRETS)
    login_env = next(env for args, env in bw.calls if args[:1] == ["login"])
    assert login_env["BW_CLIENTSECRET"] == BW_CLIENTSECRET
    assert next(a for a, _ in bw.calls if a[:1] == ["unlock"]) == [
        "unlock",
        "--passwordenv",
        "BW_PASSWORD",
        "--raw",
    ]
    assert next(a for a, _ in bw.calls if a[:1] == ["login"]) == ["login", "--apikey"]


async def test_bw_never_reads_the_users_own_environment_secrets(make_settings, monkeypatch):
    monkeypatch.setenv("BW_SESSION", "arnavs-own-session")
    bw = FakeBw(ITEMS)
    await Credentials(make_settings(), MemoryCache(), run=bw).load()
    assert all(env.get("BW_SESSION") != "arnavs-own-session" for _, env in bw.calls)


async def test_cache_is_encrypted_and_used_when_the_cli_fails(make_settings):
    cache = MemoryCache()
    await Credentials(make_settings(), cache, run=FakeBw(ITEMS)).load()
    assert all(HA_TOKEN.encode() not in row.secret_enc for row in cache.rows)

    later = Credentials(make_settings(), cache, run=FakeBw(fail=True))
    await later.load()
    assert later.source == "cache"
    assert later.get("home-assistant").secret == HA_TOKEN


async def test_cache_from_another_secret_key_is_ignored(make_settings):
    cache = MemoryCache()
    await Credentials(make_settings(), cache, run=FakeBw(ITEMS)).load()
    other = Credentials(make_settings(yeti_secret_key="z" * 64), cache, run=FakeBw(fail=True))
    await other.load()
    assert other.names == [] and other.source == "none"


async def test_a_failed_refresh_keeps_what_is_already_loaded(make_settings):
    creds = Credentials(make_settings(), MemoryCache(), run=FakeBw(ITEMS))
    await creds.load()
    creds._run = FakeBw(fail=True)
    await creds.load()
    assert creds.get("sherpa") is not None and creds.source == "vaultwarden"


async def test_no_bw_settings_means_no_credentials_and_no_cli_call(make_settings):
    bw = FakeBw(ITEMS)
    creds = Credentials(make_settings(bw_server=None, bw_clientid=None), MemoryCache(), run=bw)
    await creds.load()
    assert creds.names == [] and bw.calls == []


async def test_no_secret_appears_in_any_log_record(make_settings, caplog):
    caplog.set_level(logging.DEBUG)
    cache = MemoryCache()
    creds = Credentials(make_settings(), cache, run=FakeBw(ITEMS))
    await creds.load()
    repr(creds.get("home-assistant")), str(creds.get("email"))
    failing = Credentials(make_settings(), cache, run=FakeBw(fail=True))
    await failing.load()
    assert caplog.records, "expected the failure warning"
    for record in caplog.records:
        text = record.getMessage() + (record.exc_text or "") + str(record.args)
        for secret in (*ALL_SECRETS, "SESSION-TOKEN-0123456789", "yahoo-app-password-xyz987654"):
            assert secret not in text


def test_secrets_print_masked():
    cred = parse_items(ITEMS)[0]
    assert HA_TOKEN not in repr(cred) and HA_TOKEN not in str(cred)
    assert mask("sk-abcdefghijklmnopa1b2") == "sk-…a1b2"
    assert mask("short") == "…"


@pytest.mark.parametrize("dev,expected", [(True, "sk-dev-key-0123456789"), (False, "item-key")])
async def test_litellm_key_is_env_in_development_and_the_item_elsewhere(
    make_settings, dev, expected
):
    from yeti.credentials import litellm_api_key

    settings = make_settings(yeti_env="development" if dev else "production")
    creds = Credentials(settings, MemoryCache(), run=FakeBw([login_item("litellm", "item-key")]))
    await creds.load()
    assert litellm_api_key(settings, creds) == expected


async def test_check_prints_masked_items_and_missing_names(make_settings, capsys):
    from yeti.credentials import check

    assert await check(make_settings(), run=FakeBw(ITEMS)) == 0
    out = capsys.readouterr().out
    assert "home-assistant" in out and "host=homelab" in out and "…" in out
    assert "Missing:" in out and "kan" in out and "sherpa," not in out
    for secret in (*ALL_SECRETS, "sherpa-token-0123456789", "SESSION-TOKEN-0123456789"):
        assert secret not in out
    assert "/api/mcp/assist" not in out  # host only, no path


async def test_check_reports_an_unreadable_vault_and_exits_nonzero(make_settings, capsys):
    from yeti.credentials import check

    assert await check(make_settings(), run=FakeBw(fail=True)) == 1
    assert "not readable" in capsys.readouterr().out


async def test_the_ca_file_reaches_bw_as_node_extra_ca_certs_and_tls_checks_stay_on(make_settings):
    with_ca = FakeBw(ITEMS)
    await Credentials(
        make_settings(bw_ca_cert="/tmp/rootCA.pem"), MemoryCache(), run=with_ca
    ).load()
    assert all(env["NODE_EXTRA_CA_CERTS"] == "/tmp/rootCA.pem" for _, env in with_ca.calls)
    without = FakeBw(ITEMS)
    await Credentials(make_settings(), MemoryCache(), run=without).load()
    for _, env in [*with_ca.calls, *without.calls]:
        assert "NODE_TLS_REJECT_UNAUTHORIZED" not in env
    assert all("NODE_EXTRA_CA_CERTS" not in env for _, env in without.calls)


async def test_a_bw_that_ends_as_it_times_out_is_still_only_a_timeout(monkeypatch):
    """Killing a process that has just exited raises; start-up must fall back to the cache, not die
    (found by the smoke run on a loaded machine)."""

    class Gone:
        async def communicate(self):
            await asyncio.sleep(1)

        def kill(self):
            raise ProcessLookupError

    async def spawn(*_args, **_kwargs):
        return Gone()

    monkeypatch.setattr("asyncio.create_subprocess_exec", spawn)
    monkeypatch.setattr("yeti.credentials.BW_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(CredentialsUnavailable, match="timed out"):
        await run_bw(["logout"], {})
