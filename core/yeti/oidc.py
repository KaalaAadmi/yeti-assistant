"""Authentik access tokens, checked against the keys Authentik publishes (its JWKS).

Nothing the token says about how to check it is believed: the key is the published one with the
token's `kid`, the algorithm is that key's, and keys or key addresses inside a header are never
read."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx2
import jwt

log = logging.getLogger("yeti.signin")

LEEWAY = 60  # seconds of clock difference forgiven on exp, nbf and iat
REFETCH = 30  # at most one JWKS read in this many seconds, whatever asks and however it ends
KEEP = 3600  # the keys are read again after this, so one taken out of Authentik stops working
OLDEST = 86400  # and if they can't be read, the ones held are trusted no longer than this
LONGEST = 8192  # characters


class BadToken(Exception):
    pass


class IssuerDown(Exception):
    """No keys to check anything with: the issuer can't be reached."""


@dataclass(frozen=True)
class Claims:
    sub: str
    email: str | None
    email_verified: bool
    name: str | None
    auth_time: datetime | None  # when they signed in to Authentik; a refresh keeps it
    expires: datetime


def _algorithm(key: dict) -> str | None:
    if key.get("use", "sig") != "sig":
        return None
    if key.get("kty") == "RSA":
        return "RS256"
    if key.get("kty") == "EC" and key.get("crv") == "P-256":
        return "ES256"
    return None  # anything symmetric above all


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


class Verifier:
    def __init__(
        self,
        issuer: str,
        client_id: str,
        jwks_url: str | None = None,
        client: httpx2.AsyncClient | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.issuer, self.client_id, self.jwks_url = issuer, client_id, jwks_url
        self.client = client or httpx2.AsyncClient(trust_env=False, timeout=10)
        self.clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._read_at = self._tried_at = float("-inf")
        self._lock = asyncio.Lock()

    async def _get(self, url: str) -> dict:
        response = await self.client.get(url)
        response.raise_for_status()
        return response.json()

    async def _read(self) -> None:
        url = self.jwks_url
        if not url:
            found = await self._get(f"{self.issuer.rstrip('/')}/.well-known/openid-configuration")
            if found["issuer"] != self.issuer:
                raise ValueError("discovery names another issuer")
            url = found["jwks_uri"]
        keys = {}
        for key in (await self._get(url))["keys"]:
            if (algorithm := _algorithm(key)) and isinstance(key.get("kid"), str):
                try:
                    keys[key["kid"]] = jwt.PyJWK(key, algorithm=algorithm)
                except (jwt.PyJWTError, ValueError, TypeError, KeyError):
                    log.warning("Skipped a sign-in key that can't be read")
        self._keys, self._read_at = keys, self.clock()

    async def _key(self, kid: str) -> jwt.PyJWK:
        def stale() -> bool:
            return kid not in self._keys or self.clock() - self._read_at >= KEEP

        if stale():
            async with self._lock:
                if stale() and self.clock() - self._tried_at >= REFETCH:
                    self._tried_at = self.clock()
                    try:
                        await self._read()
                    except Exception:  # boundary: the keys already held stay in use
                        log.warning("Could not read the sign-in keys", exc_info=True)
        if self.clock() - self._read_at >= OLDEST:
            self._keys = {}
        if key := self._keys.get(kid):
            return key
        if not self._keys:
            raise IssuerDown
        raise BadToken

    async def verify(self, token: str, expired_ok: bool = False) -> Claims:
        """`expired_ok` is for the rate limit alone: who signed it, however long ago."""
        try:
            if len(token) > LONGEST:
                raise BadToken
            kid = jwt.get_unverified_header(token).get("kid")
            if not isinstance(kid, str):
                raise BadToken
            key = await self._key(kid)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=[key.algorithm_name],
                audience=self.client_id,
                issuer=self.issuer,
                leeway=LEEWAY,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub"],
                    "verify_exp": not expired_ok,
                },
            )
            # Authentik's ID tokens carry the same issuer and audience; only access tokens say azp.
            if claims.get("azp") != self.client_id or not claims["sub"]:
                raise BadToken
            signed_in = claims.get("auth_time")
            auth_time = None
            if type(signed_in) is int:
                auth_time = datetime.fromtimestamp(signed_in, UTC)
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError, OSError):
            raise BadToken from None
        return Claims(
            sub=claims["sub"],
            email=_text(claims.get("email")),
            email_verified=claims.get("email_verified") is True,
            name=_text(claims.get("name")) or _text(claims.get("preferred_username")),
            auth_time=auth_time,
            expires=datetime.fromtimestamp(claims["exp"], UTC),
        )
