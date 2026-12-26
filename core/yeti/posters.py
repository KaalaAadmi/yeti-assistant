"""Media posters, fetched by core so no app loads a picture from wherever a result says.

The address is outside content: `https` on a listed host, checked and pinned like a web page at
every redirect, and only a small raster picture comes back."""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable, Iterable
from urllib.parse import urljoin, urlsplit

import httpx2

from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.web import (
    REDIRECTS,
    USER_AGENT,
    Resolver,
    normalize_host,
    pinned_client,
    resolve_public,
    system_resolver,
)

log = logging.getLogger("yeti.posters")

MAX_BYTES = 4 * 1024 * 1024
KEPT_BYTES = 32 * 1024 * 1024  # pictures held in memory: a few searches' worth
DEADLINE = 10
TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")  # no SVG: it can carry script
NO_POSTER = "That poster can't be shown."


class Posters:
    def __init__(
        self,
        hosts: Iterable[str],
        *,
        open_for: Callable[[str], httpx2.AsyncClient] = pinned_client,
        resolver: Resolver = system_resolver,
        blocked_domains: Iterable[str] = (),
    ):
        self._hosts = {normalize_host(h) for h in hosts}
        self._open_for = open_for
        self._resolver = resolver
        self._blocked = tuple(blocked_domains)
        self._kept: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    async def get(self, url: str) -> tuple[bytes, str]:
        """(picture, content type). Raises Refused, or ConnectorError when the host fails."""
        if found := self._kept.get(url):
            self._kept.move_to_end(url)
            return found
        try:
            async with asyncio.timeout(DEADLINE):
                found = await self._fetch(url)
        except TimeoutError:
            raise ConnectorError("The poster took too long.") from None
        except (ValueError, httpx2.InvalidURL):  # an address or a port that doesn't parse
            raise Refused(NO_POSTER) from None
        except httpx2.HTTPError as err:
            raise ConnectorError(f"The poster couldn't be fetched: {type(err).__name__}") from None
        self._kept[url] = found
        while sum(len(body) for body, _ in self._kept.values()) > KEPT_BYTES:
            self._kept.popitem(last=False)
        return found

    async def _fetch(self, url: str) -> tuple[bytes, str]:
        for _ in range(3):
            parsed = urlsplit(url)
            host = normalize_host(parsed.hostname or "")
            if parsed.scheme != "https" or parsed.port not in (None, 443) or "@" in parsed.netloc:
                raise Refused(NO_POSTER)
            if host not in self._hosts:
                log.warning("Poster refused: %s is not in POSTER_HOSTS", host[:100])
                raise Refused(NO_POSTER)
            ips = await resolve_public(host, 443, self._resolver, self._blocked)
            async with (
                self._open_for(ips[0]) as client,
                client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as resp,
            ):
                if resp.status_code in REDIRECTS:
                    url = urljoin(url, resp.headers.get("location", ""))
                    continue
                kind = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if resp.status_code != 200 or kind not in TYPES:
                    raise Refused(NO_POSTER)
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise Refused(NO_POSTER)
                return bytes(body), kind
        raise Refused(NO_POSTER)
