"""Milestone 13, session 2, Part A: what sign-in in core left open."""

# ruff: noqa: F811  (the imported `signed` fixture)

import asyncio
import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.memory import boot
from tests.test_approval_methods import passkey, phone, signed  # noqa: F401  (a fixture)
from tests.test_permissions import decide, pending

ARNAV = {"X-Dev-User": "owner"}
STALE = "Sign in again, then remove this within 10 minutes of signing in."


def passkey_ids(client, headers) -> list[str]:
    return [p["id"] for p in client.get("/v1/passkeys", headers=headers).json()["items"]]


@pytest.mark.parametrize("claims", [{"age": 11 * 60}, {"auth_time": None}])
def test_an_old_sign_in_removes_no_phone_and_no_passkey(signed, claims):
    client, _, token = signed
    passkey(client, token())
    (browser,) = passkey_ids(client, token())
    mine = phone(client, token()).json()["id"]
    for path in (f"/v1/devices/{mine}", f"/v1/passkeys/{browser}"):
        got = client.delete(path, headers=token(**claims))
        assert (got.status_code, got.json()["detail"]) == (400, STALE), path
        assert got.headers["x-yeti-sign-in-again"] == "1"
    assert passkey_ids(client, token()) == [browser]
    assert [p["id"] for p in client.get("/v1/devices", headers=token()).json()] == [mine]


def test_a_fresh_sign_in_removes_a_passkey_and_it_approves_nothing_after(signed):
    client, _, token = signed
    key, _ = passkey(client, token())
    (browser,) = passkey_ids(client, token())
    assert phone(client, token()).json()["status"] == "pending"
    (card,) = pending(client, token())
    assert client.delete(f"/v1/passkeys/{browser}", headers=token(age=60)).status_code == 204
    assert client.get("/v1/passkeys", headers=token()).json() == {"count": 0, "items": []}
    refused = decide(client, token(), card["id"], key)
    assert refused.status_code != 200 or refused.json()["ran"] is False


def test_nobody_removes_another_persons_passkey(signed):
    client, _, token = signed
    passkey(client, token())
    (browser,) = passkey_ids(client, token())
    marco = {"X-Dev-User": "flatmate"}
    assert client.delete(f"/v1/passkeys/{browser}", headers=marco).status_code in (401, 404)
    assert passkey_ids(client, token()) == [browser]


def test_removing_a_passkey_does_not_reopen_the_first_method_for_an_older_sign_in(signed):
    client, _, token = signed
    stolen = token(age=60)
    passkey(client, stolen)
    (browser,) = passkey_ids(client, stolen)
    assert client.delete(f"/v1/passkeys/{browser}", headers=stolen).status_code == 204
    assert passkey(client, stolen)[1].status_code == 400


def test_an_open_event_socket_closes_when_its_token_expires(signed):
    client, _, token = signed
    headers = token(exp=int(time.time()) + 2)
    ticket = client.post("/v1/events/ticket", headers=headers).json()["ticket"]
    with client.websocket_connect(f"/v1/events?ticket={ticket}") as ws:
        assert ws.receive_json() == {"type": "ready"}
        time.sleep(2.5)
        # sent after expiry, so a socket left open fails here instead of waiting for ever
        me = UUID(client.get("/v1/me", headers=token()).json()["id"])
        event = {"type": "reminder.due", "reminder_id": "r", "text": "x", "status": "sent"}
        client.portal.call(client.app.state.live.emit, [me], event)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4402


def test_the_second_of_two_changes_from_one_version_is_refused(make_settings, monkeypatch):
    from tests.test_permissions import register

    client, _, _ = boot(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        marco = next(
            p for p in client.get("/v1/people", headers=ARNAV).json() if p["role"] == "flatmate"
        )
        for body in ({"role": "partner"}, {"grants": ["shared_lists"]}):
            asked = client.patch(
                f"/v1/people/{marco['id']}",
                json=body | {"version": marco["version"]},
                headers=ARNAV,
            )
            assert asked.status_code == 200, asked.text
        one, two = pending(client, ARNAV)
        first = next(c for c in (one, two) if "role" in c["summary"])
        second = two if first is one else one
        assert decide(client, ARNAV, first["id"], key).json()["ran"] is True
        late = decide(client, ARNAV, second["id"], key).json()["approval"]
        assert late["outcome"] == "failed"
        assert late["result"] == (
            "Marco changed since this was asked, so nothing was changed. Ask again."
        )
        now = next(
            p for p in client.get("/v1/people", headers=ARNAV).json() if p["id"] == marco["id"]
        )
        assert (now["role"], now["grants"]) == ("partner", marco["grants"])


def test_the_second_of_two_waiting_email_changes_is_refused_too(make_settings, monkeypatch):
    from tests.test_permissions import register

    client, _, _ = boot(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        marco = next(
            p for p in client.get("/v1/people", headers=ARNAV).json() if p["role"] == "flatmate"
        )
        url = f"/v1/people/{marco['id']}"
        one, two = (
            client.patch(url, json={"email": email}, headers=ARNAV).json()["approval_id"]
            for email in ("one@example.test", "two@example.test")
        )
        assert decide(client, ARNAV, one, key).json()["ran"] is True
        assert decide(client, ARNAV, two, key).json()["approval"]["outcome"] == "failed"


def test_a_removal_waits_for_a_registration_in_progress(signed):
    """Or a registration could see no method and no removal yet, and start out active."""
    client, _, token = signed
    passkey(client, token())
    (browser,) = passkey_ids(client, token())
    me = UUID(client.get("/v1/me", headers=token()).json()["id"])
    keys = client.app.state.device_keys

    async def while_registering():
        async with keys.locks[me]:  # what a registration holds
            removal = asyncio.create_task(
                keys.remove(UUID(browser), SimpleNamespace(id=me, role="owner"), web=True)
            )
            await asyncio.sleep(0.2)
            assert not removal.done()
            assert await keys._bus.get(keys._removed_slot(me)) is None
        assert await removal

    client.portal.call(while_registering)
