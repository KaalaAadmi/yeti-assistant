"""Whose address is calling. `X-Forwarded-For` is only Caddy's to set."""

from ipaddress import ip_address

import pytest
from starlette.requests import Request

from yeti.net import client_ip, is_tailscale

CADDY = "172.20.0.5"
PROXY = ip_address(CADDY)


def request(peer: str | None, *forwarded: str) -> Request:
    headers = [(b"x-forwarded-for", f.encode()) for f in forwarded]
    client = (peer, 5000) if peer else None
    return Request({"type": "http", "headers": headers, "client": client})


@pytest.mark.parametrize(
    "address,inside",
    [
        ("100.64.0.0", True),
        ("100.127.255.255", True),
        ("100.63.255.255", False),
        ("100.128.0.0", False),
        ("fd7a:115c:a1e0::1", True),
        ("fd7a:115c:a1e1::1", False),
        ("::ffff:100.64.0.1", True),
        ("192.168.1.10", False),
        ("10.0.0.1", False),
        ("127.0.0.1", False),
        ("8.8.8.8", False),
    ],
)
def test_tailscale_is_its_two_ranges_and_nothing_else(address, inside):
    assert is_tailscale(client_ip(request(address), None)) is inside


def test_a_forged_header_from_anywhere_but_caddy_is_ignored():
    for trusted in (PROXY, None):
        got = client_ip(request("203.0.113.9", "100.64.0.1"), trusted)
        assert str(got) == "203.0.113.9"


def test_behind_caddy_only_the_entry_caddy_added_counts():
    # what the caller sent comes first; Caddy's own word is last
    got = client_ip(request(CADDY, "100.64.0.1, 203.0.113.9"), PROXY)
    assert str(got) == "203.0.113.9"
    two_headers = request(CADDY, "100.64.0.1", "203.0.113.9")
    assert str(client_ip(two_headers, PROXY)) == "203.0.113.9"
    assert str(client_ip(request(CADDY, "100.101.102.103"), PROXY)) == "100.101.102.103"


def test_caddy_may_arrive_ipv4_mapped_and_its_neighbour_is_not_caddy():
    assert str(client_ip(request(f"::ffff:{CADDY}", "100.64.0.1"), PROXY)) == "100.64.0.1"
    assert str(client_ip(request("172.20.0.6", "100.64.0.1"), PROXY)) == "172.20.0.6"


@pytest.mark.parametrize("junk", ["", "unknown", "100.64.0.1:443", "100.64.0.1, "])
def test_a_header_that_is_no_address_is_no_address(junk):
    got = client_ip(request(CADDY, junk), PROXY)
    assert got is None and not is_tailscale(got)


def test_no_peer_and_a_name_are_nobody():
    assert client_ip(request(None), CADDY) is None
    assert client_ip(request("testclient"), CADDY) is None
