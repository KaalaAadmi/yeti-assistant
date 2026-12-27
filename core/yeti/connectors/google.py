"""Google Calendar, read-only: sign-in, tokens and events.

Sign-in is the OAuth web-app flow with PKCE and a `state`. The state is single use, belongs to the
person who started it and lives ten minutes in Valkey. Only two read scopes are asked for. Writes
come later, by asking again with `include_granted_scopes=true`.

The tokens sit in `connector_accounts`, encrypted with a key derived from `YETI_SECRET_KEY`. No
token, code or response body is ever logged, put in an event or sent to the web app. Google saying
`invalid_grant` means the person took access away: the account is marked and they are told once.

Event words come from whoever sent the invite. Titles are cleaned here, a description is never
asked for, and an event someone else organised is marked `outside` so a turn that read it carries
the same taint as a web page.
"""

import base64
import hashlib
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlencode
from uuid import UUID

import httpx2
from cryptography.fernet import Fernet, InvalidToken

from yeti import clock as clk
from yeti.connectors.base import ConnectorError
from yeti.connectors.events import Event
from yeti.connectors.news import clean
from yeti.credentials import Credential, _fernet
from yeti.google_store import GoogleStore

SCOPES = (
    "https://www.googleapis.com/auth/calendar.events.readonly",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
)
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
STATE_SECONDS = 600
CACHE = timedelta(minutes=5)
EARLY = timedelta(minutes=2)  # refresh this long before the access token runs out
RECONNECT = "Google Calendar needs reconnecting."
HttpOpener = Callable[[], httpx2.AsyncClient]


class BadState(ConnectorError):
    """The sign-in link was used twice, took too long, or was never ours."""


class NotConfigured(ConnectorError):
    """No `google-oauth` item: Google sign-in is off."""


class NeedsReconnect(ConnectorError):
    """Google no longer honours the saved sign-in. The person is told once."""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _when(block: dict) -> tuple[datetime, bool]:
    """A Google start or end as UTC, and whether it is a whole day. A whole day is a Dublin date."""
    if "date" in block:
        return clk.at_local(date.fromisoformat(block["date"]), clk.parse_time("00:00")), True
    return datetime.fromisoformat(block["dateTime"]).astimezone(UTC), False


def parse_event(item: dict) -> Event | None:
    """None for a cancelled event or one the person declined."""
    if item.get("status") == "cancelled":
        return None
    me = next((a for a in item.get("attendees", []) if a.get("self")), None)
    if me and me.get("responseStatus") == "declined":
        return None
    start, all_day = _when(item["start"])
    end, _ = _when(item["end"])
    organiser = item.get("organizer") or {}
    return Event(
        clean(item.get("summary") or "(no title)", 120),
        start,
        end,
        all_day=all_day,
        outside=not organiser.get("self", False),  # ponytail: a shared calendar counts as outside
    )


class Google:
    def __init__(
        self,
        store: GoogleStore,
        bus,
        credential: Callable[[], Credential | None],
        secret_key: str,
        clock: Callable[[], datetime],
        open_http: HttpOpener,
        redirect_uri: str,
        on_lost: Callable[[UUID], Awaitable[None]] | None = None,
    ):
        self.store, self.bus, self._credential = store, bus, credential
        self._fernet: Fernet = _fernet(secret_key, b"yeti-connector-tokens")
        self.clock, self._open, self.redirect_uri = clock, open_http, redirect_uri
        self._on_lost = on_lost
        self._cache: dict[tuple, tuple[datetime, list[Event]]] = {}

    # --- sign-in ---------------------------------------------------------------------------

    def configured(self) -> bool:
        return self._credential() is not None

    def _client(self) -> Credential:
        item = self._credential()
        if item is None or not item.username:
            raise NotConfigured("Google sign-in is not set up")
        return item

    async def start(self, user_id: UUID, surface: str = "web") -> str:
        client = self._client()
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        await self.bus.set(
            f"google:state:{state}",
            json.dumps({"user_id": str(user_id), "verifier": verifier, "surface": surface}),
            STATE_SECONDS,
        )
        return (
            AUTH_URL
            + "?"
            + urlencode(
                {
                    "client_id": client.username,
                    "redirect_uri": self.redirect_uri,
                    "response_type": "code",
                    "scope": " ".join(SCOPES),
                    "state": state,
                    "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
                    "code_challenge_method": "S256",
                    "access_type": "offline",
                    "prompt": "consent",
                }
            )
        )

    async def surface_of(self, state: str) -> str:
        """Which app began this sign-in. The state is only looked at, not used up."""
        raw = await self.bus.get(f"google:state:{state}")
        return "app" if raw and json.loads(raw).get("surface") == "app" else "web"

    async def finish(self, code: str, state: str, signed_in: UUID) -> UUID:
        """Trade the code for tokens and keep them for the person who started it. A browser that
        is signed in as someone else cannot finish another person's link. The state is used up
        either way."""
        raw = await self.bus.take(f"google:state:{state}")
        if raw is None:
            raise BadState("That sign-in link has expired. Start again.")
        saved = json.loads(raw)
        if str(signed_in) != saved["user_id"]:
            raise BadState("That sign-in link belongs to someone else.")
        client = self._client()
        body = await self._token_call(
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": saved["verifier"],
                "client_id": client.username,
                "client_secret": client.secret,
                "redirect_uri": self.redirect_uri,
            }
        )
        granted = set(body.get("scope", "").split())
        if not set(SCOPES) <= granted or not body.get("refresh_token"):
            raise BadState("Google did not give YETI everything it asked for. Try again.")
        user_id = UUID(saved["user_id"])
        await self.store.save(
            user_id,
            sorted(granted & set(SCOPES)),
            self._seal(body["access_token"], body["refresh_token"]),
            self.clock() + timedelta(seconds=int(body.get("expires_in", 3600))),
        )
        self._forget(user_id)
        return user_id

    async def disconnect(self, user_id: UUID) -> None:
        """Revoke at Google, then delete. If Google cannot be reached nothing is deleted, so the
        person can try again and no live token is left behind."""
        row = await self.store.account(user_id)
        if row and not row["disconnected_at"]:
            refresh = self._open_token(row)["refresh"]
            try:
                async with self._open() as http:
                    got = await http.post(REVOKE_URL, data={"token": refresh})
            except httpx2.HTTPError:
                raise ConnectorError("Google could not be reached to disconnect") from None
            if got.status_code not in (200, 400):  # 400: already revoked
                raise ConnectorError("Google would not revoke the sign-in")
        await self.store.delete(user_id)
        self._forget(user_id)

    # --- tokens ----------------------------------------------------------------------------

    def _seal(self, access: str, refresh: str) -> bytes:
        return self._fernet.encrypt(json.dumps({"access": access, "refresh": refresh}).encode())

    def _open_token(self, row: dict) -> dict:
        try:
            return json.loads(self._fernet.decrypt(bytes(row["token_enc"])))
        except InvalidToken:
            raise ConnectorError("The saved Google sign-in cannot be read") from None

    async def _token_call(self, form: dict) -> dict:
        try:
            async with self._open() as http:
                got = await http.post(TOKEN_URL, data=form)
        except httpx2.HTTPError:
            raise ConnectorError("Google could not be reached") from None
        try:
            body = got.json()
        except ValueError:
            body = {}
        if got.status_code != 200:
            if body.get("error") == "invalid_grant":
                raise NeedsReconnect(RECONNECT)
            raise ConnectorError("Google refused the sign-in")
        return body

    async def _access(self, user_id: UUID) -> str:
        row = await self.store.account(user_id)
        if row is None or row["disconnected_at"]:
            raise NeedsReconnect(RECONNECT)
        tokens = self._open_token(row)
        if row["expires_at"] - EARLY > self.clock():
            return tokens["access"]
        client = self._client()
        try:
            body = await self._token_call(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": tokens["refresh"],
                    "client_id": client.username,
                    "client_secret": client.secret,
                }
            )
        except NeedsReconnect:
            if await self.store.mark_lost(user_id, self.clock()) and self._on_lost:
                await self._on_lost(user_id)  # once: only the call that marked it tells them
            raise
        await self.store.update_token(
            user_id,
            self._seal(body["access_token"], tokens["refresh"]),
            self.clock() + timedelta(seconds=int(body.get("expires_in", 3600))),
        )
        return body["access_token"]

    # --- reading ---------------------------------------------------------------------------

    async def _get(self, user_id: UUID, path: str, params: dict) -> dict:
        token = await self._access(user_id)
        try:
            async with self._open() as http:
                got = await http.get(
                    API + path, params=params, headers={"Authorization": f"Bearer {token}"}
                )
        except httpx2.HTTPError:
            raise ConnectorError("Google Calendar could not be reached") from None
        if got.status_code != 200:
            raise ConnectorError(f"Google Calendar said {got.status_code}")
        return got.json()

    async def status(self, user_id: UUID) -> dict:
        row = await self.store.account(user_id)
        return {
            "configured": self.configured(),
            "connected": bool(row and not row["disconnected_at"]),
            "needs_reconnect": bool(row and row["disconnected_at"]),
        }

    async def calendars(self, user_id: UUID) -> list[dict]:
        """Every calendar the person can see, each with whether YETI may read it."""
        body = await self._get(
            user_id, "/users/me/calendarList", {"fields": "items(id,summary)", "maxResults": 250}
        )
        ticked = {t["calendar_id"] for t in await self.store.ticks(user_id)}
        return [
            {
                "id": c["id"],
                "summary": clean(c.get("summary") or c["id"], 80),
                "ticked": c["id"] in ticked,
            }
            for c in body.get("items", [])
        ]

    async def tick(self, user_id: UUID, ids: list[str]) -> list[dict]:
        """Keep only calendars the person really has: an id is never trusted from the web app."""
        have = {c["id"]: c for c in await self.calendars(user_id)}
        keep = [
            {"calendar_id": i, "summary": have[i]["summary"]}
            for i in dict.fromkeys(ids)
            if i in have
        ]
        await self.store.set_ticks(user_id, keep)
        self._forget(user_id)
        return [{**c, "ticked": c["id"] in {k["calendar_id"] for k in keep}} for c in have.values()]

    def calendar(self, user_id: UUID) -> "GoogleCalendar":
        return GoogleCalendar(self, user_id)

    async def list_events(self, user_id: UUID, start: datetime, end: datetime) -> list[Event]:
        key = (user_id, start, end)
        hit = self._cache.get(key)
        if hit and self.clock() - hit[0] < CACHE:
            return list(hit[1])
        await self._access(user_id)  # not connected, or lost: say so even with nothing ticked
        found: list[Event] = []
        for tick in await self.store.ticks(user_id):
            body = await self._get(
                user_id,
                f"/calendars/{_path(tick['calendar_id'])}/events",
                {
                    "timeMin": clk.local(start).isoformat(),
                    "timeMax": clk.local(end).isoformat(),
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "maxResults": 50,
                    # no description, no attendee list but the person's own answer, no links
                    "fields": (
                        "items(summary,status,start,end,organizer/self,"
                        "attendees(self,responseStatus))"
                    ),
                },
            )
            found += [e for item in body.get("items", []) if (e := parse_event(item))]
        found.sort(key=lambda e: (e.start, e.title))
        self._cache[key] = (self.clock(), found)
        return list(found)

    def _forget(self, user_id: UUID) -> None:
        for key in [k for k in self._cache if k[0] == user_id]:
            del self._cache[key]


def _path(calendar_id: str) -> str:
    from urllib.parse import quote

    return quote(calendar_id, safe="")


@dataclass(frozen=True)
class GoogleCalendar:
    """One person's view, shaped like `FakeCalendar` so the day routines need not know which."""

    google: Google
    user_id: UUID
    fake = False

    async def list_events(self, start: datetime, end: datetime) -> list[Event]:
        return await self.google.list_events(self.user_id, start, end)
