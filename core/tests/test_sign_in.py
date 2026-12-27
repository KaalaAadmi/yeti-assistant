"""Sign-in through the real routes: who a token is, who the first owner is, and what is refused."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.idp import Idp
from tests.memory import boot
from tests.test_oidc import BAD
from yeti.auth import User

OWNER_EMAIL = "arnav@example.test"
CADDY = "172.20.0.5"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def fresh_house(make_settings, monkeypatch, idp=None, **over):
    """Production with nobody in it yet."""
    idp = idp or Idp()
    over.setdefault("yeti_owner_email", OWNER_EMAIL)
    over = {
        "yeti_env": "production",
        "yeti_dev_login": False,
        "webauthn_rp_id": "yeti.example",
        "webauthn_origin": "https://yeti.example",
    } | over
    client, users, access = boot(make_settings, monkeypatch, idp=idp, **over)
    return client, users, idp


def house(make_settings, monkeypatch, dev_login=False, **over):
    """The four dev people, each bound to a `sub`, signing in with real tokens."""
    idp = Idp()
    client, users, access = boot(
        make_settings, monkeypatch, idp=idp, yeti_dev_login=dev_login, **over
    )
    return client, users, access, idp


def bind(users, **subs) -> None:
    for role, sub in subs.items():
        users.subs[sub] = next(u.id for u in users.users.values() if u.role == role)


def owner_token(idp, sub="arnav-sub", **over):
    return idp.mint(sub, **{"email": OWNER_EMAIL, "email_verified": True, "name": "Arnav B"} | over)


def me(client, token, **headers):
    return client.get("/v1/me", headers=bearer(token) | headers)


def test_the_person_is_whoever_the_sub_is_bound_to(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, flatmate="marco-sub", owner="arnav-sub")
        got = me(client, idp.mint("marco-sub", email=OWNER_EMAIL, email_verified=True))
        assert (got.status_code, got.json()["role"]) == (200, "flatmate")
        assert client.get("/v1/people", headers=bearer(idp.mint("marco-sub"))).status_code == 403
        assert client.get("/v1/people", headers=bearer(idp.mint("arnav-sub"))).status_code == 200


def test_a_valid_token_for_nobody_is_401_and_makes_nobody(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        before = dict(users.users)
        assert me(client, idp.mint("stranger", email="x@y.z")).status_code == 401
        assert users.users == before


@pytest.mark.parametrize("name", BAD)
def test_every_bad_token_gets_401(make_settings, monkeypatch, name):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, owner="s")  # the sub the bad tokens name: only the token is wrong
        assert me(client, idp.mint("s")).status_code == 200
        assert me(client, BAD[name](idp)).status_code == 401


@pytest.mark.parametrize("name", BAD)
def test_a_bad_token_never_falls_back_to_the_dev_login(make_settings, monkeypatch, name):
    client, _, _, idp = house(make_settings, monkeypatch, dev_login=True)
    with client:
        assert me(client, BAD[name](idp), **{"X-Dev-User": "owner"}).status_code == 401


@pytest.mark.parametrize("header", ["", "Basic abc", "Bearer", "Bearer ", "token"])
def test_any_authorization_header_that_is_no_token_is_refused(make_settings, monkeypatch, header):
    client, _, _, _ = house(make_settings, monkeypatch, dev_login=True)
    with client:
        got = client.get("/v1/me", headers={"Authorization": header, "X-Dev-User": "owner"})
        assert got.status_code == 401


def test_keys_that_cannot_be_read_are_503_everywhere_never_a_pass(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, owner="s")
        idp.down = True
        assert me(client, idp.mint("s")).status_code == 503
        assert client.get("/v1/system", headers=bearer(idp.mint("s"))).status_code == 503


def test_an_apps_token_reaches_chat_and_the_live_ticket(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, partner="p")
        token = bearer(idp.mint("p"))
        assert client.post("/v1/chat", json={"message": "hi"}, headers=token).status_code == 200
        assert client.post("/v1/events/ticket", headers=token).status_code == 200


def test_hidden_owner_routes_stay_hidden_from_others(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, flatmate="m")
        assert client.get("/v1/system", headers=bearer(idp.mint("m"))).status_code == 404
        assert client.get("/v1/system", headers=bearer(idp.mint("who"))).status_code == 404


def test_the_web_app_may_send_its_token_across_origins(make_settings, monkeypatch):
    client, *_ = house(make_settings, monkeypatch, yeti_allowed_origins=["http://localhost:3000"])
    with client:
        ask = {
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        }
        assert client.options("/v1/me", headers=ask).status_code == 200


# --- the first owner --------------------------------------------------------------------------


def test_the_first_verified_owner_email_from_the_tailnet_is_the_owner(make_settings, monkeypatch):
    client, users, idp = fresh_house(make_settings, monkeypatch)
    with client:
        assert users.users == {}
        got = me(client, owner_token(idp, email="  Arnav@Example.TEST "))
        assert (got.status_code, got.json()["role"], got.json()["display_name"]) == (
            200,
            "owner",
            "Arnav B",
        )
        assert me(client, owner_token(idp)).status_code == 200
        assert len(users.users) == 1


@pytest.mark.parametrize(
    "claims",
    [
        {"email_verified": False},
        {"email_verified": "true"},
        {"email_verified": None},
        {"email": None},
        {"email": "someone@else.test"},
    ],
)
def test_no_owner_without_a_verified_matching_email(make_settings, monkeypatch, claims, caplog):
    client, users, idp = fresh_house(make_settings, monkeypatch)
    with client:
        assert me(client, owner_token(idp, **claims)).status_code == 401
        assert users.users == {}
        assert "not made the first owner" in caplog.text and OWNER_EMAIL not in caplog.text


@pytest.mark.parametrize("peer", ["8.8.8.8", "192.168.1.20", "127.0.0.1", "testclient"])
def test_no_owner_from_outside_the_tailnet(make_settings, monkeypatch, peer):
    client, users, idp = fresh_house(make_settings, monkeypatch, peer=peer)
    with client:
        got = me(client, owner_token(idp), **{"X-Forwarded-For": "100.64.0.1"})  # forged
        assert got.status_code == 401
        assert users.users == {}


def test_behind_caddy_the_address_caddy_saw_is_what_counts(make_settings, monkeypatch):
    client, users, idp = fresh_house(
        make_settings, monkeypatch, peer=CADDY, yeti_trusted_proxy=CADDY
    )
    with client:
        outside = {"X-Forwarded-For": "100.64.0.1, 8.8.8.8"}
        assert me(client, owner_token(idp), **outside).status_code == 401
        assert me(client, owner_token(idp)).status_code == 401  # Caddy itself is no tailnet
        inside = {"X-Forwarded-For": "100.101.102.103"}
        assert me(client, owner_token(idp), **inside).status_code == 200


def test_with_an_owner_the_same_email_makes_nobody(make_settings, monkeypatch):
    client, users, idp = fresh_house(make_settings, monkeypatch)
    with client:
        assert me(client, owner_token(idp)).status_code == 200
        assert me(client, owner_token(idp, sub="a-second-account")).status_code == 401
        assert len(users.users) == 1


def test_after_that_only_the_sub_counts(make_settings, monkeypatch):
    client, users, idp = fresh_house(make_settings, monkeypatch)
    with client:
        assert me(client, owner_token(idp)).status_code == 200
        changed = owner_token(idp, email="new@example.test", email_verified=False)
        got = me(client, changed, **{"X-Forwarded-For": "8.8.8.8"})
        assert (got.status_code, got.json()["role"]) == (200, "owner")


def test_a_house_with_an_owner_already_needs_no_owner_email(make_settings, monkeypatch):
    client, users, idp = fresh_house(make_settings, monkeypatch)
    owner = User(uuid4(), "Arnav", "owner")
    users.users[owner.id] = owner
    with client:
        assert me(client, owner_token(idp)).status_code == 401


def test_a_tunnel_request_never_claims_the_house_even_with_a_tailnet_address(
    make_settings, monkeypatch
):
    client, users, idp = fresh_house(make_settings, monkeypatch, yeti_trusted_proxy=CADDY)
    with client:
        client = TestClient(client.app, client=(CADDY, 1))
        forwarded = {"X-Forwarded-For": "100.64.0.1"}
        got = me(client, owner_token(idp), **forwarded | {"CF-Connecting-IP": "203.0.113.7"})
        assert got.status_code == 401 and not users.users
        assert me(client, owner_token(idp), **forwarded).status_code == 200
