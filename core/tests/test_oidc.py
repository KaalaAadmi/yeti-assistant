"""What core takes as proof of a sign-in: an Authentik access token and nothing else."""

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from tests.idp import CLIENT_ID, ISSUER, Idp
from yeti.oidc import BadToken, IssuerDown, Verifier


class Ticks:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make(idp: Idp, **over):
    clock = Ticks()
    kwargs = {"client": idp.client(), "clock": clock} | over
    return Verifier(ISSUER, CLIENT_ID, **kwargs), clock


async def test_a_good_access_token_gives_the_persons_claims():
    idp = Idp()
    verifier, _ = make(idp)
    got = await verifier.verify(
        idp.mint("s1", email="a@x.ie", email_verified=True, name="A B", auth_time=1234)
    )
    assert (got.sub, got.email, got.email_verified, got.name) == ("s1", "a@x.ie", True, "A B")
    assert got.auth_time.timestamp() == 1234


@pytest.mark.parametrize("claimed", ["true", 1, None])
async def test_email_verified_is_only_ever_the_boolean_true(claimed):
    idp = Idp()
    verifier, _ = make(idp)
    got = await verifier.verify(idp.mint("s1", email="a@x.ie", email_verified=claimed))
    assert got.email_verified is False


@pytest.mark.parametrize("claimed", [None, "1234", True])
async def test_auth_time_is_never_taken_from_iat(claimed):
    idp = Idp()
    verifier, _ = make(idp)
    assert (await verifier.verify(idp.mint("s1", auth_time=claimed))).auth_time is None


OTHER_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def soon(seconds: int) -> int:
    """From the moment the token is made: the suite runs long enough for a fixed time to age."""
    return int(time.time()) + seconds


# every token core must refuse, by name
BAD = {
    "wrong issuer": lambda i: i.mint("s", iss="https://evil.test/application/o/yeti/"),
    "issuer without its slash": lambda i: i.mint("s", iss=ISSUER.rstrip("/")),
    "wrong audience": lambda i: i.mint("s", aud="another-app", azp="another-app"),
    "audience list without ours": lambda i: i.mint("s", aud=["a", "b"]),
    "no audience": lambda i: i.mint("s", aud=None),
    "expired past the leeway": lambda i: i.mint("s", exp=soon(-90)),
    "no expiry": lambda i: i.mint("s", exp=None),
    "not yet valid": lambda i: i.mint("s", nbf=soon(120)),
    "issued in the future": lambda i: i.mint("s", iat=soon(120), exp=soon(900)),
    "no issued-at": lambda i: i.mint("s", iat=None),
    "no subject": lambda i: i.mint("s", sub=None),
    "empty subject": lambda i: i.mint(""),
    "number as subject": lambda i: i.mint("s", sub=7),
    "an ID token (no azp)": lambda i: i.mint("s", azp=None),
    "another client's azp": lambda i: i.mint("s", azp="another-app"),
    "alg none": lambda i: i.unsigned("s"),
    "HMAC with the public key": lambda i: i.forge_hmac("s"),
    "HMAC with any secret": lambda i: i.mint("s", key="x" * 64, alg="HS256"),
    "unknown kid": lambda i: i.mint("s", headers={"kid": "nope"}),
    "no kid": lambda i: i.mint("s", headers={"kid": None}),
    "another key under our kid": lambda i: i.mint("s", key=OTHER_RSA),
    "its own key embedded": lambda i: i.mint(
        "s",
        key=OTHER_RSA,
        headers={"kid": "mine", "jwk": Idp(key=OTHER_RSA, kid="mine").jwk()},
    ),
    "a key URL of its own": lambda i: i.mint(
        "s", key=OTHER_RSA, headers={"jku": "https://evil.test/jwks", "kid": "mine"}
    ),
    "RS512, not an allowed algorithm": lambda i: i.mint("s", alg="RS512"),
    "ES256 header on an RSA key": lambda i: i.mint(
        "s", key=ec.generate_private_key(ec.SECP256R1()), alg="ES256"
    ),
    "signature cut off": lambda i: i.mint("s").rsplit(".", 1)[0] + ".",
    "not a token": lambda i: "hello",
    "empty": lambda i: "",
    "huge": lambda i: i.mint("s", name="x" * 20000),
}


@pytest.mark.parametrize("name", BAD)
async def test_a_bad_token_is_refused(name):
    idp = Idp()
    verifier, _ = make(idp)
    await verifier.verify(idp.mint("s"))  # the keys are cached: refusals aren't a cold start
    with pytest.raises(BadToken):
        await verifier.verify(BAD[name](idp))


async def test_clock_skew_within_the_leeway_is_accepted():
    idp = Idp()
    verifier, _ = make(idp)
    await verifier.verify(idp.mint("s", exp=int(time.time()) - 30))
    await verifier.verify(idp.mint("s", iat=int(time.time()) + 30, nbf=int(time.time()) + 30))


async def test_es256_works_when_authentik_is_given_an_ec_key():
    idp = Idp(key=ec.generate_private_key(ec.SECP256R1()))
    verifier, _ = make(idp)
    assert (await verifier.verify(idp.mint("s"))).sub == "s"


async def test_hmac_and_encryption_keys_in_the_jwks_are_never_used():
    idp = Idp()
    idp.extra_keys = [
        {"kty": "oct", "kid": "sym", "k": "c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmU"},
        idp.jwk() | {"kid": "enc", "use": "enc"},
    ]
    verifier, _ = make(idp)
    for kid in ("sym", "enc"):
        with pytest.raises(BadToken):
            await verifier.verify(idp.mint("s", headers={"kid": kid}))


async def test_unknown_kids_cannot_make_core_hammer_the_issuer():
    idp = Idp()
    verifier, clock = make(idp)
    await verifier.verify(idp.mint("s"))
    for n in range(20):
        with pytest.raises(BadToken):
            await verifier.verify(idp.mint("s", headers={"kid": f"random-{n}"}))
    assert idp.fetches == 1
    clock.now += 31
    with pytest.raises(BadToken):
        await verifier.verify(idp.mint("s", headers={"kid": "random"}))
    assert idp.fetches == 2


async def test_a_new_signing_key_is_picked_up_and_a_removed_one_ages_out():
    idp = Idp()
    verifier, clock = make(idp)
    old = idp.mint("s")
    await verifier.verify(old)
    idp.key, idp.kid = OTHER_RSA, "k2"
    clock.now += 31
    await verifier.verify(idp.mint("s"))
    with pytest.raises(BadToken):
        await verifier.verify(old)  # k1 left the set at that fetch
    idp.key, idp.kid = rsa.generate_private_key(public_exponent=65537, key_size=2048), "k3"
    removed = Idp(key=OTHER_RSA, kid="k2").mint("s")
    await verifier.verify(removed)  # still cached
    clock.now += 3601
    with pytest.raises(BadToken):
        await verifier.verify(removed)


async def test_an_unreachable_issuer_is_not_a_bad_token_and_cached_keys_go_on_working():
    idp = Idp()
    idp.down = True
    verifier, clock = make(idp)
    with pytest.raises(IssuerDown):
        await verifier.verify(idp.mint("s"))
    idp.down = False
    clock.now += 31
    await verifier.verify(idp.mint("s"))
    idp.down = True
    clock.now += 3601
    await verifier.verify(idp.mint("s"))


async def test_the_keys_can_come_from_an_internal_address():
    idp = Idp()
    verifier, _ = make(idp, jwks_url=f"{ISSUER}jwks/")
    await verifier.verify(idp.mint("s"))


async def test_discovery_that_names_another_issuer_is_not_trusted():
    idp = Idp()
    idp.issuer = "https://auth.test/application/o/yeti/"
    verifier = Verifier(ISSUER.rstrip("/"), CLIENT_ID, client=idp.client())
    with pytest.raises(IssuerDown):
        await verifier.verify(idp.mint("s", iss=ISSUER.rstrip("/")))


async def test_the_test_issuers_pkce_flow_ends_in_a_token_core_accepts():
    idp = Idp()
    verifier, _ = make(idp)
    secret = "v" * 50
    challenge = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).rstrip(b"=")
    base = ISSUER.rstrip("/")
    async with idp.client() as http:
        query = {
            "client_id": CLIENT_ID,
            "redirect_uri": "http://app.test/cb",
            "code_challenge": challenge.decode(),
            "login_hint": "s9",
            "scope": "openid offline_access",
            "state": "st",
        }
        sent = await http.get(f"{base}/authorize", params=query)
        code = parse_qs(urlparse(sent.headers["location"]).query)["code"][0]
        form = {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": code,
            "redirect_uri": "http://app.test/cb",
        }
        got = await http.post(f"{base}/token", data=form | {"code_verifier": secret})
        assert (await verifier.verify(got.json()["access_token"])).sub == "s9"
        again = await http.post(f"{base}/token", data=form | {"code_verifier": secret})
        assert again.status_code == 400  # a code is used once
        refresh = {"grant_type": "refresh_token", "client_id": CLIENT_ID}
        refresh["refresh_token"] = got.json()["refresh_token"]
        fresh = await http.post(f"{base}/token", data=refresh)
        first, second = (
            jwt.decode(r.json()["access_token"], options={"verify_signature": False})
            for r in (got, fresh)
        )
        assert first["auth_time"] == second["auth_time"]
        assert (await http.post(f"{base}/token", data=refresh)).status_code == 400


async def test_a_key_the_issuer_no_longer_offers_is_not_trusted_for_ever():
    """Mutation: drop OLDEST. With the issuer down, a withdrawn key would verify for good."""
    idp, now = Idp(), [0.0]
    check = Verifier(idp.issuer, idp.client_id, client=idp.client(), clock=lambda: now[0])
    assert await check.verify(idp.mint("a", exp=soon(3600)))
    idp.down = True
    now[0] = 3600 * 23
    assert await check.verify(idp.mint("a", exp=soon(3600)))  # a short outage signs nobody out
    now[0] = 3600 * 25
    with pytest.raises(IssuerDown):
        await check.verify(idp.mint("a", exp=soon(3600)))


async def test_one_bad_key_in_the_list_does_not_spoil_the_others():
    idp = Idp()
    idp.extra_keys = [{"kty": "RSA", "kid": "broken", "use": "sig", "n": "!!", "e": "AQAB"}]
    check = Verifier(idp.issuer, idp.client_id, client=idp.client())
    assert (await check.verify(idp.mint("a", exp=soon(3600)))).sub == "a"
