"""Who may add the thing that approves. With a real sign-in, a token is not enough: the first
method needs a sign-in no older than ten minutes, and any later one an approval."""

import asyncio
import time
from uuid import UUID

import pytest

from tests.memory import SoftwarePasskey, SoftwarePhone
from tests.test_permissions import decide, pending
from tests.test_sign_in import bearer, bind, house
from yeti.auth import User


@pytest.fixture
def signed(make_settings, monkeypatch):
    client, users, access, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, partner="p")

        def token(age=0, **claims):
            return bearer(idp.mint("p", **{"auth_time": int(time.time()) - age} | claims))

        yield client, access, token


def passkey(client, headers):
    key = SoftwarePasskey()
    options = client.post("/v1/passkeys/options", headers=headers).json()
    body = {"credential": key.register(options)}
    return key, client.post("/v1/passkeys", json=body, headers=headers)


def phone(client, headers, platform="ios"):
    body = {"platform": platform, "public_key": SoftwarePhone(platform).public_key()}
    return client.post("/v1/devices", json=body, headers=headers)


def test_a_first_method_within_ten_minutes_of_sign_in_works_at_once(signed):
    client, _, token = signed
    _, got = passkey(client, token(age=9 * 60))
    assert got.json() == {"count": 1}
    assert pending(client, token()) == []


def test_a_first_phone_within_ten_minutes_is_active(signed):
    client, _, token = signed
    assert phone(client, token(age=60)).json()["status"] == "active"


@pytest.mark.parametrize(
    "claims",
    [
        {"age": 11 * 60},
        {"age": -3600},  # a sign-in in the future is nonsense, not a fresh one
        {"auth_time": None},  # and `iat`, which a refresh moves, never stands in for it
    ],
)
def test_without_a_fresh_sign_in_there_is_no_first_method(signed, claims):
    client, access, token = signed
    headers = token(**claims)
    for got in (passkey(client, headers)[1], phone(client, headers)):
        assert got.status_code == 400
        assert got.json()["detail"] == (
            "Sign out and in again, then add this within 10 minutes of signing in."
        )
    assert client.get("/v1/passkeys", headers=token()).json()["count"] == 0
    assert client.get("/v1/devices", headers=token()).json() == []


def test_the_dev_sign_in_slot_never_opens_the_window_for_a_token(signed):
    client, _, token = signed
    me = client.get("/v1/me", headers=token()).json()
    user = User(UUID(me["id"]), "Priya", "partner")
    asyncio.run(client.app.state.device_keys.signed_in(user))  # as `/v1/dev/sign-in` would
    assert passkey(client, token(age=3600))[1].status_code == 400
    assert passkey(client, token(auth_time=None))[1].status_code == 400


def test_a_second_passkey_waits_for_the_first_and_cannot_approve_until_then(signed):
    client, _, token = signed
    first, _ = passkey(client, token())
    second, got = passkey(client, token())  # fresh or not: there is a method already
    assert got.json() == {"count": 1, "pending": True}
    (card,) = pending(client, token())
    assert card["summary"] == "Use a new browser for approvals?"
    refused = decide(client, token(), card["id"], second)
    assert refused.status_code != 200 or refused.json()["ran"] is False
    done = decide(client, token(), card["id"], first)
    assert done.status_code == 200 and done.json()["ran"] is True, done.text
    assert client.get("/v1/passkeys", headers=token()).json()["count"] == 2


def test_approving_one_browser_does_not_drop_another(signed):
    client, _, token = signed
    first, _ = passkey(client, token())
    for n in (2, 3):
        passkey(client, token())
        (card,) = pending(client, token())
        assert decide(client, token(), card["id"], first).json()["ran"] is True
        assert client.get("/v1/passkeys", headers=token()).json()["count"] == n


def test_a_phone_after_a_passkey_waits_for_the_passkey(signed):
    client, _, token = signed
    first, _ = passkey(client, token())
    assert phone(client, token(age=3600)).json()["status"] == "pending"
    (card,) = pending(client, token())
    assert decide(client, token(), card["id"], first).json()["ran"] is True
