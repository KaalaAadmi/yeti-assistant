"""Turn a resolved mode into an implementation. The only place that picks fake or live."""

import httpx2

from yeti.connectors.base import Risk
from yeti.connectors.email import Email, EmailStore, FakeTransport, SmtpTransport
from yeti.connectors.fake_sherpa import FakeSherpa
from yeti.connectors.fake_web import FakeWeb
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.registry import Mode, Registry
from yeti.connectors.sherpa import Sherpa
from yeti.connectors.web import DEFAULT_BLOCKED_DOMAINS, Web
from yeti.credentials import Credentials
from yeti.settings import Settings


def home_assistant(
    registry: Registry, creds: Credentials, delay_ms: int = 0, room_store=None
) -> HomeAssistant | None:
    """None when the connector is off: its tools are not offered at all."""
    match registry.mode("home-assistant"):
        case Mode.FAKE:
            return HomeAssistant.make_fake(delay_ms, room_store=room_store)
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            return HomeAssistant.live(creds.get("home-assistant"), room_store=room_store)  # type: ignore[arg-type]
        case _:
            return None


def email(
    registry: Registry,
    creds: Credentials,
    settings: Settings,
    store: EmailStore,
    require_approval: bool = True,
) -> Email | None:
    match registry.mode("email"):
        case Mode.FAKE:
            return Email(
                FakeTransport(),
                store,
                require_approval=require_approval,
                fake=True,
                delay_ms=settings.fake_tool_delay_ms,
            )
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            return Email(
                SmtpTransport(creds.get("email")),  # type: ignore[arg-type]
                store,
                require_approval=require_approval,
                dev_redirect_to=settings.dev_email_to if settings.is_dev else None,
            )
        case _:
            return None


async def _fake_public_dns(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]  # fake mode never touches DNS


def _blocked(settings: Settings) -> tuple[str, ...]:
    return tuple(getattr(settings, "web_fetch_blocked_domains", DEFAULT_BLOCKED_DOMAINS))


def web(registry: Registry, settings: Settings, fake: FakeWeb | None = None) -> Web | None:
    match registry.mode("searxng"):
        case Mode.FAKE:
            fw = fake or FakeWeb()
            return Web(
                lambda: httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=fw.asgi),
                    base_url="http://searxng.fake",
                ),
                fake=True,
                resolver=_fake_public_dns,
                blocked_domains=_blocked(settings),
            )
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            return Web(
                lambda: httpx2.AsyncClient(trust_env=False),
                searxng_url=settings.searxng_url,
                fake=False,
                blocked_domains=_blocked(settings),
            )
        case _:
            return None


FAKE_SHERPA_TOKEN = "fake-sherpa-token"  # ponytail: the fake and its client share it, no vault


def sherpa(
    registry: Registry, creds: Credentials, settings: Settings, fake: FakeSherpa | None = None
) -> Sherpa | None:
    """`fake` is the app's one fake Sherpa, so a request survives until "my requests"."""
    owner = settings.discord_owner_id
    match registry.mode("sherpa"):
        case Mode.FAKE:
            house = fake or FakeSherpa(FAKE_SHERPA_TOKEN)
            return Sherpa(
                lambda: httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=house.asgi),
                    base_url="http://sherpa.fake",
                    headers={"Authorization": f"Bearer {house.token}"},
                ),
                fake=True,
                owner_discord_id=owner,
            )
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            return Sherpa.live(
                creds.get("sherpa"),  # type: ignore[arg-type]
                can_request=registry.offers("sherpa", Risk.WRITE),
                owner_discord_id=owner,
            )
        case _:
            return None
