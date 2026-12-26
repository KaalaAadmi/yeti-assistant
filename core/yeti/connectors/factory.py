"""Turn a resolved mode into an implementation. The only place that picks fake or live."""

import httpx2

from yeti.clock import system_clock
from yeti.connectors.base import Risk
from yeti.connectors.email import Email, EmailStore, FakeTransport, SmtpTransport
from yeti.connectors.events import FakeCalendar
from yeti.connectors.fake_sherpa import FakeSherpa
from yeti.connectors.fake_wardrobe import FakeWardrobe, png
from yeti.connectors.fake_web import FakeWeb
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.news import News, fake_news
from yeti.connectors.registry import Mode, Registry
from yeti.connectors.sherpa import Sherpa
from yeti.connectors.tfi import Tfi, fake_tfi, live_getter
from yeti.connectors.wardrobe import Engine
from yeti.connectors.weather import Weather, fake_weather
from yeti.connectors.web import DEFAULT_BLOCKED_DOMAINS, Web
from yeti.credentials import Credentials
from yeti.posters import Posters
from yeti.settings import Settings


def home_assistant(
    registry: Registry, creds: Credentials, delay_ms: int = 0, room_store=None, house=None
) -> HomeAssistant | None:
    """None when the connector is off: its tools are not offered at all."""
    match registry.mode("home-assistant"):
        case Mode.FAKE:
            return HomeAssistant.make_fake(delay_ms, room_store=room_store, house=house)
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


def fake_posters() -> Posters:
    """The fake Sherpa's pictures, made here: nothing leaves the machine."""
    picture = png(100, 150, [(0, 0, 100, 150, (70, 70, 90, 255))])
    serve = httpx2.MockTransport(
        lambda request: httpx2.Response(200, headers={"content-type": "image/png"}, content=picture)
    )
    return Posters(
        ("image.example",),
        open_for=lambda ip: httpx2.AsyncClient(transport=serve),
        resolver=_fake_public_dns,
    )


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


def wardrobe(
    registry: Registry, creds: Credentials, fake: FakeWardrobe | None = None
) -> Engine | None:
    match registry.mode("wardrobe"):
        case Mode.FAKE:
            house = fake or FakeWardrobe()
            return Engine(
                lambda: httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=house.asgi), base_url="http://engine.fake"
                ),
                fake=True,
            )
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            item = creds.get("wardrobe")
            if item is None:
                return None
            return Engine.live(item, can_write=registry.offers("wardrobe", Risk.WRITE))
        case _:
            return None


def weather(registry: Registry, settings: Settings, clock=None) -> Weather | None:
    clock = clock or system_clock
    match registry.mode("weather"):
        case Mode.FAKE:
            return fake_weather(clock, lat=settings.home_lat, lon=settings.home_lon)
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            return Weather(
                lambda: httpx2.AsyncClient(trust_env=False, timeout=15),
                forecast_url=settings.met_eireann_forecast_url or "",
                warnings_url=settings.met_eireann_warnings_url,
                lat=settings.home_lat,
                lon=settings.home_lon,
                clock=clock,
            )
        case _:
            return None


def news(registry: Registry, creds: Credentials, fake: News | None = None) -> News | None:
    """Live only at home, where the `miniflux` item exists."""
    match registry.mode("miniflux"):
        case Mode.FAKE:
            return fake or fake_news()
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            item = creds.get("miniflux")
            return News.live(item.base_url or "", item.secret) if item else None
        case _:
            return None


def calendar(fake: FakeCalendar | None = None) -> FakeCalendar:
    """The household's shared calendar. Google arrives in session 2; until then it is the fake."""
    return fake or FakeCalendar()


async def tfi(registry: Registry, creds: Credentials, settings: Settings, table, day, clock=None):
    """Bus and Luas times. Live needs the `tfi` item (its secret is the API key) and a timetable
    store. A fake has its own tiny timetable for `day` and a live feed that tests can bend."""
    clock = clock or system_clock
    match registry.mode("tfi"):
        case Mode.FAKE:
            return (await fake_tfi(day, clock))[0]
        case Mode.LIVE | Mode.LIVE_READ_ONLY:
            item = creds.get("tfi")
            if item is None or table is None:
                return None
            return Tfi(table, live_getter(settings.tfi_realtime_url, item.secret), clock=clock)
        case _:
            return None
