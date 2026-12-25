"""The bot's only way to core: its service token, plus the Discord user it speaks for."""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx2
import websockets

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Event:
    name: str  # text | done | error
    data: dict


# A thinking role may take 300 s (core's MODEL_TIMEOUT_DEEP default), so the chat stream may be quiet
# that long. The bot waits a little longer than core does. Connecting still fails fast.
READ_TIMEOUT = 330


class CoreClient:
    def __init__(self, base_url: str, service_token: str, http: httpx2.AsyncClient | None = None):
        self._http = http or httpx2.AsyncClient(
            base_url=base_url, timeout=httpx2.Timeout(60, read=READ_TIMEOUT)
        )
        self._ws_base = base_url.replace("http", "ws", 1).rstrip("/")
        self._auth = {"Authorization": f"Bearer {service_token}"}

    def _headers(self, discord_user_id: str) -> dict[str, str]:
        return {**self._auth, "X-Discord-User-Id": discord_user_id}

    async def outbox(self) -> list[dict]:
        """What core wants sent: `{id, kind, discord_id, body, channel_id, reply_to_id, buttons}`. The token alone, no person.
        Core holds the request open up to 25 seconds when nothing is queued (a long poll)."""
        reply = await self._http.get("/v1/discord/outbox", headers=self._auth)
        reply.raise_for_status()
        return reply.json()

    async def fail(self, outbox_id: str) -> None:
        """The message could not be delivered (DMs closed). Core stops retrying and tells them."""
        reply = await self._http.post(f"/v1/discord/outbox/{outbox_id}/fail", headers=self._auth)
        reply.raise_for_status()

    async def ack(self, outbox_id: str) -> bool:
        reply = await self._http.post(f"/v1/discord/outbox/{outbox_id}/ack", headers=self._auth)
        reply.raise_for_status()
        return reply.json()["sent"]

    async def linked(self, discord_user_id: str) -> bool:
        reply = await self._http.get("/v1/discord/linked", headers=self._headers(discord_user_id))
        reply.raise_for_status()
        return reply.json()["linked"]

    async def origin(
        self, discord_user_id: str, turn_id: str, channel_id: str, message_id: str, dm: bool
    ) -> None:
        """Tell core where a request that now waits for approval was made, so the outcome is posted
        there: a short reply under the message, or a DM when it was private."""
        body = {"turn_id": turn_id, "channel_id": channel_id, "message_id": message_id, "dm": dm}
        reply = await self._http.post(
            "/v1/discord/origin", json=body, headers=self._headers(discord_user_id)
        )
        reply.raise_for_status()

    async def members(self, discord_user_id: str) -> list[dict]:
        """The household names to pick from when linking: `{id, display_name}`."""
        reply = await self._http.get("/v1/discord/members", headers=self._headers(discord_user_id))
        reply.raise_for_status()
        return reply.json()

    async def link(
        self, discord_user_id: str, person_id: str, discord_name: str
    ) -> tuple[bool, str]:
        """Ask to link this Discord account to a person. `(made, words)`: when it was refused,
        the words are core's plain reason."""
        reply = await self._http.post(
            "/v1/discord/link",
            json={"person_id": person_id, "discord_name": discord_name},
            headers=self._headers(discord_user_id),
        )
        if reply.is_success:
            return True, ""
        detail = reply.json().get("detail") if reply.status_code == 409 else None
        return False, detail if isinstance(detail, str) else ""

    async def unlink(self, discord_user_id: str) -> tuple[bool, str]:
        reply = await self._http.post("/v1/discord/unlink", headers=self._headers(discord_user_id))
        if reply.is_success:
            return True, ""
        detail = reply.json().get("detail") if reply.status_code == 409 else None
        return False, detail if isinstance(detail, str) else ""

    async def office_day(self, discord_user_id: str, says: str, day: str, value: str) -> bool:
        """A button pressed under a DM, as the person who pressed. False: core refused it."""
        body = {"says": says, "day": day, "value": value}
        reply = await self._http.post(
            "/v1/discord/office-day", json=body, headers=self._headers(discord_user_id)
        )
        return reply.is_success

    async def buy_check_button(
        self, discord_user_id: str, check_id: int, action: str
    ) -> tuple[bool, str | None]:
        """Bought, Skipped or Second opinion, as the person who pressed: (done, words). No words:
        core refused it and gave no reason worth showing."""
        reply = await self._http.post(
            "/v1/discord/buy-check",
            json={"id": check_id, "action": action},
            headers=self._headers(discord_user_id),
        )
        if reply.is_success:
            return True, reply.json()["text"]
        # core's own plain reason, such as a check too old to ask about; a 404 stays unexplained
        return False, reply.json()["detail"] if reply.status_code in (400, 503) else None

    async def triage(
        self,
        discord_user_id: str,
        message: str,
        channel_name: str = "unknown",
        recent: list[tuple[str, str]] = (),  # type: ignore[assignment]
        already_replied: bool = False,
    ) -> bool:
        body = {
            "message": message,
            "channel_name": channel_name,
            "already_replied": already_replied,
            "recent": [{"author": a, "text": t} for a, t in recent],
        }
        reply = await self._http.post(
            "/v1/discord/triage", json=body, headers=self._headers(discord_user_id)
        )
        reply.raise_for_status()
        return reply.json()["reply"]

    async def watch(self, discord_user_id: str) -> AsyncIterator[dict]:
        """This person's live events, starting with `{"type": "ready"}`. Yields nothing if core has no
        live stream (Valkey down, old core): the bot then answers without a status message."""
        try:
            reply = await self._http.post(
                "/v1/events/ticket", headers=self._headers(discord_user_id)
            )
            reply.raise_for_status()
            url = f"{self._ws_base}/v1/events?ticket={reply.json()['ticket']}"
            async with websockets.connect(url) as socket:
                async for raw in socket:
                    yield json.loads(raw)
        except (httpx2.HTTPError, OSError, websockets.WebSocketException):
            log.warning("live status stream unavailable")  # cosmetic: the answer still arrives

    async def chat(
        self,
        discord_user_id: str,
        message: str,
        conversation_id: str | None = None,
        request_id: str | None = None,
        *,
        dm: bool = False,
        images: tuple[str, ...] = (),
    ) -> AsyncIterator[Event]:
        body = {
            "message": message,
            "conversation_id": conversation_id,
            "request_id": request_id,
            "dm": dm,
            "image_urls": list(images),
        }
        async with self._http.stream(
            "POST", "/v1/chat", json=body, headers=self._headers(discord_user_id)
        ) as reply:
            reply.raise_for_status()
            name = None
            async for line in reply.aiter_lines():
                if line.startswith("event: "):
                    name = line.removeprefix("event: ")
                elif line.startswith("data: ") and name:
                    yield Event(name, json.loads(line.removeprefix("data: ")))
                    name = None
