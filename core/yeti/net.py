"""Whose address is calling. Core must run with uvicorn's `--no-proxy-headers`, or uvicorn
rewrites the peer from the header before this is asked."""

from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from starlette.requests import HTTPConnection

TAILSCALE = (ip_network("100.64.0.0/10"), ip_network("fd7a:115c:a1e0::/48"))
Address = IPv4Address | IPv6Address


def address_of(text: str) -> Address | None:
    try:
        found = ip_address(text.strip())
    except ValueError:
        return None
    return getattr(found, "ipv4_mapped", None) or found


def client_ip(request: HTTPConnection, proxy: Address | None) -> Address | None:
    """The caller's address. `proxy` is Caddy's one address: only its `X-Forwarded-For` is
    believed, and only the last entry, the one Caddy itself wrote."""
    peer = address_of(request.client.host) if request.client else None
    forwarded = request.headers.getlist("x-forwarded-for")
    if peer and proxy and forwarded and peer == proxy:
        return address_of(forwarded[-1].split(",")[-1])
    return peer


def is_tailscale(address: Address | None) -> bool:
    return address is not None and any(address in net for net in TAILSCALE)


# Cloudflare writes these on everything it passes down the tunnel
TUNNEL_HEADERS = ("cf-connecting-ip", "cf-ray", "cdn-loop")


def _tunnelled(conn: HTTPConnection) -> bool:
    return any(name in conn.headers for name in TUNNEL_HEADERS)


def from_tailscale(conn: HTTPConnection, proxy: Address | None) -> bool:
    """The one rule for "is this Tailscale". A tunnel request never is, whatever its address."""
    return not _tunnelled(conn) and is_tailscale(client_ip(conn, proxy))


def came_straight(conn: HTTPConnection, proxy: Address | None) -> bool:
    """From a container on the box: not through Caddy and not down the tunnel."""
    peer = address_of(conn.client.host) if conn.client else None
    through = _tunnelled(conn) or "x-forwarded-for" in conn.headers
    return peer is not None and peer != proxy and not through


def from_box(conn: HTTPConnection, proxy: Address | None, callers: list[Address]) -> bool:
    """Core's own loopback, or one of the addresses named as callers on the box, come straight."""
    if not came_straight(conn, proxy):
        return False
    peer = address_of(conn.client.host)
    return peer.is_loopback or peer in callers
