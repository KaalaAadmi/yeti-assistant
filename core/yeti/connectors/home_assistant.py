"""Home Assistant, only through its Device control URL (`/api/mcp/assist`).

Never its REST (`/api/services`, `/api/states`) or WebSocket API: with the same token those could
reach every entity, not only the ones exposed to voice assistants. This client builds no URL of its
own. It talks to the one URL on the `home-assistant` item and refuses an item whose URL is
anything else.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from yeti import policy
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, Risk, ToolResult
from yeti.connectors.fake_home import make_fake_house
from yeti.credentials import Credential

log = logging.getLogger(__name__)

DEVICE_CONTROL_SUFFIX = "/api/mcp/assist"

OpenClient = Callable[[], AbstractAsyncContextManager[Client]]
HttpFactory = Callable[[dict[str, str]], httpx2.AsyncClient]

# Which Home Assistant service a Device control tool ends up calling, per entity domain (Q18).
# A pair missing here has no known service, and a guarded domain fails closed (`policy.home_risk`).
SERVICE = {
    ("HassTurnOn", "lock"): "lock",
    ("HassTurnOff", "lock"): "unlock",
    ("HassTurnOn", "cover"): "open_cover",
    ("HassTurnOff", "cover"): "close_cover",
    ("HassAlarmArm", "alarm_control_panel"): "alarm_arm_away",
    ("HassAlarmDisarm", "alarm_control_panel"): "alarm_disarm",
}


def domains_in(context: str) -> dict[str, str]:
    """Device name (and alias) to entity domain, from `GetLiveContext`'s `names:` and `domain:`."""
    found: dict[str, str] = {}
    names: list[str] = []
    for line in context.splitlines():
        key, _, value = line.strip().removeprefix("- ").partition(":")
        if key == "names":
            names = [n.strip().lower() for n in value.split(",")]
        elif key == "domain":
            found.update({n: value.strip() for n in names})
    return found


class HomeAssistant:
    def __init__(self, open_client: OpenClient, *, fake: bool, delay_ms: int = 0):
        self._open = open_client
        self.fake = fake
        self._delay = delay_ms / 1000  # FAKE_TOOL_DELAY_MS: lets you watch a request run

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
    def make_fake(cls, delay_ms: int = 0) -> "HomeAssistant":
        house = make_fake_house()
        return cls(lambda: Client(house), fake=True, delay_ms=delay_ms)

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
        """`approved` is set only by the approval service, for an action a person has approved. It
        never lifts a forbidden call."""
        arguments = arguments or {}
        stop = None
        try:
            async with self._open() as client:
                domain = await self._domain(client, tool, arguments)
                stop = self._stop(tool, arguments, domain, approved)
                if stop is None:
                    if self._delay:
                        await asyncio.sleep(self._delay)
                    result = await client.call_tool(tool, arguments)
        except Exception as err:  # boundary, as above
            raise self._unreachable(err) from None
        if stop is not None:  # raised out here: the MCP client wraps what is raised inside it
            raise stop
        text = "\n".join(c.text for c in result.content if getattr(c, "text", None))
        if result.is_error:
            raise ConnectorError(text or "Home Assistant refused that")
        if self.fake:
            log.info("home-assistant: %s answered from fake data", tool)
        return ToolResult(text, fake=self.fake)

    @staticmethod
    async def _domain(client: Client, tool: str, arguments: dict) -> str | None:
        """The entity domain of the device a call names. None for reads and unknown devices: Home
        Assistant itself refuses a device it doesn't expose. ponytail: a device that Device control
        resolves by an alias `GetLiveContext` doesn't list passes unclassified."""
        name = arguments.get("name")
        if tool.startswith("Get") or not isinstance(name, str):
            return None
        context = await client.call_tool("GetLiveContext", {})
        text = "\n".join(c.text for c in context.content if getattr(c, "text", None))
        return domains_in(text).get(name.strip().lower())

    @staticmethod
    def _stop(
        tool: str, arguments: dict, domain: str | None, approved: bool
    ) -> Refused | NeedsApproval | None:
        if domain is None:
            return None
        service = SERVICE.get((tool, domain), tool)
        risk = policy.home_risk(domain, service, str(arguments.get("name", "")))
        if risk == Risk.FORBIDDEN:
            return Refused(policy.NEVER)
        if risk == Risk.SENSITIVE and not approved:
            return NeedsApproval(
                f"Home Assistant: {tool} {json.dumps(arguments)}",
                {"server": "home-assistant", "tool": tool, "input": arguments},
            )
        return None

    @staticmethod
    def _unreachable(err: Exception) -> ConnectorError:
        log.warning(
            "home-assistant call failed (%s)", type(err).__name__
        )  # no message: it could echo a URL
        return ConnectorError("I can't reach Home Assistant right now.")
