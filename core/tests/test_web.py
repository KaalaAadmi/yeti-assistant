"""Tests for the web connector: SSRF defenses, SearXNG search, and secure page fetching."""

import ipaddress
from unittest.mock import patch

import httpx2
import pytest

from yeti.connectors.base import Refused
from yeti.connectors.fake_web import FakeWeb
from yeti.connectors.web import (
    HTMLTextExtractor,
    Web,
    escape_fence,
    is_ip_blocked,
    resolve_and_validate_host,
)


@pytest.mark.parametrize(
    "ip_str,blocked",
    [
        ("127.0.0.1", True),
        ("127.12.34.56", True),
        ("10.0.0.1", True),
        ("10.255.255.255", True),
        ("172.16.0.1", True),
        ("172.31.255.255", True),
        ("192.168.0.1", True),
        ("192.168.1.100", True),
        ("100.64.0.1", True),  # Carrier-grade NAT / Tailscale
        ("100.127.255.255", True),
        ("169.254.169.254", True),  # AWS/GCP/Azure metadata
        ("169.254.1.1", True),  # Link-local
        ("224.0.0.1", True),  # Multicast
        ("240.0.0.1", True),  # Reserved
        ("0.0.0.0", True),
        ("255.255.255.255", True),
        ("::1", True),
        ("fc00::1", True),  # ULA
        ("fe80::1", True),  # Link-local
        ("ff02::1", True),  # Multicast
        ("::ffff:127.0.0.1", True),  # IPv4-mapped loopback
        ("::ffff:192.168.1.1", True),  # IPv4-mapped private
        ("8.8.8.8", False),  # Google DNS - Public
        ("1.1.1.1", False),  # Cloudflare DNS - Public
        ("93.184.216.34", False),  # example.com - Public
        ("2606:4700:4700::1111", False),  # Cloudflare IPv6 - Public
    ],
)
def test_is_ip_blocked(ip_str: str, blocked: bool):
    ip = ipaddress.ip_address(ip_str)
    assert is_ip_blocked(ip) is blocked


@pytest.mark.parametrize(
    "hostname",
    [
        "localhost",
        "homelab",
        "host.docker.internal",
        "vault.home.arnavbhattacharya.com",
        "home.arnavbhattacharya.com",
        "sub.home.arnavbhattacharya.com",
        "127.0.0.1",
        "192.168.1.1",
        "10.0.0.5",
        "100.64.0.1",
    ],
)
async def test_resolve_and_validate_host_refuses_internal(hostname: str):
    with pytest.raises(Refused):
        await resolve_and_validate_host(hostname, 80)


async def test_resolve_and_validate_host_public():
    # Mock DNS resolution to return a known safe public IP
    with patch("socket.getaddrinfo") as mock_gai:
        mock_gai.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 80))
        ]
        ips = await resolve_and_validate_host("example.com", 80)
        assert ips == ["93.184.216.34"]


async def test_resolve_and_validate_host_blocks_dns_resolving_to_private():
    with patch("socket.getaddrinfo") as mock_gai:
        mock_gai.return_value = [
            (2, 1, 6, "", ("127.0.0.1", 80))
        ]
        with pytest.raises(Refused) as exc:
            await resolve_and_validate_host("attacker-domain.test", 80)
        assert "resolved to internal/blocked IP" in str(exc.value)


def test_escape_fence():
    assert escape_fence("<script>alert('xss')</script>") == "&lt;script>alert('xss')&lt;/script>"
    assert escape_fence("Hello & <world>") == "Hello & &lt;world>"


def test_html_text_extractor():
    html = """<!DOCTYPE html>
<html>
<head><title>My Article Title</title><style>body { color: red; }</style></head>
<body>
  <nav><a href="/home">Home</a></nav>
  <header>Header Bar</header>
  <article>
    <h1>Welcome to Dublin</h1>
    <p>This is the first paragraph with some details.</p>
    <script>console.log('secret');</script>
    <p>Second paragraph with <a href="/more">more links</a>.</p>
  </article>
  <footer>Footer content</footer>
</body>
</html>"""
    extractor = HTMLTextExtractor()
    extractor.feed(html)
    assert extractor.title == "My Article Title"
    text = extractor.get_text()
    assert "My Article Title" not in text
    assert "Header Bar" not in text
    assert "Footer content" not in text
    assert "console.log" not in text
    assert "Welcome to Dublin" in text
    assert "first paragraph" in text
    assert "Second paragraph with more links" in text


async def test_fake_web_search():
    fake = FakeWeb()
    web = Web(
        lambda: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://searxng.fake",
        ),
        fake=True,
    )

    res = await web.search("Dublin")
    assert res.fake is True
    assert "<search_results query=\"Dublin\">" in res.text
    assert "Dublin City Council Events 2026" in res.text
    assert "https://example.com/dublin-events" in res.text
    assert "</search_results>" in res.text


async def test_fake_web_fetch():
    fake = FakeWeb()
    web = Web(
        lambda: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://searxng.fake",
        ),
        fake=True,
    )

    # Mock host validation for example.com to avoid real DNS lookup
    with patch("yeti.connectors.web.resolve_and_validate_host", return_value=["93.184.216.34"]):
        res = await web.fetch("https://example.com/dublin-events")
        assert res.fake is True
        assert 'title="Dublin City Council Events 2026"' in res.text
        assert '<web_page url="https://example.com/dublin-events"' in res.text
        assert "Dublin is hosting events across Temple Bar" in res.text
        assert "</web_page>" in res.text


async def test_fetch_rejects_non_http_scheme():
    web = Web(lambda: httpx2.AsyncClient(), fake=True)
    with pytest.raises(Refused) as exc:
        await web.fetch("file:///etc/passwd")
    assert "Only http and https" in str(exc.value)


async def test_fetch_redirect_to_internal_refused():
    fake = FakeWeb()
    web = Web(
        lambda: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://searxng.fake",
        ),
        fake=True,
    )

    with patch("yeti.connectors.web.resolve_and_validate_host") as mock_resolve:
        # First resolve for example.com succeeds
        # Second resolve for 192.168.1.1 is handled by resolve_and_validate_host which refuses
        mock_resolve.side_effect = [
            ["93.184.216.34"],
            Refused("Refused to fetch internal host: 192.168.1.1"),
        ]
        with pytest.raises(Refused) as exc:
            await web.fetch("https://example.com/redirect-to-internal")
        assert "Refused to fetch internal" in str(exc.value)


async def test_fetch_rejects_unsupported_content_type():
    fake = FakeWeb()
    web = Web(
        lambda: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://searxng.fake",
        ),
        fake=True,
    )

    with patch("yeti.connectors.web.resolve_and_validate_host", return_value=["93.184.216.34"]):
        with pytest.raises(Refused) as exc:
            await web.fetch("https://example.com/file.pdf")
        assert "Unsupported content type" in str(exc.value)


async def test_fetch_rejects_oversize():
    fake = FakeWeb()
    web = Web(
        lambda: httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://searxng.fake",
        ),
        fake=True,
    )

    with patch("yeti.connectors.web.resolve_and_validate_host", return_value=["93.184.216.34"]):
        with pytest.raises(Refused) as exc:
            await web.fetch("https://example.com/large-page")
        assert "exceeds 2 MB limit" in str(exc.value)


async def test_fetch_timeout():
    class SlowTransport(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request):
            raise httpx2.TimeoutException("Read timed out")

    web = Web(
        lambda: httpx2.AsyncClient(transport=SlowTransport()),
        fake=True,
    )

    with patch("yeti.connectors.web.resolve_and_validate_host", return_value=["93.184.216.34"]):
        with pytest.raises(Refused) as exc:
            await web.fetch("https://example.com/slow-page")
        assert "timed out" in str(exc.value)
