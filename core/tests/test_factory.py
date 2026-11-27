from tests.conftest import FakeBw, MemoryCache, login_item
from tests.test_email import MemoryStore
from yeti.connectors import factory
from yeti.connectors.email import FakeTransport, SmtpTransport
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials

ITEMS = [
    login_item("home-assistant", "t" * 20, uris=["http://homelab:8123/api/mcp/assist"]),
    login_item("email", "t" * 20, username="y@yahoo.com", uris=["smtps://smtp.mail.yahoo.com:465"]),
]


async def up(url):
    return True


async def build(make_settings, **kw):
    settings = make_settings(**kw)
    creds = Credentials(settings, MemoryCache(), run=FakeBw(ITEMS))
    await creds.load()
    return settings, creds, await build_registry(settings, creds, up)


async def test_unlisted_connectors_get_the_fakes(make_settings):
    settings, creds, registry = await build(make_settings)
    ha = factory.home_assistant(registry, creds)
    mail = factory.email(registry, creds, settings, MemoryStore())
    assert ha.fake and mail.fake and isinstance(mail._transport, FakeTransport)


async def test_listed_connectors_get_the_live_clients_and_email_is_redirected(make_settings):
    settings, creds, registry = await build(
        make_settings, connectors_live=["home-assistant", "email"], dev_email_to="me@example.com"
    )
    ha = factory.home_assistant(registry, creds)
    mail = factory.email(registry, creds, settings, MemoryStore())
    assert not ha.fake and not mail.fake
    assert isinstance(mail._transport, SmtpTransport) and mail._dev_to == "me@example.com"


async def test_production_never_builds_a_fake_and_off_means_nothing_is_built(make_settings):
    settings = make_settings(yeti_env="production")
    creds = Credentials(settings, MemoryCache(), run=FakeBw([]))
    await creds.load()
    registry = await build_registry(settings, creds, up)
    assert factory.home_assistant(registry, creds) is None
    assert factory.email(registry, creds, settings, MemoryStore()) is None


async def test_production_email_is_not_redirected(make_settings):
    settings, creds, registry = await build(
        make_settings, yeti_env="production", dev_email_to="me@example.com"
    )
    assert factory.email(registry, creds, settings, MemoryStore())._dev_to is None
