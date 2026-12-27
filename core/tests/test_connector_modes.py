import pytest

from tests.conftest import FakeBw, MemoryCache, login_item
from yeti.connectors.base import Risk
from yeti.connectors.registry import CATALOGUE, Mode, build_registry, resolve
from yeti.credentials import ITEM_NAMES, Credentials

ITEMS = [
    login_item("sherpa", "t" * 20, uris=["http://homelab:8320"]),
    login_item("kan", "t" * 20, uris=["http://homelab:3005"]),
    login_item("home-assistant", "t" * 20, uris=["http://homelab:8123/api/mcp/assist"]),
    login_item("email", "t" * 20, username="y@yahoo.com", uris=["smtps://smtp.mail.yahoo.com:465"]),
]


async def loaded(make_settings, **settings):
    s = make_settings(**settings)
    creds = Credentials(s, MemoryCache(), run=FakeBw(ITEMS))
    await creds.load()
    return s, creds


async def reachable(url):
    return True


async def mode_of(name, make_settings, probe=reachable, **settings):
    s, creds = await loaded(make_settings, **settings)
    return (await build_registry(s, creds, probe)).mode(name)


async def test_listed_with_a_credential_is_live_read_only(make_settings):
    assert await mode_of("sherpa", make_settings, connectors_live=["sherpa"]) is Mode.LIVE_READ_ONLY


async def test_unlisted_is_fake_even_with_a_credential(make_settings):
    assert await mode_of("kan", make_settings, connectors_live=["sherpa"]) is Mode.FAKE


async def test_listed_without_a_credential_is_fake_in_development(make_settings):
    assert await mode_of("mealie", make_settings, connectors_live=["mealie"]) is Mode.FAKE


async def test_searxng_and_weather_need_only_a_url(make_settings):
    live = ["searxng", "weather"]
    kw = dict(
        connectors_live=live, searxng_url="http://homelab:8089", met_eireann_forecast_url=None
    )
    assert await mode_of("searxng", make_settings, **kw) is Mode.LIVE_READ_ONLY
    assert await mode_of("weather", make_settings, **kw) is Mode.FAKE


async def test_scrutiny_and_prometheus_are_always_fake_from_the_mac(make_settings):
    live = ["scrutiny", "prometheus"]
    assert await mode_of("scrutiny", make_settings, connectors_live=live) is Mode.FAKE
    assert await mode_of("prometheus", make_settings, connectors_live=live) is Mode.FAKE


async def test_home_assistant_and_email_are_live_with_writes(make_settings):
    kw = dict(connectors_live=["home-assistant", "email"], dev_email_to="me@example.com")
    assert await mode_of("home-assistant", make_settings, **kw) is Mode.LIVE
    assert await mode_of("email", make_settings, **kw) is Mode.LIVE


async def test_sherpa_takes_live_requests_only_when_media_live_requests_is_set(make_settings):
    live = {"connectors_live": ["sherpa"]}
    assert await mode_of("sherpa", make_settings, **live, media_live_requests=True) is Mode.LIVE
    assert await mode_of("sherpa", make_settings, **live) is Mode.LIVE_READ_ONLY


async def test_production_sherpa_is_live_and_ignores_the_setting(make_settings):
    s = make_settings(yeti_env="production", media_live_requests=True)
    assert s.media_live_requests is False and s.ignored_in_production == ["MEDIA_LIVE_REQUESTS"]
    assert await mode_of("sherpa", make_settings, yeti_env="production") is Mode.LIVE


async def test_email_without_dev_email_to_is_fake(make_settings):
    assert await mode_of("email", make_settings, connectors_live=["email"]) is Mode.FAKE


async def test_unreachable_live_connector_is_off(make_settings):
    async def down(url):
        return False

    mode = await mode_of("sherpa", make_settings, down, connectors_live=["sherpa"])
    assert mode is Mode.OFF_UNREACHABLE


async def test_production_with_a_credential_is_live_without_any_listing(make_settings):
    assert await mode_of("kan", make_settings, yeti_env="production") is Mode.LIVE


async def test_production_without_a_credential_is_off_and_never_fake(make_settings):
    s, creds = await loaded(make_settings, yeti_env="production")
    assert resolve(CATALOGUE["mealie"], s, creds) == (Mode.OFF_NO_CREDENTIAL, None)
    registry = await build_registry(s, creds, reachable)
    assert not any(st.mode is Mode.FAKE for st in registry.statuses.values())
    assert not registry.offers("mealie", Risk.READ)


async def test_production_ignores_connectors_live(make_settings):
    s, creds = await loaded(make_settings, yeti_env="production", connectors_live=["mealie"])
    assert resolve(CATALOGUE["mealie"], s, creds)[0] is Mode.OFF_NO_CREDENTIAL


@pytest.mark.parametrize(
    "risk,offered",
    [
        (Risk.READ, True),
        (Risk.WRITE, False),
        (Risk.SENSITIVE, False),
        (Risk.FORBIDDEN, False),
    ],
)
async def test_live_in_development_offers_no_write_tools(make_settings, risk, offered):
    s, creds = await loaded(make_settings, connectors_live=["sherpa", "kan"])
    registry = await build_registry(s, creds, reachable)
    assert registry.offers("sherpa", risk) is offered
    assert registry.offers("kan", risk) is offered


async def test_home_assistant_and_email_keep_their_write_and_sensitive_tools(make_settings):
    s, creds = await loaded(
        make_settings, connectors_live=["home-assistant", "email"], dev_email_to="me@example.com"
    )
    registry = await build_registry(s, creds, reachable)
    assert registry.offers("home-assistant", Risk.WRITE)
    assert registry.offers("email", Risk.SENSITIVE)
    assert not registry.offers("email", Risk.FORBIDDEN)


async def test_fake_connectors_offer_their_tools(make_settings):
    s, creds = await loaded(make_settings)
    assert (await build_registry(s, creds, reachable)).offers("kan", Risk.WRITE)


async def test_table_and_public_view_show_state_and_host_but_no_secret(make_settings):
    s, creds = await loaded(make_settings, connectors_live=["sherpa"])
    registry = await build_registry(s, creds, reachable)
    assert "live (read-only)" in registry.table() and "homelab" in registry.table()
    for text in (registry.table(), str(registry.public())):
        assert "t" * 20 not in text and "8320" not in text
    assert {"name": "sherpa", "state": "live (read-only)", "host": "homelab"} in registry.public()


async def test_production_takes_no_notice_of_connectors_live_and_every_one_is_live(make_settings):
    """A connector with what it needs is live in production, listed or not, and may write."""
    urls = dict(searxng_url="http://searxng:8080", met_eireann_forecast_url="http://met.ie/f")
    s = make_settings(yeti_env="production", connectors_live=["sherpa"], **urls)
    items = [
        login_item(spec.name, "t" * 20, username="u", uris=["http://inside:1"])
        for spec in CATALOGUE.values()
        if spec.needs == "item"
    ]
    creds = Credentials(s, MemoryCache(), run=FakeBw(items))
    await creds.load()
    registry = await build_registry(s, creds, reachable)
    modes = {n: registry.mode(n) for n in CATALOGUE}
    assert s.connectors_live == [] and set(modes.values()) == {Mode.LIVE}, modes


def test_every_connector_that_needs_an_item_has_a_name_the_vault_is_read_for():
    """Without one the item is dropped, and the connector can never go live."""
    needed = {name for name, spec in CATALOGUE.items() if spec.needs == "item"}
    assert needed - ITEM_NAMES == set()
