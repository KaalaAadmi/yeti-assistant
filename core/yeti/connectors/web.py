"""Web research: SearXNG search and SSRF-safe page fetcher.

Searches go through SearXNG JSON API. Fetches are secured at the network boundary:
- Only http and https
- IP resolution check: blocked loopback, RFC1918 private, link-local, multicast,
  Carrier-Grade NAT (100.64.0.0/10), cloud metadata, and IPv6 equivalents
- Blocked homelab hostnames (*.home.arnavbhattacharya.com, homelab, host.docker.internal, localhost)
- Redirection validation: every redirect target is validated against the same IP/host checks
- 10-second timeout and 2 MB response size cap
- HTML/plain-text content-type verification
- HTML readable text extraction
- Content is fenced and `<` escaped so pages cannot close fences or inject instructions
"""

import asyncio
import ipaddress
import logging
import re
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx2

from yeti.connectors.base import ConnectorError, Refused, ToolResult

log = logging.getLogger(__name__)

MAX_PAGE_BYTES = 2 * 1024 * 1024  # 2 MB limit
PAGE_TIMEOUT_SECONDS = 10.0
MAX_REDIRECTS = 5
MAX_EXTRACTED_CHARS = 8000

# Forbidden hostnames and suffixes
BLOCKED_HOST_SUFFIXES = (
    ".home.arnavbhattacharya.com",
    "home.arnavbhattacharya.com",
    "homelab",
    "host.docker.internal",
    "localhost",
)

# Private/special networks to block
BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),  # Carrier-grade NAT / Tailscale
    ipaddress.ip_network("127.0.0.0/8"),  # Loopback
    ipaddress.ip_network("169.254.0.0/16"),  # Link-local / Cloud metadata (169.254.169.254)
    ipaddress.ip_network("172.16.0.0/12"),  # Private
    ipaddress.ip_network("192.168.0.0/16"),  # Private
    ipaddress.ip_network("224.0.0.0/4"),  # Multicast
    ipaddress.ip_network("240.0.0.0/4"),  # Reserved
    ipaddress.ip_network("255.255.255.255/32"),  # Broadcast
    # IPv6
    ipaddress.ip_network("::/128"),  # Unspecified
    ipaddress.ip_network("::1/128"),  # Loopback
    ipaddress.ip_network("::ffff:0:0/96"),  # IPv4-mapped (sub-checked below)
    ipaddress.ip_network("100::/64"),  # Discard prefix
    ipaddress.ip_network("fc00::/7"),  # Unique local address (ULA)
    ipaddress.ip_network("fe80::/10"),  # Link-local
    ipaddress.ip_network("ff00::/8"),  # Multicast
]

ALLOWED_CONTENT_TYPES = (
    "text/html",
    "text/plain",
    "application/xhtml+xml",
    "text/markdown",
    "text/xml",
    "application/xml",
)


def is_ip_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Check if an IP address belongs to any blocked / internal / private range."""
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        if is_ip_blocked(ip.ipv4_mapped):
            return True
    for net in BLOCKED_NETWORKS:
        if ip in net:
            return True
    return False


async def resolve_and_validate_host(hostname: str, port: int) -> list[str]:
    """Resolve hostname and ensure all resulting IPs are public/safe."""
    lower_host = hostname.lower().strip(".")
    if not lower_host:
        raise Refused("Host cannot be empty.")

    # Check hostname blacklists
    if lower_host in ("homelab", "host.docker.internal", "localhost") or lower_host.endswith(
        BLOCKED_HOST_SUFFIXES
    ):
        raise Refused(f"Refused to fetch internal host: {hostname}")

    # Check if host is a literal IP
    try:
        ip = ipaddress.ip_address(lower_host)
        if is_ip_blocked(ip):
            raise Refused(f"Refused to fetch internal IP address: {hostname}")
        return [str(ip)]
    except ValueError:
        pass  # It's a domain name, resolve via DNS

    try:
        addrinfo = await asyncio.to_thread(
            socket.getaddrinfo, lower_host, port, proto=socket.IPPROTO_TCP
        )
    except socket.gaierror as err:
        raise Refused(f"Could not resolve host {hostname}: {err}") from err

    resolved_ips: list[str] = []
    for entry in addrinfo:
        sockaddr = entry[4]
        ip_str = sockaddr[0]
        try:
            ip = ipaddress.ip_address(ip_str)
            if is_ip_blocked(ip):
                raise Refused(f"Host {hostname} resolved to internal/blocked IP: {ip_str}")
            resolved_ips.append(ip_str)
        except ValueError as err:
            raise Refused(f"Invalid resolved IP address: {ip_str}") from err

    if not resolved_ips:
        raise Refused(f"Host {hostname} resolved to no addresses.")

    return resolved_ips


def escape_fence(text: str) -> str:
    """Escape '<' so untrusted web text cannot break out of XML-like tags."""
    return text.replace("<", "&lt;")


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
    ):
        self._open_http = open_http
        self.searxng_url = searxng_url
        self.fake = fake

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
            escaped_q = escape_fence(clean_q)
            msg = f'<search_results query="{escaped_q}">\nNo results found.\n</search_results>'
            return ToolResult(text=msg, fake=self.fake)

        lines = [f'<search_results query="{escape_fence(clean_q)}">']
        for r in results:
            title = escape_fence(str(r.get("title", "Untitled")).strip())
            r_url = escape_fence(str(r.get("url", "")).strip())
            snippet = escape_fence(str(r.get("content", "")).strip())
            date_str = str(r.get("publishedDate", "")).strip()
            date_attr = f' date="{escape_fence(date_str)}"' if date_str else ""
            lines.append(
                f'  <result title="{title}" url="{r_url}"{date_attr}>\n    {snippet}\n  </result>'
            )
        lines.append("</search_results>")

        return ToolResult(text="\n".join(lines), fake=self.fake)

    async def fetch(self, url: str) -> ToolResult:
        """Fetch and extract readable text from a public web page with strict SSRF defenses."""
        current_url = url.strip()
        redirect_count = 0

        while True:
            parsed = urlparse(current_url)
            scheme = parsed.scheme.lower()
            if scheme not in ("http", "https"):
                raise Refused(f"Only http and https URLs are allowed, not '{scheme}'")

            hostname = parsed.hostname
            if not hostname:
                raise Refused(f"Invalid URL (no hostname): {current_url}")

            port = parsed.port or (443 if scheme == "https" else 80)

            # SSRF check: validate host and resolved IPs
            await resolve_and_validate_host(hostname, port)

            try:
                async with self._open_http() as client:
                    # Explicitly disable automatic redirect following so every hop is checked
                    resp = await client.get(
                        current_url,
                        timeout=PAGE_TIMEOUT_SECONDS,
                        headers={"User-Agent": "YETI/1.0 (+https://github.com/KaalaAadmi/yeti)"},
                        follow_redirects=False,
                    )
            except httpx2.TimeoutException as err:
                raise Refused("Page fetch timed out after 10 seconds.") from err
            except httpx2.HTTPError as err:
                raise ConnectorError(f"Page fetch failed: {err}") from err

            # Handle redirects
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise Refused("Redirect missing Location header.")
                redirect_count += 1
                if redirect_count > MAX_REDIRECTS:
                    raise Refused("Too many redirects.")
                current_url = urljoin(current_url, location)
                continue

            if resp.status_code != 200:
                raise Refused(f"Page returned HTTP {resp.status_code}")

            # Validate Content-Type
            content_type = resp.headers.get("content-type", "").lower()
            main_type = content_type.split(";")[0].strip()
            if main_type and not any(
                main_type == a or main_type.startswith(a) for a in ALLOWED_CONTENT_TYPES
            ):
                raise Refused(f"Unsupported content type '{main_type}': HTML and text only.")

            # Validate size limit
            content_length = resp.headers.get("content-length")
            if content_length and int(content_length) > MAX_PAGE_BYTES:
                raise Refused(f"Page size ({content_length} bytes) exceeds 2 MB limit.")

            body_bytes = resp.content
            if len(body_bytes) > MAX_PAGE_BYTES:
                raise Refused(f"Page size ({len(body_bytes)} bytes) exceeds 2 MB limit.")

            break

        # Decode content
        encoding = resp.encoding or "utf-8"
        try:
            body_text = body_bytes.decode(encoding, errors="replace")
        except Exception:
            body_text = body_bytes.decode("utf-8", errors="replace")

        # Extract readable text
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

        safe_title = escape_fence(title)
        safe_url = escape_fence(current_url)
        safe_text = escape_fence(text)

        output = f'<web_page url="{safe_url}" title="{safe_title}">\n{safe_text}\n</web_page>'
        return ToolResult(text=output, fake=self.fake)
