"""Turn a resolved mode into an implementation. The only place that picks fake or live."""

from yeti.connectors.email import Email, EmailStore, FakeTransport, SmtpTransport
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.registry import Mode, Registry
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
