"""Sherpa, the household's media request service (`docs/sherpa-api.md`).

This is the only code that builds `for`, so no caller can forget who a request is for. A person with
no Discord account goes under their own `yeti_user_id`, never under Arnav. Errors become fixed safe
sentences, except a 422, which is Sherpa's own plain words for the person.
"""

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import httpx2

from yeti import policy
from yeti.connectors.base import ConnectorError, Refused
from yeti.credentials import Credential
from yeti.reach import reaches_others

if TYPE_CHECKING:
    from yeti.auth import User

log = logging.getLogger(__name__)

KINDS = ("movie", "series", "anime", "music", "book", "comic", "manga")
FORMATS = ("ebook", "audiobook")
HttpOpener = Callable[[], httpx2.AsyncClient]

NEEDS_FORMAT = "Is that the ebook or the audiobook?"
NO_REQUESTS = "Media requests are switched off here: Sherpa is read-only in this environment."
SAID_LIMIT = 300  # Sherpa's own words, kept short


class Said(ConnectorError):
    """Sherpa's own plain words for the person (its 422). The message is safe to show."""


class Sherpa:
    def __init__(
        self,
        open_http: HttpOpener,
        *,
        fake: bool,
        can_request: bool = True,
        owner_discord_id: str | None = None,
    ):
        self._open = open_http
        self.fake = fake
        self.can_request = can_request
        self._owner_discord_id = owner_discord_id

    @classmethod
    def live(
        cls, cred: Credential, *, can_request: bool, owner_discord_id: str | None = None
    ) -> "Sherpa":
        return cls(
            lambda: httpx2.AsyncClient(
                base_url=cred.base_url or "",
                headers={"Authorization": f"Bearer {cred.secret}"},
                timeout=15,
            ),
            fake=False,
            can_request=can_request,
            owner_discord_id=owner_discord_id,
        )

    # --- who ----------------------------------------------------------------------------------

    def discord_id(self, user: "User") -> int | None:
        raw = user.discord_id or (self._owner_discord_id if user.role == "owner" else None)
        return int(raw) if raw and raw.isdigit() else None

    def person(self, user: "User") -> dict:
        """The `for` object. Always sent."""
        who: dict[str, Any] = {"yeti_user_id": str(user.id), "name": user.display_name}
        if (discord := self.discord_id(user)) is not None:
            who["discord_id"] = discord
        return who

    @staticmethod
    def _signed_in(user: "User") -> None:
        if user.role == "guest" or user.id is None:
            raise Refused(policy.NOT_ALLOWED)

    # --- calls --------------------------------------------------------------------------------

    async def _send(self, method: str, path: str, **kw) -> dict:
        try:
            async with self._open() as http:
                res = await http.request(method, path, **kw)
        except httpx2.HTTPError as err:
            log.warning("sherpa unreachable: %s", type(err).__name__)  # never the message
            raise ConnectorError("I couldn't reach Sherpa.") from None
        if res.status_code == 422:
            raise Said(self._words(res))
        if res.status_code >= 400 or not res.is_success:
            log.warning("sherpa answered %s to %s %s", res.status_code, method, path)
            raise ConnectorError(
                "Sherpa didn't accept YETI's token."
                if res.status_code == 401
                else "Sherpa couldn't do that."
            )
        try:
            body = res.json()
        except ValueError:
            raise ConnectorError("Sherpa gave an answer I couldn't read.") from None
        if not isinstance(body, dict):
            raise ConnectorError("Sherpa gave an answer I couldn't read.")
        return body

    @staticmethod
    def _words(res: httpx2.Response) -> str:
        try:
            said = res.json().get("error")
        except (ValueError, AttributeError):
            said = None
        return said[:SAID_LIMIT] if isinstance(said, str) and said else "Sherpa said no."

    async def search(self, user: "User", kind: str, query: str) -> list[dict]:
        self._signed_in(user)
        if kind not in KINDS:
            raise Refused("The kinds are " + ", ".join(KINDS) + ".")
        body = await self._send("GET", "/v1/search", params={"kind": kind, "q": query})
        return _list(body, "results")

    async def request(
        self,
        user: "User",
        kind: str,
        ref: str,
        *,
        format: str | None = None,
        query: str | None = None,
    ) -> dict:
        self._signed_in(user)
        if not self.can_request:
            raise Refused(NO_REQUESTS)
        if kind not in KINDS:
            raise Refused("The kinds are " + ", ".join(KINDS) + ".")
        if kind == "book" and format not in FORMATS:
            raise Refused(NEEDS_FORMAT)
        payload: dict[str, Any] = {"kind": kind, "ref": ref, "for": self.person(user)}
        if kind == "book":
            payload["format"] = format
        if query:
            payload["query"] = query
        body = await self._send("POST", "/v1/request", json=payload)
        row = body.get("request")
        if not isinstance(row, dict):
            raise ConnectorError("Sherpa gave an answer I couldn't read.")
        return row

    async def mine(self, user: "User", limit: int = 25) -> list[dict]:
        """Only this person's requests. The filter is not decoration: a Sherpa without the
        `yeti_user_id` patch ignores the parameter and answers with everyone's."""
        self._signed_in(user)
        discord = self.discord_id(user)
        queries = [{"yeti_user_id": str(user.id), "limit": limit}]
        if discord is not None:
            queries.append({"discord_id": discord, "limit": limit})
        rows: dict[Any, dict] = {}
        for q in queries:
            for row in _list(await self._send("GET", "/v1/requests", params=q), "requests"):
                if row.get("yeti_user_id") == str(user.id) or (
                    discord is not None and row.get("requested_by") == discord
                ):
                    rows[row.get("id")] = row
        return sorted(rows.values(), key=lambda r: r.get("requested_at") or "", reverse=True)[
            :limit
        ]

    async def downloads(self, user: "User") -> list[dict]:
        self._signed_in(user)
        return _list(await self._send("GET", "/v1/downloads"), "downloads")

    async def space(self, user: "User") -> dict:
        if not reaches_others(user):  # it names other people's items and what each of them uses
            raise Refused(policy.NOT_ALLOWED)
        return await self._send("GET", "/v1/space")

    async def available_for(self, user: "User") -> list[dict]:
        """For the worker: this person's finished requests made through YETI. A request made in
        Discord is Sherpa's own bot's to announce, so it is left out (no double notice)."""
        return [
            r
            for r in await self.mine(user, limit=50)
            if r.get("status") == "available" and r.get("yeti_user_id") == str(user.id)
        ]


def _list(body: dict, key: str) -> list[dict]:
    rows = body.get(key)
    if not isinstance(rows, list):
        raise ConnectorError("Sherpa gave an answer I couldn't read.")
    return [r for r in rows if isinstance(r, dict)]
