"""120 a minute a person, 10 a minute an address for anything unsigned. Production only."""

import asyncio
import logging
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.memory import boot
from tests.test_discord_entry import TOKEN
from tests.test_sign_in import bind, house
from yeti import voice_api
from yeti.dev_seed import DEV_USERS
from yeti.limits import MAX_BODY
from yeti.live import MemoryBus

CADDY, CLOUDFLARED, BOT = "172.20.0.5", "172.20.0.9", "172.20.0.7"
HA = "ha-webhook-secret-0123456789"


def ago(minutes: int) -> int:
    return int(time.time()) - minutes * 60


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("tests.memory.MemoryBus", lambda: MemoryBus(now=clock))
    return clock


@pytest.fixture
def prod(make_settings, monkeypatch, clock):
    client, users, _, idp = house(
        make_settings,
        monkeypatch,
        yeti_env="production",
        yeti_trusted_proxy=CADDY,
        yeti_tunnel_address=CLOUDFLARED,
        yeti_discord_service_token=TOKEN,
        discord_owner_id="42",
        ha_webhook_secret=HA,
    )
    with client:
        asyncio.run(users.add_missing(DEV_USERS))  # production seeds nobody
        bind(users, owner="arnav", partner="priya", flatmate="marco")
        yield client.app, users, idp


def caller(app, address, headers=None, peer=CADDY):
    """A caller Caddy saw at `address`."""
    client = TestClient(app, client=(peer, 1))
    client.headers.update({"x-forwarded-for": address} | (headers or {}))
    return client


def signed(app, idp, sub, address="100.64.0.1"):
    return caller(app, address, {"authorization": f"Bearer {idp.mint(sub)}"})


def bot(app, discord_id=None):
    client = TestClient(app, client=(BOT, 1))
    client.headers["authorization"] = f"Bearer {TOKEN}"
    if discord_id:
        client.headers["x-discord-user-id"] = discord_id
    return client


def statuses(client, n, path="/v1/me", method="GET"):
    return [client.request(method, path).status_code for _ in range(n)]


def test_a_person_gets_120_a_minute_then_429_until_the_window_ends(prod, clock):
    app, _, idp = prod
    arnav = signed(app, idp, "arnav")
    assert statuses(arnav, 120) == [200] * 120
    over = arnav.get("/v1/me", headers={"origin": "http://elsewhere"})
    assert (over.status_code, over.headers["retry-after"]) == (429, "60")
    assert signed(app, idp, "priya").get("/v1/me").status_code == 200  # theirs, not hers
    # the same person from somewhere else is still the same person
    assert signed(app, idp, "arnav", "203.0.113.9").get("/v1/me").status_code == 429
    clock.now += 59.5
    assert arnav.get("/v1/me").headers["retry-after"] == "1"  # never zero
    clock.now += 1
    assert arnav.get("/v1/me").status_code == 200


def test_discord_and_the_apps_are_one_person(prod):
    app, users, idp = prod
    priya = next(u for u in users.users.values() if u.role == "partner")
    asyncio.run(users.set_discord(priya.id, "7"))
    path = "/v1/discord/linked"
    assert statuses(bot(app, "7"), 100, path) == [200] * 100
    assert statuses(signed(app, idp, "priya"), 21) == [200] * 20 + [429]


def test_the_owner_on_discord_is_the_owner(prod):
    app, _, idp = prod
    assert statuses(bot(app, "42"), 120, "/v1/discord/linked")[-1] == 200
    assert signed(app, idp, "arnav").get("/v1/me").status_code == 429


def test_each_guest_and_the_bot_itself_have_their_own_count(prod):
    app, *_ = prod
    path = "/v1/discord/linked"
    assert statuses(bot(app, "900"), 121, path)[-1] == 429
    assert bot(app, "901").get(path).status_code == 200
    assert statuses(bot(app), 11, path) == [401] * 11  # signed, with nobody named


def test_home_assistant_is_signed(prod):
    app, *_ = prod
    ha = TestClient(app, client=(BOT, 1))
    ha.headers["authorization"] = f"Bearer {HA}"
    assert 429 not in statuses(ha, 30, "/v1/webhooks/ha", "POST")


def test_unsigned_gets_10_a_minute_an_address(prod, clock):
    app, *_ = prod
    one = caller(app, "203.0.113.7")
    assert statuses(one, 11, "/v1/auth/config") == [200] * 10 + [429]
    assert caller(app, "203.0.113.8").get("/v1/auth/config").status_code == 200
    clock.now += 61
    assert one.get("/v1/auth/config").status_code == 200


def test_a_bad_token_or_bot_token_is_unsigned(prod):
    app, _, idp = prod
    for headers in (
        {"authorization": "Bearer nonsense"},
        {"authorization": f"Bearer {idp.forge_hmac('arnav')}"},
    ):
        guesser = caller(app, f"203.0.113.{len(headers['authorization']) % 200}", headers)
        assert statuses(guesser, 11)[-2:] == [401, 429]
    wrong = TestClient(app, client=(BOT, 1))
    wrong.headers.update({"authorization": "Bearer guess", "x-discord-user-id": "42"})
    assert statuses(wrong, 11, "/v1/discord/linked")[-1] == 429


def test_an_expired_token_is_still_its_person_and_gets_401(prod):
    """The app refreshes on 401. A 429 would leave it stuck, and it would spend the address's 10."""
    app, _, idp = prod
    old = {"authorization": f"Bearer {idp.mint('arnav', exp=ago(9))}"}
    stale = caller(app, "203.0.113.7", old)
    assert statuses(stale, 120) == [401] * 120
    assert stale.get("/v1/me").status_code == 429  # arnav's own count
    assert signed(app, idp, "arnav").get("/v1/me").status_code == 429
    assert caller(app, "203.0.113.7").get("/v1/auth/config").status_code == 200  # not the address's


def test_ten_minutes_after_it_expired_a_token_is_unsigned(prod):
    """Q104: the grace only lets an app whose token just ran out get its 401 and refresh."""
    app, _, idp = prod
    old = {"authorization": f"Bearer {idp.mint('arnav', exp=ago(11))}"}
    assert statuses(caller(app, "203.0.113.7", old), 11)[-2:] == [401, 429]
    assert signed(app, idp, "arnav").get("/v1/me").status_code == 200  # arnav's count is untouched


@pytest.mark.parametrize(
    "over", [{"exp": ago(5), "aud": "other"}, {"exp": ago(5), "iss": "https://x/"}]
)
def test_an_expired_token_that_is_wrong_in_another_way_is_unsigned(prod, over):
    app, _, idp = prod
    headers = {"authorization": f"Bearer {idp.mint('arnav', **over)}"}
    assert statuses(caller(app, "203.0.113.7", headers), 11)[-2:] == [401, 429]


def test_tunnel_visitors_are_told_apart_and_only_the_tunnel_is_believed(prod):
    app, *_ = prod

    def visitor(real, address=CLOUDFLARED):
        return caller(app, address, {"cf-connecting-ip": real})

    assert statuses(visitor("198.51.100.1"), 11, "/v1/auth/config")[-1] == 429
    assert visitor("198.51.100.2").get("/v1/auth/config").status_code == 200
    # someone on the home network writing the header is still one address
    got = [
        visitor(f"198.51.100.{n}", "192.168.1.20").get("/v1/auth/config").status_code
        for n in range(11)
    ]
    assert got == [200] * 10 + [429]


def test_ipv6_addresses_count_by_their_network(prod):
    app, *_ = prod
    got = [caller(app, f"2001:db8:1:2::{n}").get("/v1/auth/config").status_code for n in range(11)]
    assert got == [200] * 10 + [429]
    assert caller(app, "2001:db8:1:3::1").get("/v1/auth/config").status_code == 200


def test_pictures_have_their_own_count(prod):
    app, _, idp = prod
    arnav = signed(app, idp, "arnav")
    poster = "/v1/media/poster?url=https%3A%2F%2Fimage.example%2Fa.png"
    assert 429 not in statuses(arnav, 600, poster)
    assert arnav.get(poster).status_code == 429
    assert arnav.get("/v1/me").status_code == 200
    assert statuses(caller(app, "203.0.113.7"), 11, poster)[-1] == 429  # unsigned: 10 as ever


class Broken(MemoryBus):
    def __init__(self, how):
        super().__init__()
        self.how = how

    async def hit(self, key, window):
        if self.how == "hangs":
            await asyncio.sleep(60)
        raise ConnectionError("down")


@pytest.mark.parametrize("how", ["down", "hangs"])
def test_without_valkey_unsigned_is_shut_and_signed_goes_through(prod, monkeypatch, caplog, how):
    app, _, idp = prod
    monkeypatch.setattr("yeti.limits.WAIT", 0.05)
    app.state.bus = Broken(how)
    caplog.set_level(logging.WARNING, "yeti.limits")
    assert signed(app, idp, "arnav").get("/v1/me").status_code == 200
    assert "Valkey" in caplog.text
    shut = caller(app, "203.0.113.7").get("/v1/auth/config")
    assert (shut.status_code, "retry-after" in shut.headers) == (503, True)


def test_the_socket_counts_by_its_ticket_and_leaves_it_unused(prod):
    app, _, idp = prod
    arnav = signed(app, idp, "arnav")
    ticket = arnav.post("/v1/events/ticket").json()["ticket"]
    socket = caller(app, "203.0.113.7")
    with socket.websocket_connect(f"/v1/events?ticket={ticket}") as ws:
        assert ws.receive_json()["type"] == "ready"
    for _ in range(10):
        with (
            pytest.raises(WebSocketDisconnect) as closed,
            socket.websocket_connect("/v1/events?ticket=wrong") as ws,
        ):
            ws.receive_json()
        assert closed.value.code == 4401
    with pytest.raises(Exception) as over, socket.websocket_connect("/v1/events?ticket=wrong"):
        pass
    refused = over.value
    assert (refused.status_code, refused.headers["retry-after"]) == (429, "60")


def test_an_upload_over_the_limit_is_refused_before_its_body_is_read(prod):
    app, *_ = prod
    assert statuses(caller(app, "203.0.113.7"), 10, "/v1/auth/config")[-1] == 200
    sent = []

    async def receive():
        raise AssertionError("the body was read")

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/voice/transcribe",
        "query_string": b"",
        "headers": [(b"x-forwarded-for", b"203.0.113.7")],
        "client": (CADDY, 1),
        "server": ("test", 80),
        "scheme": "http",
        "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 429


def test_development_is_not_limited(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        assert statuses(client, 30, "/v1/auth/config") == [200] * 30


def test_the_bot_can_clear_a_backlog(prod):
    """Its own calls, for nobody: a message sent but not acked is sent again."""
    app, *_ = prod
    got = statuses(bot(app), 601, "/v1/discord/linked")
    assert 429 not in got[:600] and got[600] == 429


@pytest.mark.parametrize("chunked", [False, True])
def test_a_huge_body_is_refused_before_it_fills_memory(prod, chunked):
    """Core reads a JSON body whole, before it asks who sent it (attacking review, S4)."""
    app, _, _ = prod
    client = caller(app, "203.0.113.9")
    huge = b'{"token": "' + b"x" * (MAX_BODY + 1) + b'"}'
    body = (huge[i : i + 65536] for i in range(0, len(huge), 65536)) if chunked else huge
    got = client.post("/v1/join", content=body, headers={"Content-Type": "application/json"})
    assert got.status_code == 413
    fine = b'{"token": "' + b"x" * 500_000 + b'"}'
    got = client.post("/v1/join", content=fine, headers={"Content-Type": "application/json"})
    assert got.status_code != 413


def test_the_cap_leaves_room_for_a_voice_note():
    assert voice_api.MAX_BYTES + 4096 < MAX_BODY
