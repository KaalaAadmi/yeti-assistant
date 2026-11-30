"""Home Assistant, only through its Device control URL (`/api/mcp/assist`).

Never its REST (`/api/services`, `/api/states`) or WebSocket API: with the same token those could
reach every entity, not only the ones exposed to voice assistants. This client builds no URL of its
own. It talks to the one URL on the `home-assistant` item and refuses an item whose URL is
anything else.
"""

import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, ToolResult
from yeti.connectors.fake_home import make_fake_house
from yeti.credentials import Credential

log = logging.getLogger(__name__)

DEVICE_CONTROL_SUFFIX = "/api/mcp/assist"
_SENSITIVE_WORDS = ("lock", "unlock", "alarm", "door", "garage")

OpenClient = Callable[[], AbstractAsyncContextManager[Client]]
HttpFactory = Callable[[dict[str, str]], httpx2.AsyncClient]


def _words(text: str) -> list[str]:
    """`HassLockUnlock` and `front_door` both split into words. `clock` stays one word."""
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", text)]


def mentions_sensitive_target(tool: str, arguments: dict) -> bool:
    """Locks, alarms, doors and garages need an approval. A false positive such as "doormat" only
    costs an approval."""
    text = f"{tool} {json.dumps(arguments, default=str)}"
    return any(w.startswith(_SENSITIVE_WORDS) for w in _words(text))


class HomeAssistant:
    def __init__(self, open_client: OpenClient, *, fake: bool):
        self._open = open_client
        self.fake = fake

    @classmethod
    def live(
        cls, cred: Credential, http_factory: HttpFactory = httpx2.AsyncClient
    ) -> "HomeAssistant":
        url = cred.base_url or ""
        if not url.rstrip("/").endswith(DEVICE_CONTROL_SUFFIX):
            raise Refused(
                "The home-assistant item's URL must be Home Assistant's Device control URL "
                f"(ending in {DEVICE_CONTROL_SUFFIX})."
            )

        @asynccontextmanager
        async def open_client() -> AsyncIterator[Client]:
            async with http_factory({"Authorization": f"Bearer {cred.secret}"}) as http:
                async with Client(streamable_http_client(url, http_client=http)) as client:
                    yield client

        return cls(open_client, fake=False)

    @classmethod
    def make_fake(cls) -> "HomeAssistant":
        house = make_fake_house()
        return cls(lambda: Client(house), fake=True)

    async def tools(self) -> list[str]:
        try:
            async with self._open() as client:
                return [t.name for t in (await client.list_tools()).tools]
        except (
            Exception
        ) as err:  # boundary: network, protocol and server errors all mean "can't reach it"
            raise self._unreachable(err) from None

    async def signatures(self) -> list[str]:
        """Each tool with its arguments, like `HassTurnOn(name: string)`."""
        try:
            async with self._open() as client:
                tools = (await client.list_tools()).tools
        except Exception as err:  # boundary, as in `tools`
            raise self._unreachable(err) from None
        out = []
        for t in tools:
            props = t.input_schema.get("properties", {})
            args = ", ".join(f"{k}: {v.get('type', 'any')}" for k, v in props.items())
            out.append(f"{t.name}({args})")
        return out

    async def call(
        self, tool: str, arguments: dict | None = None, *, approved: bool = False
    ) -> ToolResult:
        """`approved` is set only by the approval service, for an action a person has approved."""
        arguments = arguments or {}
        if not approved and mentions_sensitive_target(tool, arguments):
            raise NeedsApproval(
                f"Home Assistant: {tool} {json.dumps(arguments)}",
                {"server": "home-assistant", "tool": tool, "input": arguments},
            )
        try:
            async with self._open() as client:
                result = await client.call_tool(tool, arguments)
        except Exception as err:  # boundary, as above
            raise self._unreachable(err) from None
        text = "\n".join(c.text for c in result.content if getattr(c, "text", None))
        if result.is_error:
            raise ConnectorError(text or "Home Assistant refused that")
        if self.fake:
            log.info("home-assistant: %s answered from fake data", tool)
        return ToolResult(text, fake=self.fake)

    @staticmethod
    def _unreachable(err: Exception) -> ConnectorError:
        log.warning(
            "home-assistant call failed (%s)", type(err).__name__
        )  # no message: it could echo a URL
        return ConnectorError("I can't reach Home Assistant right now.")
