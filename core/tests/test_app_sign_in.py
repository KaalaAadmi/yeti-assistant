"""What the apps' sign-in asks of core, and the test issuer they sign in against."""

import hashlib
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import jwt
from fastapi.testclient import TestClient

from tests.idp import CLIENT_ID, ISSUER, Idp, b64
from tests.memory import boot
from tests.test_sign_in import bearer, bind, house

BACK = "http://localhost:3000/auth"


def test_the_apps_learn_how_to_sign_in_without_being_signed_in(make_settings, monkeypatch):
    client, *_ = house(make_settings, monkeypatch)
    with client:
        got = client.get("/v1/auth/config").json()
        assert got == {"dev_login": False, "issuer": ISSUER, "client_id": CLIENT_ID}
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        got = client.get("/v1/auth/config").json()
        assert got == {"dev_login": True, "issuer": None, "client_id": None}


def test_only_the_persons_own_token_learns_why_it_is_refused(make_settings, monkeypatch):
    client, users, access, idp = house(make_settings, monkeypatch)
    with client:
        bind(users, flatmate="marco-sub")
        stranger = client.get("/v1/me", headers=bearer(idp.mint("nobody")))
        assert (stranger.status_code, stranger.headers["x-yeti-account"]) == (401, "unknown")
        bad = client.get("/v1/me", headers=bearer(idp.mint("marco-sub", aud="other")))
        assert bad.status_code == 401 and "x-yeti-account" not in bad.headers
        marco = users.subs["marco-sub"]
        users.gone[marco] = (users.users.pop(marco), datetime.now(UTC))
        gone = client.get("/v1/me", headers=bearer(idp.mint("marco-sub")))
        assert (gone.status_code, gone.headers["x-yeti-account"]) == (401, "removed")


def sign_in(idp: Idp, scope="openid offline_access", **authorize):
    issuer = TestClient(idp.app(), base_url="https://auth.test")
    base = "/application/o/yeti"
    verifier = "v" * 64
    challenge = b64(hashlib.sha256(verifier.encode()).digest())
    asked = {
        "client_id": CLIENT_ID,
        "redirect_uri": BACK,
        "code_challenge": challenge,
        "scope": scope,
        "login_hint": "s",
        "nonce": "n-1",
        "state": "st",
    } | authorize
    went = issuer.get(f"{base}/authorize", params=asked, follow_redirects=False)
    code = parse_qs(urlparse(went.headers["location"]).query)["code"][0]
    body = {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": BACK,
    }
    return issuer, base, issuer.post(f"{base}/token", data=body).json()


def test_the_test_issuer_gives_an_id_token_core_refuses_as_a_bearer(make_settings, monkeypatch):
    client, users, _, idp = house(make_settings, monkeypatch)
    _, _, got = sign_in(idp)
    claims = jwt.decode(got["id_token"], options={"verify_signature": False})
    assert (claims["nonce"], claims["aud"], claims["sub"]) == ("n-1", CLIENT_ID, "s")
    assert "azp" not in claims
    with client:
        bind(users, owner="s")
        assert client.get("/v1/me", headers=bearer(got["id_token"])).status_code == 401
        assert client.get("/v1/me", headers=bearer(got["access_token"])).status_code == 200


def test_the_test_issuer_rotates_refresh_tokens_and_revokes_them():
    idp = Idp()
    issuer, base, got = sign_in(idp)
    use = {"grant_type": "refresh_token", "client_id": CLIENT_ID}
    first = got["refresh_token"]
    second = issuer.post(f"{base}/token", data=use | {"refresh_token": first}).json()
    reused = issuer.post(f"{base}/token", data=use | {"refresh_token": first})
    assert (reused.status_code, reused.json()) == (400, {"error": "invalid_grant"})
    token = second["refresh_token"]
    body = {"token": token, "client_id": CLIENT_ID}
    assert issuer.post(f"{base}/revoke", data=body).status_code == 200
    assert issuer.post(f"{base}/token", data=use | {"refresh_token": token}).status_code == 400


def test_the_test_issuer_gives_no_refresh_token_unasked_and_offers_the_people():
    idp = Idp()
    _, _, got = sign_in(idp, scope="openid")
    assert "refresh_token" not in got
    issuer = TestClient(idp.app(), base_url="https://auth.test")
    page = issuer.get(
        "/application/o/yeti/authorize",
        params={"client_id": CLIENT_ID, "redirect_uri": BACK, "code_challenge": "c"},
    )
    assert "login_hint=owner-sub" in page.text
