"""Arnav's Wardrobe Engine (`docs/wardrobe-engine-api.md`). The Engine reads Immich, keeps the
catalogue, the photos, the wear log and the verdicts, and does the choosing. YETI stores none of it
and sends it no photo of his clothes. Its words are data: errors become fixed safe sentences."""

import logging
import re
from collections.abc import Callable

import httpx2

from yeti.connectors.base import ConnectorError, Refused
from yeti.credentials import Credential

log = logging.getLogger(__name__)

HttpOpener = Callable[[], httpx2.AsyncClient]
ID = re.compile(r"[A-Za-z0-9-]{1,40}")
FILE = re.compile(r"[A-Za-z0-9_-]{1,80}\.png")
TIMEOUT = 300  # its local models answer in minutes, not seconds
READ_ONLY = "The wardrobe is read-only here."
FAILED = "The Wardrobe Engine couldn't do that."


class Missing(ConnectorError):
    """The Engine has no such item, check or picture."""


def segment(value: object, shape: re.Pattern = ID) -> str:
    """One path segment of ours, never a slash or a dot-dot from a request."""
    text = str(value)
    if not shape.fullmatch(text):
        raise Missing("No such thing in the wardrobe.")
    return text


class Engine:
    def __init__(self, open_http: HttpOpener, *, fake: bool, can_write: bool = True):
        self._open, self.fake, self.can_write = open_http, fake, can_write

    @classmethod
    def live(cls, cred: Credential, *, can_write: bool) -> "Engine":
        return cls(
            lambda: httpx2.AsyncClient(
                base_url=cred.base_url or "",
                headers={"Authorization": f"Bearer {cred.secret}"},
                timeout=TIMEOUT,
                trust_env=False,
            ),
            fake=False,
            can_write=can_write,
        )

    async def _send(self, method: str, path: str, bad_request: str = "", **kw) -> httpx2.Response:
        if method != "GET" and not self.can_write:
            raise Refused(READ_ONLY)
        try:
            async with self._open() as http:
                res = await http.request(method, path, **kw)
        except httpx2.HTTPError as err:
            log.warning("wardrobe unreachable: %s", type(err).__name__)  # never the message
            raise ConnectorError("I can't reach the Wardrobe Engine.") from err
        if res.status_code == 404:
            raise Missing("The Wardrobe Engine doesn't have that.")
        if res.status_code == 400 and bad_request:
            raise Refused(bad_request)
        if res.status_code >= 400:
            log.warning("wardrobe said %s to %s", res.status_code, method)
            raise ConnectorError(FAILED)
        return res

    async def _json(self, method: str, path: str, **kw):
        res = await self._send(method, path, **kw)
        try:
            return res.json()
        except ValueError as err:
            raise ConnectorError(FAILED) from err

    async def _image(self, path: str, **kw) -> tuple[bytes, str]:
        res = await self._send("GET", path, **kw)
        kind = res.headers.get("content-type", "").split(";")[0]
        if kind not in ("image/png", "image/jpeg"):
            raise ConnectorError(FAILED)
        return res.content, kind

    # --- items ---------------------------------------------------------------------------------

    async def sync(self) -> dict:
        return await self._json("POST", "/sync")

    async def catalogue(self, status: str = "active,out,pending") -> list[dict]:
        got = await self._json("GET", "/catalogue", params={"format": "json", "status": status})
        return got["items"]

    async def patch(self, item_id: str, body: dict) -> dict:
        return await self._json("PATCH", f"/items/{segment(item_id)}", json=body)

    async def resolve(self, item_id: str, body: dict) -> dict:
        return await self._json("POST", f"/items/{segment(item_id)}/resolve", json=body)

    async def photo(self, item_id: str, kind: str) -> tuple[bytes, str]:
        return await self._image(f"/items/{segment(item_id)}/photo", params={"kind": kind})

    async def collage(self, file: str) -> tuple[bytes, str]:
        return await self._image(f"/files/collages/{segment(file, FILE)}")

    # --- outfits and wears ---------------------------------------------------------------------

    async def outfits(self, body: dict) -> dict:
        return await self._json("POST", "/outfits", json=body)

    async def another(self, set_id: object) -> dict:
        return await self._json("POST", f"/outfits/{segment(set_id)}/another")

    async def outfit_sets(self, limit: int = 20) -> list[dict]:
        return (await self._json("GET", "/outfit-sets", params={"limit": limit}))["sets"]

    async def wear(self, body: dict) -> dict:
        return await self._json("POST", "/wears", json=body)

    # --- buy or skip ---------------------------------------------------------------------------

    async def buy_check(self, body: dict) -> dict:
        return await self._json("POST", "/buy-check", json=body)

    async def second_opinion(self, check_id: object) -> dict:
        """The one call that reaches a cloud model. Only Arnav's own tap may get here."""
        got = await self._json(
            "POST",
            f"/buy-check/{segment(check_id)}/second-opinion",
            bad_request="That check is too old for a second opinion. Run the buy check again.",
        )
        return {**(got.get("review") or {}), "requested_at": got.get("requested_at")}

    async def decision(self, check_id: object, body: dict) -> dict:
        return await self._json("POST", f"/buy-check/{segment(check_id)}/decision", json=body)

    async def buy_checks(self, limit: int = 20) -> list[dict]:
        return (await self._json("GET", "/buy-checks", params={"limit": limit}))["checks"]
