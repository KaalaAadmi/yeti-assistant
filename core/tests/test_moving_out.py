"""Joining and leaving with real tokens: an invite binds a sign-in, and someone removed keeps one
route for seven days."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.memory import remove_person
from tests.test_invites import NOW, invited, later, token_for
from tests.test_permissions import register
from tests.test_sign_in import bearer, bind, house
from yeti.clock import FixedClock
from yeti.removal import WAIT

ARNAV = {"X-Dev-User": "owner"}


@pytest.fixture
def joining(make_settings, monkeypatch):
    # the dev login stays on, so Arnav's side of the invite is the usual one
    client, users, access, idp = house(make_settings, monkeypatch, dev_login=True)
    with client:
        client.app.state.chat.clock = client.app.state.clock = FixedClock(NOW)
        client.app.state.approvals.now = lambda: client.app.state.clock()
        yield client, users, access, idp, register(client, ARNAV)


def join(client, token, signed_in=None):
    headers = bearer(signed_in) if signed_in else {}
    return client.post("/v1/join", json={"token": token}, headers=headers)


def test_joining_binds_the_sign_in_to_the_invited_person(joining):
    client, users, _, idp, passkey = joining
    link = token_for(client, invited(client, passkey))
    assert client.get("/v1/me", headers=bearer(idp.mint("sam"))).status_code == 401
    got = join(client, link, idp.mint("sam"))
    assert got.status_code == 200, got.text
    me = client.get("/v1/me", headers=bearer(idp.mint("sam"))).json()
    assert (me["display_name"], me["role"]) == ("Sam", "flatmate")


def test_an_account_already_bound_cannot_join_and_the_invite_stays_unused(joining):
    client, users, _, idp, passkey = joining
    bind(users, flatmate="marco")
    link = token_for(client, invited(client, passkey))
    assert join(client, link, idp.mint("marco")).status_code == 404
    assert join(client, link, idp.mint("sam")).status_code == 200


def test_a_used_invite_binds_nobody_else(joining):
    client, _, _, idp, passkey = joining
    link = token_for(client, invited(client, passkey))
    assert join(client, link, idp.mint("sam")).status_code == 200
    assert join(client, link, idp.mint("eve")).status_code == 404
    assert client.get("/v1/me", headers=bearer(idp.mint("eve"))).status_code == 401


def test_an_expired_invite_binds_nobody(joining):
    client, _, _, idp, passkey = joining
    link = token_for(client, invited(client, passkey))
    later(client, hours=25)
    assert join(client, link, idp.mint("sam")).status_code == 404
    assert client.get("/v1/me", headers=bearer(idp.mint("sam"))).status_code == 401


def test_a_bad_token_cannot_join(joining):
    client, _, _, idp, passkey = joining
    link = token_for(client, invited(client, passkey))
    assert join(client, link, idp.mint("sam", aud="x")).status_code == 401
    assert join(client, link, idp.mint("sam")).status_code == 200


def test_without_the_dev_login_joining_needs_a_sign_in(make_settings, monkeypatch):
    client, *_ = house(make_settings, monkeypatch)
    with client:
        assert join(client, "anything").status_code == 401


def test_the_same_name_cannot_be_claimed_by_joining_as_the_first_owner(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch, yeti_owner_email="arnav@example.test")
    with client:
        users.users = {k: u for k, u in users.users.items() if u.role != "owner"}
        owner_like = idp.mint("x", email="arnav@example.test", email_verified=True)
        assert join(client, "nothing", owner_like).status_code == 404
        assert not any(u.role == "owner" for u in users.users.values())


# --- leaving ----------------------------------------------------------------------------------


@pytest.fixture
def leaver(make_settings, monkeypatch):
    client, users, access, idp = house(
        make_settings, monkeypatch, dev_login=True, hindsight_url="http://hindsight.test"
    )
    with client:
        bind(users, flatmate="marco", partner="priya", owner="arnav")
        marco = next(u for u in users.users.values() if u.role == "flatmate")
        priya = next(u for u in users.users.values() if u.role == "partner")
        access.backend.banks[f"person-{marco.id}"] = {f"d{n}": f"memory {n}" for n in range(450)}
        access.backend.banks[f"person-{priya.id}"] = {"p": "Priya's own"}

        async def notes():
            st = client.app.state
            await st.notes.add(marco, "my private plan", title="Plan", scope="personal")
            await st.notes.add(marco, "bins on Tuesday", scope="shared")
            await st.notes.add(priya, "Priya's shared note", scope="shared")
            await st.notes.add(priya, "Priya's secret", scope="personal")

        asyncio.run(notes())
        yield client, users, marco, bearer(idp.mint("marco")), idp


def export(client, token):
    return client.get("/v1/export", headers=token)


def test_a_removed_person_downloads_their_own_notes_and_memories(leaver):
    client, _, marco, token, _ = leaver
    remove_person(client, marco.id)
    got = export(client, token)
    assert got.status_code == 200, got.text
    assert got.headers["content-disposition"] == 'attachment; filename="yeti-export.json"'
    assert got.headers["cache-control"] == "no-store"
    body = got.json()
    assert sorted(n["body"] for n in body["notes"]) == ["bins on Tuesday", "my private plan"]
    assert len(body["memories"]) == 450  # every one, past the Memory screen's first page
    assert "Priya" not in json.dumps(body)


def test_nobody_else_gets_an_export_of_them(leaver):
    client, _, marco, token, idp = leaver
    remove_person(client, marco.id)
    for other in ("priya", "arnav"):
        got = export(client, bearer(idp.mint(other)))
        assert got.status_code == 404
    assert export(client, bearer(idp.mint("stranger"))).status_code == 401
    assert client.get("/v1/export", headers={"X-Dev-User": "flatmate"}).status_code == 401
    assert client.get("/v1/export").status_code == 401


def test_the_export_ends_after_seven_days_even_before_the_purge_runs(leaver):
    client, users, marco, token, _ = leaver
    remove_person(client, marco.id)
    _, removed_at = users.gone[marco.id]
    client.app.state.clock = FixedClock(removed_at + WAIT - timedelta(minutes=1))
    assert export(client, token).status_code == 200
    client.app.state.clock = FixedClock(removed_at + WAIT)
    assert export(client, token).status_code == 401


def test_a_memory_service_that_is_down_gives_no_half_export(leaver, monkeypatch):
    client, _, marco, token, _ = leaver
    remove_person(client, marco.id)

    async def down(*a, **kw):
        raise ConnectionError("hindsight")

    monkeypatch.setattr(client.app.state.memory.backend, "facts", down)
    assert export(client, token).status_code == 503


OPEN = {  # no person's sign-in: a webhook secret, a single-use state, the bot's token, or nothing
    "/healthz",
    "/v1/auth/config",
    "/v1/connect/google/callback",
    "/v1/webhooks/ha",
    "/v1/webhooks/ha/phone",
}


def test_a_removed_person_gets_401_on_every_route_but_the_export(leaver):
    """Walks the real route table, so a route added later is covered without anyone remembering."""
    client, _, marco, token, _ = leaver
    remove_person(client, marco.id)
    spec = client.app.openapi()["paths"]
    wrong = []
    for path, operations in spec.items():
        if path in OPEN or path.startswith(("/v1/dev/", "/v1/discord/bot")):
            continue
        url = path
        for name in ("request_id", "conversation_id", "note_id", "device_id", "person_id"):
            url = url.replace("{" + name + "}", "00000000-0000-0000-0000-000000000000")
        url = url.replace("{", "").replace("}", "")
        for method in operations:
            bodies = {
                "/v1/join": {"token": "t"},
                "/v1/discord/link": {"person_id": str(marco.id), "discord_name": "m"},
            }
            body = bodies.get(path, {})
            got = client.request(method.upper(), url, headers=token, json=body)
            want = 200 if path == "/v1/export" else 401
            if got.status_code not in (want,):
                wrong.append((method, path, got.status_code))
    assert wrong == [], str(wrong)


def test_an_open_live_stream_closes_once_they_are_removed(leaver):
    client, _, marco, token, _ = leaver
    ticket = client.post("/v1/events/ticket", headers=token).json()["ticket"]
    with client.websocket_connect(f"/v1/events?ticket={ticket}") as ws:
        assert ws.receive_json()["type"] == "ready"
        remove_person(client, marco.id)
        client.portal.call(client.app.state.live.emit, [marco.id], {"type": "proposal.created"})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401


def test_once_purged_the_account_is_nobody(leaver):
    client, users, marco, token, _ = leaver
    remove_person(client, marco.id)
    client.app.state.removal.clock = lambda: datetime.now(UTC) + WAIT + timedelta(days=1)
    assert asyncio.run(client.app.state.removal.purge_due()) == 1
    assert export(client, token).status_code == 401
    assert client.get("/v1/me", headers=token).status_code == 401
