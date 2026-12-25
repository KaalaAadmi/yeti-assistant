"""Web research: SearXNG search and an SSRF-safe page fetcher.

Fetch boundary, in order, for every hop (the first URL and each redirect):
- Only http and https. The host is lowercased, the trailing dot is dropped, and legacy IPv4
  spellings (`2130706433`, `0x7f.1`, `127.1`) are normalised before any check.
- Names under `WEB_FETCH_BLOCKED_DOMAINS` (default arnavbhattacharya.com) and the bare internal
  names (localhost, homelab, host.docker.internal) are refused.
- One rule for addresses: `is_public` allows only `is_global` and not multicast, after unwrapping
  IPv4 hidden in IPv6 (::ffff:0:0/96, NAT64 64:ff9b::/96, 6to4 2002::/16). Every answer must pass.
- The name is resolved once. The connection is then pinned to the first checked address by a
  network backend, so a second DNS answer cannot redirect it. The URL keeps the real host name,
  so TLS still sends it as SNI and verifies the certificate against it.
- The client ignores proxy and netrc environment settings, is new for every hop (no shared
  cookies), and sends no auth headers.
- One 10 second deadline covers every hop. At most 5 redirects. The 2 MB cap counts decoded bytes.
- HTML and plain text only. The text is fenced, and attribute values are html-escaped.
"""

# ruff: noqa: ASYNC109  (httpcore2 fixes the `timeout` name on backend methods)
import asyncio
import html
import ipaddress
import logging
import re
import socket
from collections.abc import Awaitable, Callable, Iterable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpcore2
import httpx2

from yeti.connectors.base import ConnectorError, Refused, ToolResult

log = logging.getLogger(__name__)

MAX_PAGE_BYTES = 2 * 1024 * 1024  # 2 MB, counted after decompression
PAGE_DEADLINE_SECONDS = 10.0  # one deadline for the whole fetch, redirects included
MAX_REDIRECTS = 5
MAX_EXTRACTED_CHARS = 8000
USER_AGENT = "YETI/1.0 (+https://github.com/KaalaAadmi/yeti)"
REDIRECTS = (301, 302, 303, 307, 308)

DEFAULT_BLOCKED_DOMAINS = ("arnavbhattacharya.com",)
INTERNAL_NAMES = ("localhost", "homelab", "host.docker.internal")

ALLOWED_CONTENT_TYPES = (
    "text/html",
    "text/plain",
    "application/xhtml+xml",
    "text/markdown",
    "text/xml",
    "application/xml",
)

Resolver = Callable[[str, int], Awaitable[list[str]]]
_LEGACY_IPV4 = re.compile(r"^(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+)){0,3}$", re.IGNORECASE)


def normalize_host(host: str) -> str:
    """Lowercase, drop the trailing dot, and turn legacy IPv4 spellings into dotted quads."""
    host = host.strip().lower().rstrip(".")
    if _LEGACY_IPV4.match(host):
        try:
            return socket.inet_ntoa(socket.inet_aton(host))
        except OSError:
            return host
    return host


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped:
        return ip.ipv4_mapped
    if ip in ipaddress.ip_network("64:ff9b::/96"):
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    if ip in ipaddress.ip_network("2002::/16"):
        return ipaddress.IPv4Address((int(ip) >> 80) & 0xFFFFFFFF)
    return None


def is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """The one address rule: global, not multicast, after unwrapping IPv4 hidden in IPv6."""
    if isinstance(ip, ipaddress.IPv6Address):
        inner = _embedded_ipv4(ip)
        if inner is not None:
            return is_public(inner)
    return ip.is_global and not ip.is_multicast


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


async def resolve_public(
    host: str, port: int, resolver: Resolver = system_resolver, blocked_domains: Iterable[str] = ()
) -> list[str]:
    """Checked addresses for a host. Raises Refused unless every address is public."""
    name = normalize_host(host)
    if not name:
        raise Refused("Host cannot be empty.")
    if name in INTERNAL_NAMES or any(
        name == d or name.endswith("." + d) for d in (b.lower().strip(".") for b in blocked_domains)
    ):
        raise Refused(f"Refused to fetch internal host: {host}")
    try:
        ipaddress.ip_address(name)
        answers = [name]
    except ValueError:
        try:
            answers = await resolver(name, port)
        except OSError as err:
            raise Refused(f"Could not resolve host {host}: {err}") from err
    if not answers:
        raise Refused(f"Host {host} resolved to no addresses.")
    for answer in answers:
        try:
            ip = ipaddress.ip_address(answer)
        except ValueError as err:
            raise Refused(f"Invalid resolved IP address: {answer}") from err
        if not is_public(ip):
            raise Refused(f"Host {host} is not a public address: {answer}")
    return answers


class PinnedBackend(httpcore2.AsyncNetworkBackend):
    """Connects to one already-checked IP whatever host the pool asks for.

    The pool still gets the real host name from the URL, so TLS SNI and certificate
    verification use the name and never the IP.
    """

    def __init__(self, ip: str, inner: httpcore2.AsyncNetworkBackend | None = None):
        self._ip = ip
        self._inner = inner or httpcore2.AnyIOBackend()

    # The parameter names below are httpcore2's backend signature.
    async def connect_tcp(
        self,
        host,
        port,
        timeout=None,
        local_address=None,
        socket_options=None,  # noqa: ASYNC109
    ):
        return await self._inner.connect_tcp(self._ip, port, timeout, local_address, socket_options)

    async def connect_unix_socket(
        self,
        path,
        timeout=None,
        socket_options=None,  # noqa: ASYNC109
    ):
        raise Refused("Unix sockets are not allowed.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class PinnedTransport(httpx2.AsyncHTTPTransport):
    def __init__(self, ip: str, backend: httpcore2.AsyncNetworkBackend | None = None):
        super().__init__(trust_env=False)
        # httpx2 does not expose the network backend, so swap in a pool that has one.
        self._pool = httpcore2.AsyncConnectionPool(
            ssl_context=httpx2.create_ssl_context(trust_env=False),  # verifies certs and host names
            network_backend=PinnedBackend(ip, backend),
        )


def pinned_client(
    ip: str, backend: httpcore2.AsyncNetworkBackend | None = None
) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=PinnedTransport(ip, backend), trust_env=False)


def escape_fence(text: str) -> str:
    """Escape '<' so untrusted web text cannot break out of XML-like tags."""
    return text.replace("<", "&lt;")


_URL = re.compile(r"https?://[^\s<>\"'\]\[]+", re.IGNORECASE)
LINK_REMOVED = "[link removed]"


def _clean_url(url: str) -> str:
    return url.rstrip(".,;:!?)*_").rstrip("/").lower()


def urls_in(text: str) -> set[str]:
    """Every http(s) address in some text, normalised for comparing. Tool text is unescaped first,
    because the fence escapes attribute values."""
    return {_clean_url(u) for u in _URL.findall(html.unescape(text))}


def typed_links(text: str) -> set[str]:
    """The addresses exactly as written, without the punctuation that ends a sentence: for where
    the address is used, not only compared."""
    return {u.rstrip(".,;:!?)") for u in _URL.findall(text)}


def strip_links(text: str, allowed: set[str]) -> str:
    """Replaces each address not in `allowed`. Run on a turn's answer after it used the web."""

    def check(match: re.Match) -> str:
        return match.group(0) if _clean_url(match.group(0)) in allowed else LINK_REMOVED

    return _URL.sub(check, text)


def attr(text: str) -> str:
    """Escape a value placed inside a fence attribute."""
    return html.escape(text, quote=True)


BLOCK_TAGS = ("p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "article")


class HTMLTextExtractor(HTMLParser):
    """Simple, dependency-free HTML-to-text extractor that drops scripts, styles, and chrome."""

    SKIP_TAGS = frozenset(
        [
            "script",
            "style",
            "nav",
            "header",
            "footer",
            "aside",
            "noscript",
            "svg",
            "form",
            "template",
            "iframe",
        ]
    )

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._pieces: list[str] = []
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        tag_lower = tag.lower()
        if tag_lower in self.SKIP_TAGS:
            self._skip_depth += 1
        elif tag_lower == "title":
            self._in_title = True
        elif tag_lower in BLOCK_TAGS:
            self._pieces.append("\n")

    def handle_endtag(self, tag: str):
        tag_lower = tag.lower()
        if tag_lower in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag_lower == "title":
            self._in_title = False
        elif tag_lower in BLOCK_TAGS:
            self._pieces.append("\n")

    def handle_data(self, data: str):
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title += data
        else:
            self._pieces.append(data)

    def get_text(self) -> str:
        raw = "".join(self._pieces)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        compact = "\n".join(line for line in lines if line)
        # Collapse multiple newlines
        return re.sub(r"\n{3,}", "\n\n", compact).strip()


class Web:
    """SearXNG search client and secure web page fetcher."""

    def __init__(
        self,
        open_http: Any,
        searxng_url: str | None = None,
        fake: bool = False,
        resolver: Resolver = system_resolver,
        blocked_domains: Iterable[str] = DEFAULT_BLOCKED_DOMAINS,
        backend: httpcore2.AsyncNetworkBackend | None = None,
    ):
        self._open_http = open_http
        self.searxng_url = searxng_url
        self.fake = fake
        self._resolver = resolver
        self._blocked = tuple(blocked_domains)
        self._backend = backend

    def _fetch_client(self, ip: str) -> httpx2.AsyncClient:
        """Fake mode talks to the in-process fake. Live mode is pinned to the checked address."""
        return self._open_http() if self.fake else pinned_client(ip, self._backend)

    async def search(self, query: str, limit: int = 5) -> ToolResult:
        """Search the web via SearXNG."""
        clean_q = query.strip()
        if not clean_q:
            return ToolResult(text="Search query cannot be empty.", fake=self.fake)

        if not self.searxng_url and not self.fake:
            raise ConnectorError("SearXNG URL is not configured.")

        base = self.searxng_url or "http://searxng.fake"
        url = f"{base.rstrip('/')}/search"
        params = {"q": clean_q, "format": "json", "categories": "general"}

        try:
            async with self._open_http() as client:
                resp = await client.get(url, params=params, timeout=10.0)
                if resp.status_code != 200:
                    log.warning(
                        "SearXNG search failed status %d: %s",
                        resp.status_code,
                        resp.text[:100],
                    )
                    raise ConnectorError(f"Search engine returned HTTP {resp.status_code}")
                data = resp.json()
        except httpx2.TimeoutException as err:
            raise ConnectorError("Search request timed out.") from err
        except httpx2.HTTPError as err:
            raise ConnectorError(f"Search request failed: {err}") from err
        except Exception as err:
            if isinstance(err, ConnectorError):
                raise
            raise ConnectorError(f"Search failed: {err}") from err

        results = data.get("results", [])[:limit]
        if not results:
            msg = f'<search_results query="{attr(clean_q)}">\nNo results found.\n</search_results>'
            return ToolResult(text=msg, fake=self.fake)

        lines = [f'<search_results query="{attr(clean_q)}">']
        for r in results:
            title = attr(str(r.get("title", "Untitled")).strip())
            r_url = attr(str(r.get("url", "")).strip())
            snippet = escape_fence(str(r.get("content", "")).strip())
            date_str = str(r.get("publishedDate", "")).strip()
            date_attr = f' date="{attr(date_str)}"' if date_str else ""
            lines.append(
                f'  <result title="{title}" url="{r_url}"{date_attr}>\n    {snippet}\n  </result>'
            )
        lines.append("</search_results>")
        found = tuple(
            (str(r.get("title") or "").strip(), str(r.get("url") or "").strip()) for r in results
        )

        return ToolResult(text="\n".join(lines), fake=self.fake, sources=found)

    async def fetch(self, url: str) -> ToolResult:
        """Fetch and extract readable text from a public page. One deadline covers every hop."""
        try:
            async with asyncio.timeout(PAGE_DEADLINE_SECONDS):
                return await self._fetch(url.strip())
        except TimeoutError as err:
            raise Refused("Page fetch timed out after 10 seconds.") from err

    async def _hop(self, url: str, ip: str) -> tuple[httpx2.Response, bytes]:
        """One request. Redirects come back unread. Other bodies are read up to the decoded cap."""
        try:
            async with self._fetch_client(ip) as client:
                req = client.build_request("GET", url, headers={"User-Agent": USER_AGENT})
                resp = await client.send(req, stream=True, follow_redirects=False)
                try:
                    if resp.status_code in REDIRECTS:
                        return resp, b""
                    if resp.status_code != 200:
                        raise Refused(f"Page returned HTTP {resp.status_code}")
                    kind = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind and not kind.startswith(ALLOWED_CONTENT_TYPES):
                        raise Refused(f"Unsupported content type '{kind}': HTML and text only.")
                    length = resp.headers.get("content-length", "")
                    if length.isdigit() and int(length) > MAX_PAGE_BYTES:
                        raise Refused(f"Page size ({length} bytes) exceeds 2 MB limit.")
                    body = bytearray()
                    async for chunk in resp.aiter_bytes():  # decoded, so a gzip bomb counts
                        body += chunk
                        if len(body) > MAX_PAGE_BYTES:
                            raise Refused("Page size exceeds 2 MB limit.")
                    return resp, bytes(body)
                finally:
                    await resp.aclose()
        except httpx2.TimeoutException as err:
            raise Refused("Page fetch timed out after 10 seconds.") from err
        except httpx2.HTTPError as err:
            raise ConnectorError(f"Page fetch failed: {err}") from err

    async def _fetch(self, url: str) -> ToolResult:
        current_url = url
        for _ in range(MAX_REDIRECTS + 1):
            parsed = urlparse(current_url)
            scheme = parsed.scheme.lower()
            if scheme not in ("http", "https"):
                raise Refused(f"Only http and https URLs are allowed, not '{scheme}'")
            if not parsed.hostname:
                raise Refused(f"Invalid URL (no hostname): {current_url}")
            port = parsed.port or (443 if scheme == "https" else 80)

            # Resolve once, check every answer, and connect to the first. Nothing resolves again.
            ips = await resolve_public(parsed.hostname, port, self._resolver, self._blocked)
            resp, body = await self._hop(current_url, ips[0])
            if resp.status_code not in REDIRECTS:
                break
            location = resp.headers.get("location")
            if not location:
                raise Refused("Redirect missing Location header.")
            current_url = urljoin(current_url, location)
        else:
            raise Refused("Too many redirects.")

        main_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        encoding = resp.encoding or "utf-8"
        try:
            body_text = body.decode(encoding, errors="replace")
        except LookupError:
            body_text = body.decode("utf-8", errors="replace")

        if "html" in main_type:
            extractor = HTMLTextExtractor()
            extractor.feed(body_text)
            title = extractor.title.strip() or parsed.netloc
            text = extractor.get_text()
        else:
            title = parsed.netloc
            text = body_text.strip()

        if len(text) > MAX_EXTRACTED_CHARS:
            text = text[:MAX_EXTRACTED_CHARS] + "\n... [truncated]"

        output = (
            f'<web_page url="{attr(current_url)}" title="{attr(title)}">\n'
            f"{escape_fence(text)}\n</web_page>"
        )
        return ToolResult(text=output, fake=self.fake, sources=((title, current_url),))
