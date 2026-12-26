"""Who may reach what from where. Production only: the lists are `yeti.network`'s."""

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from tests.memory import boot
from yeti import network, owner_only
from yeti.auth import require_owner
from yeti.net import from_tailscale

CADDY, CLOUDFLARED, BOT = "172.20.0.5", "172.20.0.9", "172.20.0.7"
GATEWAY, NEIGHBOUR = "172.20.0.1", "172.20.0.50"  # the host's callers, and some other container
TAILNET = {"x-forwarded-for": "100.64.0.1"}
OUTSIDE = {  # name: (peer, headers)
    "internet via the tunnel": (
        CADDY,
        {"x-forwarded-for": CLOUDFLARED, "cf-connecting-ip": "203.0.113.7"},
    ),
    "the home network": (CADDY, {"x-forwarded-for": "192.168.1.20"}),
    "a public address": (CADDY, {"x-forwarded-for": "203.0.113.7"}),
    "cloudflared forging the header": (CLOUDFLARED, TAILNET),
    "anyone else forging the header": ("203.0.113.7", TAILNET),
    "a forged first entry": (CADDY, {"x-forwarded-for": "100.64.0.1, 192.168.1.20"}),
    "a tunnel request with a tailnet address": (CADDY, TAILNET | {"cf-ray": "abc"}),
    "Caddy with no header": (CADDY, {}),
}


def deps(dependant):
    for d in dependant.dependencies:
        yield d.call
        yield from deps(d)


def table(app):
    """Every (method, template, owner-only) the app serves."""
    for context in iter_route_contexts(app.routes):
        dependant = getattr(context.original_route, "dependant", None)
        owner = bool(dependant) and require_owner in deps(dependant)
        owner |= any(
            context.path == p or context.path.startswith(f"{p}/") for p in owner_only.PATHS
        )
        for method in sorted((context.methods or {"WS"}) - {"HEAD"}):
            yield method, context.path, owner


@pytest.fixture
def production(make_settings, monkeypatch):
    client, *_ = boot(
        make_settings,
        monkeypatch,
        yeti_env="production",
        yeti_dev_login=False,
        yeti_trusted_proxy=CADDY,
        peer=CADDY,
    )
    with client:
        yield client.app


@pytest.fixture
def everything(make_settings, monkeypatch):
    """The development app has every route, the docs and dev ones too."""
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        yield list(table(client.app))


def ask(app, peer, headers, method, path):
    path = path.replace("{", "").replace("}", "")
    return TestClient(app, client=(peer, 1), follow_redirects=False).request(
        method, path, headers=headers
    )


def test_every_route_is_on_exactly_one_list_and_every_list_entry_is_a_route(everything):
    lists = [network.TAILSCALE_ONLY, network.TUNNEL, network.BOX, network.TAILSCALE_OR_BOX]
    served = {f"{method} {path}" for method, path, _ in everything}
    assert not {r: n for r in served if (n := sum(r in one for one in lists)) != 1}
    assert set().union(*lists) - served == set(network.NOT_BUILT_YET)
    assert sum(len(one) for one in lists) == len(set().union(*lists))
    for sentinel in ("GET /v1/usage", "GET /v1/wardrobe", "WS /v1/events", "POST /v1/chat"):
        assert sentinel in served


def test_every_owner_route_is_tailscale_only(everything):
    owners = {f"{method} {path}" for method, path, owner in everything if owner}
    assert len(owners) > 25
    assert owners - set(network.TAILSCALE_ONLY) == set()
    # the bot's buy check is Arnav only by its own check, and only a container can reach it
    assert "POST /v1/discord/buy-check" in network.BOX


@pytest.mark.parametrize("who", OUTSIDE)
def test_no_listed_route_answers_an_address_that_is_not_tailscale(production, who):
    peer, headers = OUTSIDE[who]
    for entry in set(network.TAILSCALE_ONLY) - set(network.NOT_BUILT_YET):
        method, path = entry.split(" ", 1)
        got = ask(production, peer, headers, method, path)
        assert (got.status_code, got.content) == (404, b'{"detail":"Not Found"}'), entry


@pytest.mark.parametrize("who", OUTSIDE)
def test_a_box_route_answers_only_a_container_that_came_straight(production, who):
    peer, headers = OUTSIDE[who]
    if peer != CADDY and not headers.get("x-forwarded-for"):
        pytest.skip("that is a container")
    for entry in network.BOX:
        method, path = entry.split(" ", 1)
        assert ask(production, peer, headers, method, path).status_code == 404, entry
    for method, path, headers in (
        ("GET", "/v1/discord/outbox", {}),
        ("POST", "/v1/discord/unlink", {}),
    ):
        assert ask(production, BOT, headers, method, path).status_code == 401  # reached, unsigned
        assert ask(production, BOT, {"cf-ray": "x"}, method, path).status_code == 404


def test_a_household_route_answers_from_outside(production):
    peer, headers = OUTSIDE["internet via the tunnel"]
    for entry in network.TUNNEL:
        method, path = entry.split(" ", 1)
        if method != "WS":
            assert ask(production, peer, headers, method, path).status_code != 404, entry


@pytest.mark.parametrize("address", ["100.64.0.1", "fd7a:115c:a1e0::1"])
def test_tailscale_through_caddy_reaches_the_owner_routes(production, address):
    got = ask(production, CADDY, {"x-forwarded-for": address}, "GET", "/v1/people")
    assert got.status_code == 401  # there, and asking who


@pytest.mark.parametrize(
    "path",
    ["/v1/people/", "//v1/people", "/v1/PEOPLE", "/v1/people%2F", "/v1/usage/x", "/no-such"],
)
def test_a_path_that_is_no_listed_route_is_refused_outside(production, path):
    got = ask(production, *OUTSIDE["a public address"], "GET", path)
    assert (got.status_code, got.headers.get("location")) == (404, None)


def test_the_socket_is_reachable_from_outside(production):
    client = TestClient(production, client=(CADDY, 1))
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        client.websocket_connect("/v1/events", headers=OUTSIDE["a public address"][1]) as ws,
    ):
        ws.receive_json()
    assert closed.value.code == 4401  # the endpoint's own answer to a bad ticket
    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        client.websocket_connect("/v1/nowhere", headers=OUTSIDE["a public address"][1]),
    ):
        pass
    assert refused.value.status_code == 404


class Conn:
    def __init__(self, peer, headers):
        from starlette.datastructures import Address, Headers

        self.client, self.headers = Address(peer, 1), Headers(headers)


@pytest.mark.parametrize("who", OUTSIDE)
def test_none_of_the_outside_callers_counts_as_tailscale(who):
    from ipaddress import ip_address

    assert not from_tailscale(Conn(*OUTSIDE[who]), ip_address(CADDY))
    assert from_tailscale(Conn(CADDY, TAILNET), ip_address(CADDY))


def test_nothing_a_partner_is_refused_as_not_theirs_is_on_the_tunnel(make_settings, monkeypatch):
    """Catches an owner check written inside a handler, which the walk above can't see."""
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        partner = {"X-Dev-User": "partner"}
        refused = [
            entry
            for entry in sorted(network.TUNNEL)
            if entry.startswith("GET ") and "{" not in entry
            if client.get(entry.split()[1], headers=partner).status_code == 403
        ]
    assert refused == []


@pytest.mark.parametrize("path", ["/v1/chat", "/v1/events/ticket"])
@pytest.mark.parametrize("who", ["internet via the tunnel", "the home network"])
def test_speaking_for_a_discord_user_works_only_from_the_box(production, path, who):
    peer, headers = OUTSIDE[who]
    bot = {"x-discord-user-id": "123", "authorization": "Bearer the-bots-token"}
    got = ask(production, peer, headers | bot, "POST", path)
    assert (got.status_code, got.content) == (404, b'{"detail":"Not Found"}')
    assert ask(production, BOT, bot, "POST", path).status_code != 404


def test_production_has_no_dev_route_at_all(production):
    """Not refused: not there. So it is a 404 even from Tailscale with the dev login's header."""
    assert not [path for _, path, _ in table(production) if path.startswith("/v1/dev/")]
    for method, path in (("GET", "/v1/dev/users"), ("POST", "/v1/dev/sign-in")):
        headers = {"x-forwarded-for": "100.64.0.1", "x-dev-user": "owner"}
        assert ask(production, CADDY, headers, method, path).status_code == 404


@pytest.mark.parametrize("peer", [NEIGHBOUR, "172.20.0.2", "10.0.0.7", "203.0.113.7"])
def test_a_box_route_refuses_a_container_that_is_not_listed(production, peer):
    for entry in network.BOX | network.TAILSCALE_OR_BOX - set(network.NOT_BUILT_YET):
        method, path = entry.split(" ", 1)
        assert ask(production, peer, {}, method, path).status_code == 404, entry


@pytest.mark.parametrize("peer", [NEIGHBOUR, CADDY])
def test_only_a_box_caller_may_speak_for_a_discord_user(production, peer):
    headers = {"x-discord-user-id": "42", "authorization": "Bearer x"}
    assert ask(production, peer, headers, "POST", "/v1/chat").status_code == 404
    through = headers | {"x-forwarded-for": "100.64.0.1"}
    assert ask(production, CADDY, through, "POST", "/v1/chat").status_code == 404


@pytest.mark.parametrize("peer", [BOT, GATEWAY, "127.0.0.1", "::1"])
def test_loopback_and_the_listed_addresses_reach_the_box_routes(production, peer):
    assert ask(production, peer, {}, "GET", "/v1/discord/outbox").status_code == 401
    assert ask(production, peer, {}, "GET", "/healthz").json() == {"status": "ok"}


def test_tailscale_is_no_box_caller_and_health_answers_both(production):
    tailnet = {"x-forwarded-for": "100.64.0.1"}
    assert ask(production, CADDY, tailnet, "GET", "/v1/discord/outbox").status_code == 404
    assert ask(production, CADDY, tailnet, "GET", "/healthz").json() == {"status": "ok"}
    for who, (peer, headers) in OUTSIDE.items():
        assert ask(production, peer, headers, "GET", "/healthz").status_code == 404, who


def test_the_containers_own_healthcheck_is_never_rate_limited(production):
    got = [ask(production, "127.0.0.1", {}, "GET", "/healthz").status_code for _ in range(30)]
    assert got == [200] * 30
