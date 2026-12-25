"""Invites: only Arnav, approved on his device; one use, 24 hours; nobody made until used."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from tests.memory import boot
from tests.test_chat import Models
from tests.test_permissions import ARNAV, JESS, MARCO, PRIYA, decide, pending, register
from yeti.clock import FixedClock

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
NEW = {"display_name": "Sam", "role": "flatmate", "grants": ["shared_lists"]}


@pytest.fixture
def house(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        client.app.state.chat.clock = client.app.state.clock = FixedClock(NOW)
        client.app.state.approvals.now = lambda: client.app.state.clock()
        yield client, users, access, register(client, ARNAV)


def later(client, **kw):
    client.app.state.clock = FixedClock(NOW + timedelta(**kw))


def approve(client, passkey, response):
    assert response.status_code == 200, response.text
    done = decide(client, ARNAV, response.json()["approval_id"], passkey)
    assert done.status_code == 200, done.text


def invited(client, passkey, body=NEW) -> str:
    approve(client, passkey, client.post("/v1/people/invites", json=body, headers=ARNAV))
    return client.get("/v1/people/invites", headers=ARNAV).json()[-1]["id"]


def token_for(client, invite) -> str:
    got = client.post(f"/v1/people/invites/{invite}/link", headers=ARNAV)
    assert got.status_code == 200, got.text
    assert got.json()["qr"].startswith("data:image/png;base64,")
    base, token = got.json()["url"].split("/join#")
    assert base == "http://localhost:3000"
    return token


def join(client, token):
    return client.post("/v1/join", json={"token": token})


def names(client):
    return [p["display_name"] for p in client.get("/v1/dev/users").json()]


def test_nothing_exists_until_arnav_approves_and_no_person_until_it_is_used(house):
    client, _, access, passkey = house
    asked = client.post("/v1/people/invites", json=NEW, headers=ARNAV)
    assert asked.json()["approval_id"]
    assert client.get("/v1/people/invites", headers=ARNAV).json() == []
    (waiting,) = pending(client, ARNAV)
    assert all(word in waiting["summary"] for word in ("Sam", "flatmate", "shared lists"))
    assert waiting["category"] == "people"
    approve(client, passkey, asked)
    (row,) = client.get("/v1/people/invites", headers=ARNAV).json()
    assert row["display_name"] == "Sam" and row["grants"] == ["shared_lists"]
    assert datetime.fromisoformat(row["expires_at"]) == NOW + timedelta(hours=24)
    assert "Sam" not in names(client) and access.calls[-1]["server"] == "people"


def test_the_token_is_kept_only_as_a_hash(house):
    client, _, access, passkey = house
    token = token_for(client, invited(client, passkey))
    (row,) = access.invite_rows.values()
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    kept = (
        json.dumps(
            [access.calls, access.idempotency if hasattr(access, "idempotency") else {}],
            default=str,
        )
        + str([a.action for a in access.approvals.values()])
        + str(access.invite_rows)
    )
    assert token not in kept


def test_a_link_works_once_and_makes_the_person_with_the_role_and_grants(house):
    client, _, access, passkey = house
    token = token_for(client, invited(client, passkey))
    got = join(client, token)
    assert got.json() == {"display_name": "Sam", "role": "flatmate"}
    (sam,) = [
        p for p in client.get("/v1/people", headers=ARNAV).json() if p["display_name"] == "Sam"
    ]
    assert sam["grants"] == ["shared_lists"]
    assert join(client, token).status_code == 404 and names(client).count("Sam") == 1
    assert client.get("/v1/people/invites", headers=ARNAV).json() == []


def test_every_dead_link_gets_the_same_refusal(house):
    client, _, _, passkey = house
    used = token_for(client, invited(client, passkey))
    join(client, used)
    replaced_id = invited(client, passkey)
    replaced = token_for(client, replaced_id)
    live = token_for(client, replaced_id)
    cancelled_id = invited(client, passkey)
    cancelled = token_for(client, cancelled_id)
    approve(client, passkey, client.delete(f"/v1/people/invites/{cancelled_id}", headers=ARNAV))
    answers = [join(client, t) for t in (used, replaced, cancelled, "nonsense")]
    later(client, hours=24)
    answers.append(join(client, live))  # expired
    assert {a.status_code for a in answers} == {404}
    assert len({a.text for a in answers}) == 1


def test_a_new_link_never_extends_and_a_dead_invite_gets_none(house):
    client, _, access, passkey = house
    invite = invited(client, passkey)
    later(client, hours=23)
    token_for(client, invite)
    (row,) = access.invite_rows.values()
    assert row["expires_at"] == NOW + timedelta(hours=24)
    later(client, hours=25)
    assert client.post(f"/v1/people/invites/{invite}/link", headers=ARNAV).status_code == 404
    assert client.delete(f"/v1/people/invites/{invite}", headers=ARNAV).status_code == 404


def test_cancelling_a_used_invite_says_so_instead_of_succeeding(house):
    client, _, access, passkey = house
    invite = invited(client, passkey)
    token = token_for(client, invite)
    asked = client.delete(f"/v1/people/invites/{invite}", headers=ARNAV)
    join(client, token)
    approve(client, passkey, asked)
    assert access.approvals[list(access.approvals)[-1]].outcome == "failed"


@pytest.mark.parametrize("headers", [PRIYA, MARCO, JESS])
def test_nobody_else_can_invite_list_link_or_cancel(house, headers):
    client, _, _, passkey = house
    invite = invited(client, passkey)
    for method, url, body in (
        ("post", "/v1/people/invites", NEW),
        ("get", "/v1/people/invites", None),
        ("post", f"/v1/people/invites/{invite}/link", None),
        ("delete", f"/v1/people/invites/{invite}", None),
    ):
        got = client.request(method, url, json=body, headers=headers)
        assert got.status_code == 403, url
    assert len(client.get("/v1/people/invites", headers=ARNAV).json()) == 1


@pytest.mark.parametrize(
    "body", [NEW | {"role": "owner"}, NEW | {"grants": ["homelab"]}, NEW | {"display_name": ""}]
)
def test_an_owner_invite_or_an_ungrantable_area_is_refused(house, body):
    client, *_ = house
    assert client.post("/v1/people/invites", json=body, headers=ARNAV).status_code == 422


def test_the_model_has_no_invite_tool(house):
    client, *_ = house
    offered = set()

    async def look(messages, info):
        offered.update(t.name for t in info.function_tools)
        yield "ok"

    client.app.state.chat.models = Models(look)
    client.post("/v1/chat", json={"message": "invite Sam as a flatmate"}, headers=ARNAV)
    assert offered and not [t for t in offered if "invite" in t or "person" in t.lower()]


def test_adding_a_person_without_an_invite_is_a_development_route_only(house):
    client, *_ = house
    off = client.app.state.settings.model_copy(update={"yeti_dev_login": False})
    client.app.state.settings = off
    got = client.post("/v1/people", json={"display_name": "X", "role": "guest"}, headers=ARNAV)
    assert got.status_code == 404


def test_a_repeated_grant_or_a_padded_name_is_tidied_before_it_is_asked(house):
    """Twice the same grant would break the insert at join time, so the link would never work."""
    client, _, _, passkey = house
    body = {**NEW, "display_name": "  Sam ", "grants": ["shared_lists", "shared_lists"]}
    invited(client, passkey, body)
    (row,) = client.get("/v1/people/invites", headers=ARNAV).json()
    assert (row["display_name"], row["grants"]) == ("Sam", ["shared_lists"])
    blank = {**NEW, "display_name": "   "}
    assert client.post("/v1/people/invites", json=blank, headers=ARNAV).status_code == 422
