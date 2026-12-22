"""Which connectors are live, fake or off, and what the model may be offered.

Pure rules on top: `resolve()` decides one connector, `build_registry()` runs it for all of them
and probes the live ones. Nothing here assumes a host or port: base URLs come from the items.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from urllib.parse import urlparse

from yeti.connectors.base import Risk
from yeti.credentials import Credentials
from yeti.settings import Settings

log = logging.getLogger(__name__)


class Mode(StrEnum):
    LIVE = "live"
    LIVE_READ_ONLY = "live (read-only)"
    FAKE = "fake"
    OFF_NO_CREDENTIAL = "off (no credential)"
    OFF_UNREACHABLE = "off (unreachable)"


@dataclass(frozen=True)
class ConnectorSpec:
    name: str
    needs: Literal["item", "settings_url"]  # a Vaultwarden item, or a URL in `.env` (key-less ones)
    writes_when_live_in_dev: bool = (
        False  # the two exceptions to "live in development is read-only"
    )
    reachable_from_mac: bool = True  # Scrutiny and Prometheus have no port on the box


def _item(name: str, **kw: bool) -> ConnectorSpec:
    return ConnectorSpec(name, "item", **kw)


CATALOGUE: dict[str, ConnectorSpec] = {
    s.name: s
    for s in (
        _item("home-assistant", writes_when_live_in_dev=True),
        _item("email", writes_when_live_in_dev=True),
        _item("kan"),
        _item("mealie"),
        _item("jellyfin"),
        _item("music-assistant"),
        _item("miniflux"),
        _item("n8n"),
        _item("uptime-kuma"),
        _item("speedtest-tracker"),
        _item("sherpa"),
        _item("wardrobe"),
        _item("tfi"),
        _item("google-oauth"),
        _item("scrutiny", reachable_from_mac=False),
        _item("prometheus", reachable_from_mac=False),
        ConnectorSpec("searxng", "settings_url"),
        ConnectorSpec("weather", "settings_url"),
    )
}

_SETTINGS_URL = {"searxng": "searxng_url", "weather": "met_eireann_forecast_url"}

Probe = Callable[[str], Awaitable[bool]]


async def tcp_probe(url: str) -> bool:
    parts = urlparse(url)
    if not parts.hostname:
        return False
    port = parts.port or {"https": 443, "smtps": 465}.get(parts.scheme, 80)
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(parts.hostname, port), 3.0)
    except (OSError, TimeoutError):
        return False
    writer.close()
    return True


def base_url(spec: ConnectorSpec, settings: Settings, creds: Credentials) -> str | None:
    """What the connector needs to be live: its item's first URI, or the URL setting."""
    if spec.needs == "settings_url":
        return getattr(settings, _SETTINGS_URL[spec.name])
    item = creds.get(spec.name)
    return item.base_url if item else None


def resolve(spec: ConnectorSpec, settings: Settings, creds: Credentials) -> tuple[Mode, str | None]:
    """The mode before any reachability probe, and the base URL if it would be live."""
    url = base_url(spec, settings, creds)
    has_it = (creds.get(spec.name) is not None) if spec.needs == "item" else bool(url)
    if settings.is_dev:
        wanted_live = spec.name in settings.connectors_live and spec.reachable_from_mac
        if spec.name == "email":
            wanted_live = wanted_live and bool(
                settings.dev_email_to
            )  # no DEV_EMAIL_TO: email is fake
        if not (wanted_live and has_it):
            return Mode.FAKE, None
        writes = spec.writes_when_live_in_dev or (
            spec.name == "sherpa" and settings.media_live_requests
        )  # a live Sherpa takes real requests only when MEDIA_LIVE_REQUESTS says so
        return (Mode.LIVE if writes else Mode.LIVE_READ_ONLY), url
    return (Mode.LIVE, url) if has_it else (Mode.OFF_NO_CREDENTIAL, None)


@dataclass(frozen=True)
class ConnectorStatus:
    name: str
    mode: Mode
    host: str | None  # host only: no path, no userinfo, no secret


class Registry:
    def __init__(self, statuses: dict[str, ConnectorStatus]):
        self.statuses = statuses

    def mode(self, name: str) -> Mode:
        return self.statuses[name].mode

    def offers(self, name: str, risk: Risk) -> bool:
        """May the model be offered a tool of this risk on this connector?"""
        match self.mode(name):
            case Mode.OFF_NO_CREDENTIAL | Mode.OFF_UNREACHABLE:
                return False
            case Mode.LIVE_READ_ONLY:
                return risk is Risk.READ
            case _:
                return risk is not Risk.FORBIDDEN

    def table(self) -> str:
        width = max(len(n) for n in self.statuses)
        return "\n".join(
            f"{s.name:<{width}}  {s.mode.value:<20}  {s.host or '-'}"
            for s in self.statuses.values()
        )

    def public(self) -> list[dict[str, str | None]]:
        return [
            {"name": s.name, "state": s.mode.value, "host": s.host} for s in self.statuses.values()
        ]


async def build_registry(
    settings: Settings, creds: Credentials, probe: Probe = tcp_probe
) -> Registry:
    async def one(spec: ConnectorSpec) -> ConnectorStatus:
        mode, url = resolve(spec, settings, creds)
        if url and not await probe(url):
            return ConnectorStatus(spec.name, Mode.OFF_UNREACHABLE, urlparse(url).hostname)
        return ConnectorStatus(spec.name, mode, urlparse(url).hostname if url else None)

    statuses = await asyncio.gather(*(one(s) for s in CATALOGUE.values()))
    registry = Registry({s.name: s for s in statuses})
    log.info("Connectors:\n%s", registry.table())
    return registry
