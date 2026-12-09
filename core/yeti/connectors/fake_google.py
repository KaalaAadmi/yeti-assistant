"""A Google that runs in this process: the OAuth server and the Calendar API, as an `httpx2`
mock transport. Tests and a work-laptop run use it, so no real Google is ever called. At home the
real one answers the same questions.

It checks what the real one checks: the PKCE verifier against the challenge, a code used once, the
refresh token, and a revoked token. `lose_access` makes the next refresh say `invalid_grant`, as
Google does when a person removes YETI from their account.
"""

import base64
import hashlib
import json
import secrets
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlparse

import httpx2

from yeti.connectors.google import SCOPES, _when

FAKE_CLIENT_ID = "fake-client.apps.googleusercontent.com"


class FakeGoogle:
    def __init__(self, now=lambda: datetime.now(UTC)):
        self.now = now
        self.calendars: list[dict] = [{"id": "primary", "summary": "Arnav"}]
        self.events: dict[str, list[dict]] = {"primary": []}
        self.expires_in = 3600
        self.codes: dict[str, dict] = {}
        self.access: dict[str, str] = {}  # access token -> refresh token
        self.refresh: set[str] = set()
        self.revoked: set[str] = set()
        self.calls: list[tuple[str, str, dict]] = []  # (method, path, params) for assertions
        self.lost = False
        self.reachable = True

    # --- what the person does in the browser -----------------------------------------------

    def consent(self, auth_url: str, *, scopes: tuple[str, ...] = SCOPES) -> tuple[str, str]:
        """The person clicks Allow. (code, state) as Google would redirect with them."""
        q = {k: v[0] for k, v in parse_qs(urlparse(auth_url).query).items()}
        assert q["code_challenge_method"] == "S256"
        assert q["access_type"] == "offline" and q["prompt"] == "consent"
        assert set(q["scope"].split()) == set(SCOPES), "only the two read scopes may be asked for"
        code = secrets.token_urlsafe(16)
        self.codes[code] = {"challenge": q["code_challenge"], "scopes": scopes}
        return code, q["state"]

    def lose_access(self) -> None:
        self.lost = True

    # --- the HTTP surface ------------------------------------------------------------------

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if not self.reachable:
            raise httpx2.ConnectError("down")
        url = urlparse(str(request.url))
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.calls.append((request.method, url.path, {**params, **form}))
        if url.path == "/token":
            return self._token(form)
        if url.path == "/revoke":
            self.revoked.add(form["token"])
            return httpx2.Response(200)
        return self._api(request, url.path, params)

    def _token(self, form: dict) -> httpx2.Response:
        if form.get("client_id") != FAKE_CLIENT_ID or not form.get("client_secret"):
            return httpx2.Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "authorization_code":
            saved = self.codes.pop(form.get("code", ""), None)
            digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if saved is None or saved["challenge"] != challenge:
                return httpx2.Response(400, json={"error": "invalid_grant"})
            refresh = "refresh-" + secrets.token_hex(8)
            self.refresh.add(refresh)
            return self._grant(refresh, saved["scopes"], refresh)
        if form["grant_type"] == "refresh_token":
            refresh = form.get("refresh_token", "")
            if self.lost or refresh not in self.refresh or refresh in self.revoked:
                return httpx2.Response(400, json={"error": "invalid_grant"})
            return self._grant(refresh, SCOPES, None)
        return httpx2.Response(400, json={"error": "unsupported_grant_type"})

    def _grant(self, refresh: str, scopes, give_refresh: str | None) -> httpx2.Response:
        access = "access-" + secrets.token_hex(8)
        self.access[access] = refresh
        body = {
            "access_token": access,
            "expires_in": self.expires_in,
            "scope": " ".join(scopes),
            "token_type": "Bearer",
        }
        if give_refresh:
            body["refresh_token"] = give_refresh
        return httpx2.Response(200, json=body)

    def _api(self, request: httpx2.Request, path: str, params: dict) -> httpx2.Response:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        refresh = self.access.get(token)
        if refresh is None or refresh in self.revoked:
            return httpx2.Response(401, json={"error": {"code": 401}})
        if path == "/calendar/v3/users/me/calendarList":
            return httpx2.Response(200, json={"items": self.calendars})
        parts = path.split("/")  # '', calendar, v3, calendars, <id>, events
        if len(parts) == 6 and parts[3] == "calendars" and parts[5] == "events":
            items = self.events.get(unquote(parts[4]))
            if items is None:
                return httpx2.Response(404, json={"error": {"code": 404}})
            lo = datetime.fromisoformat(params["timeMin"])
            hi = datetime.fromisoformat(params["timeMax"])
            hits = [i for i in items if _when(i["start"])[0] < hi and _when(i["end"])[0] > lo]
            return httpx2.Response(200, content=json.dumps({"items": hits}))
        return httpx2.Response(404)
