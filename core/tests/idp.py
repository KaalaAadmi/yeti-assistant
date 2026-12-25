"""A small OpenID issuer that behaves like Authentik where YETI cares: discovery, JWKS, authorize
and token with PKCE, and access tokens shaped like Authentik's (`azp`, `uid`, `scope`,
`auth_time`). It can also mint every token core must refuse.

As a script, for the apps' sign-in (S2): `uv run python -m tests.idp` serves it on
127.0.0.1:9100. `/authorize?login_hint=<sub>` signs that person in with no password; with no hint
it lists them. Never anywhere but a developer's machine."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from html import escape
from typing import Annotated
from urllib.parse import urlencode

import httpx2
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

ISSUER = "https://auth.test/application/o/yeti/"  # Authentik's shape, trailing slash and all
CLIENT_ID = "yeti-test-client"
ACCESS_SECONDS = 600

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Idp:
    def __init__(self, issuer: str = ISSUER, client_id: str = CLIENT_ID, key=None, kid="k1"):
        self.issuer, self.client_id = issuer, client_id
        self.key, self.kid = key or RSA_KEY, kid
        self.fetches = 0  # JWKS reads, for the rate limit's test
        self.down = False
        self.extra_keys: list[dict] = []
        self.codes: dict[str, dict] = {}
        self.refresh_tokens: dict[str, tuple[str, int]] = {}  # token -> (sub, auth_time)
        self.people = ("owner-sub", "partner-sub", "flatmate-sub", "guest-sub")  # the picker's

    @property
    def alg(self) -> str:
        return "ES256" if isinstance(self.key, ec.EllipticCurvePrivateKey) else "RS256"

    def jwk(self) -> dict:
        algorithm = jwt.get_algorithm_by_name(self.alg)
        public = algorithm.to_jwk(self.key.public_key(), as_dict=True)
        return public | {"kid": self.kid, "use": "sig", "alg": self.alg}

    def public_pem(self) -> bytes:
        return self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    def claims(self, sub: str, /, **over) -> dict:
        """An access token's claims. A value of None takes that claim out."""
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "aud": self.client_id,
            "azp": self.client_id,
            "sub": sub,
            "iat": now,
            "exp": now + ACCESS_SECONDS,
            "auth_time": now,
            "uid": secrets.token_hex(8),
            "scope": "openid email profile",
        } | over
        return {k: v for k, v in claims.items() if v is not None}

    def mint(self, sub: str, /, *, key=None, alg=None, headers=None, **over) -> str:
        head = {"kid": self.kid} | (headers or {})
        head = {k: v for k, v in head.items() if v is not None}
        return jwt.encode(self.claims(sub, **over), key or self.key, alg or self.alg, headers=head)

    def forge_hmac(self, sub: str) -> str:
        """HS256 with the public key as the secret. PyJWT refuses to make one, so by hand."""
        head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": self.kid}).encode())
        body = b64(json.dumps(self.claims(sub)).encode())
        signed = f"{head}.{body}".encode()
        return f"{head}.{body}.{b64(hmac.new(self.public_pem(), signed, hashlib.sha256).digest())}"

    def unsigned(self, sub: str) -> str:
        head = b64(json.dumps({"alg": "none", "typ": "JWT", "kid": self.kid}).encode())
        return f"{head}.{b64(json.dumps(self.claims(sub)).encode())}."

    def client(self) -> httpx2.AsyncClient:
        """What core's verifier fetches discovery and keys with, in a test: no network."""
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app()))

    def app(self) -> FastAPI:
        app = FastAPI()
        # a browser reads discovery and the token answer from another origin
        app.add_middleware(
            CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
        )
        base = self.issuer.rstrip("/")
        path = "/" + base.split("/", 3)[3] if base.count("/") > 2 else ""

        def up() -> None:
            if self.down:
                raise HTTPException(503, "down")

        @app.get(f"{path}/.well-known/openid-configuration")
        def discovery() -> dict:
            up()
            return {
                "issuer": self.issuer,
                "jwks_uri": f"{base}/jwks/",
                "authorization_endpoint": f"{base}/authorize",
                "token_endpoint": f"{base}/token",
                "revocation_endpoint": f"{base}/revoke",
                "code_challenge_methods_supported": ["S256"],
                "id_token_signing_alg_values_supported": [self.alg],
            }

        @app.get(f"{path}/jwks/")
        def jwks() -> dict:
            self.fetches += 1
            up()
            return {"keys": [self.jwk(), *self.extra_keys]}

        @app.get(f"{path}/authorize", response_model=None)
        def authorize(
            request: Request,
            client_id: str,
            redirect_uri: str,
            code_challenge: str,
            login_hint: str = "",
            code_challenge_method: str = "S256",
            response_type: str = "code",
            scope: str = "",
            state: str = "",
            nonce: str = "",
        ) -> RedirectResponse | HTMLResponse:
            if client_id != self.client_id or response_type != "code":
                raise HTTPException(400, "bad request")
            if code_challenge_method != "S256":
                raise HTTPException(400, "S256 only")
            if not login_hint:  # a person at a browser: who are you?
                links = "".join(
                    f'<p><a href="{escape(str(request.url))}&amp;login_hint={who}">{who}</a></p>'
                    for who in self.people
                )
                return HTMLResponse(f"<h1>Test sign-in</h1>{links}")
            code = secrets.token_urlsafe(24)
            self.codes[code] = {
                "sub": login_hint,
                "challenge": code_challenge,
                "redirect_uri": redirect_uri,
                "nonce": nonce,
                "offline": "offline_access" in scope.split(),
            }
            sep = "&" if "?" in redirect_uri else "?"
            query = urlencode({"code": code, "state": state})
            return RedirectResponse(f"{redirect_uri}{sep}{query}", status_code=302)

        @app.post(f"{path}/token", response_model=None)
        def token(
            grant_type: Annotated[str, Form()],
            client_id: Annotated[str, Form()],
            code: Annotated[str, Form()] = "",
            code_verifier: Annotated[str, Form()] = "",
            redirect_uri: Annotated[str, Form()] = "",
            refresh_token: Annotated[str, Form()] = "",
        ) -> dict | JSONResponse:
            refused = JSONResponse({"error": "invalid_grant"}, status_code=400)
            if client_id != self.client_id:
                return refused
            nonce, offline = "", True
            if grant_type == "authorization_code":
                got = self.codes.pop(code, None)  # one use
                if got is None or got["redirect_uri"] != redirect_uri:
                    return refused
                if b64(hashlib.sha256(code_verifier.encode()).digest()) != got["challenge"]:
                    return refused
                sub, auth_time = got["sub"], int(time.time())
                nonce, offline = got["nonce"], got["offline"]
            elif grant_type == "refresh_token" and refresh_token in self.refresh_tokens:
                # replaced at each use, and `auth_time` stays the original sign-in's
                sub, auth_time = self.refresh_tokens.pop(refresh_token)
            else:
                return refused
            answer = {
                "access_token": self.mint(sub, auth_time=auth_time),
                # an ID token says who signed in, to the app. No `azp`: core refuses it
                "id_token": self.mint(
                    sub, auth_time=auth_time, azp=None, uid=None, scope=None, nonce=nonce or None
                ),
                "token_type": "Bearer",
                "expires_in": ACCESS_SECONDS,
            }
            if offline:
                new = secrets.token_urlsafe(32)
                self.refresh_tokens[new] = (sub, auth_time)
                answer["refresh_token"] = new
            return answer

        @app.post(f"{path}/revoke")
        def revoke(token: Annotated[str, Form()]) -> dict:
            self.refresh_tokens.pop(token, None)
            return {}

        return app


if __name__ == "__main__":
    import uvicorn

    idp = Idp(issuer="http://127.0.0.1:9100/application/o/yeti/")
    print(f"OIDC_ISSUER_URL={idp.issuer}\nOIDC_CLIENT_ID={idp.client_id}")
    uvicorn.run(idp.app(), host="127.0.0.1", port=9100)
