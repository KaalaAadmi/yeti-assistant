"""The bot's only way to core: its service token, plus the Discord user it speaks for."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx2


@dataclass(frozen=True)
class Event:
    name: str  # text | done | error
    data: dict


class CoreClient:
    def __init__(self, base_url: str, service_token: str, http: httpx2.AsyncClient | None = None):
        self._http = http or httpx2.AsyncClient(base_url=base_url, timeout=60)
        self._auth = {"Authorization": f"Bearer {service_token}"}

    def _headers(self, discord_user_id: str) -> dict[str, str]:
        return {**self._auth, "X-Discord-User-Id": discord_user_id}

    async def linked(self, discord_user_id: str) -> bool:
        reply = await self._http.get("/v1/discord/linked", headers=self._headers(discord_user_id))
        reply.raise_for_status()
        return reply.json()["linked"]

    async def triage(self, discord_user_id: str, message: str) -> bool:
        reply = await self._http.post(
            "/v1/discord/triage", json={"message": message}, headers=self._headers(discord_user_id)
        )
        reply.raise_for_status()
        return reply.json()["reply"]

    async def chat(
        self, discord_user_id: str, message: str, conversation_id: str | None = None
    ) -> AsyncIterator[Event]:
        body = {"message": message, "conversation_id": conversation_id}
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
