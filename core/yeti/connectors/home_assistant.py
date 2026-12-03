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
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from yeti import policy
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, Risk, ToolResult
from yeti.connectors.fake_home import make_fake_house
from yeti.credentials import Credential

if TYPE_CHECKING:
    from yeti.auth import User
    from yeti.home import RoomStore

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


@dataclass(frozen=True)
class LiveEntity:
    name: str
    domain: str
    state: str
    area: str | None = None


def parse_live_context(context: str) -> list[LiveEntity]:
    """Parse GetLiveContext output into a list of LiveEntity."""
    entities: list[LiveEntity] = []
    names: list[str] = []
    domain = "unknown"
    state = "off"
    area: str | None = None

    def flush() -> None:
        nonlocal names, domain, state, area
        if names:
            for name in names:
                entities.append(LiveEntity(name, domain, state, area))
        names = []
        domain = "unknown"
        state = "off"
        area = None

    for line in context.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("- "):
            flush()
            line = line.removeprefix("- ").strip()
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if key == "names":
            names = [n.strip().lower() for n in value.split(",")]
        elif key == "domain":
            domain = value.strip()
        elif key == "state":
            state = value.strip()
        elif key == "area":
            area = value.strip() or None

    flush()
    return entities


def domains_in(context: str) -> dict[str, str]:
    """Device name (and alias) to entity domain, from `GetLiveContext`'s `names:` and `domain:`."""
    return {e.name: e.domain for e in parse_live_context(context)}


def entities_in(context: str) -> dict[str, LiveEntity]:
    return {e.name: e for e in parse_live_context(context)}


class HomeAssistant:
    def __init__(
        self,
        open_client: OpenClient,
        *,
        fake: bool,
        delay_ms: int = 0,
        room_store: "RoomStore | None" = None,
    ):
        self._open = open_client
        self.fake = fake
        self._delay = delay_ms / 1000  # FAKE_TOOL_DELAY_MS: lets you watch a request run
        self.room_store = room_store

    @classmethod
    def live(
        cls,
        cred: Credential,
        http_factory: HttpFactory = httpx2.AsyncClient,
        room_store: "RoomStore | None" = None,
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

        return cls(open_client, fake=False, room_store=room_store)

    @classmethod
    def make_fake(
        cls, delay_ms: int = 0, room_store: "RoomStore | None" = None
    ) -> "HomeAssistant":
        house = make_fake_house()
        return cls(lambda: Client(house), fake=True, delay_ms=delay_ms, room_store=room_store)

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

    async def live_context(self) -> list[LiveEntity]:
        try:
            async with self._open() as client:
                res = await client.call_tool("GetLiveContext", {})
                text = "\n".join(c.text for c in res.content if getattr(c, "text", None))
                return parse_live_context(text)
        except Exception as err:
            raise self._unreachable(err) from None

    async def call(
        self,
        tool: str,
        arguments: dict | None = None,
        *,
        user: "User | None" = None,
        approved: bool = False,
    ) -> ToolResult:
        """`approved` is set only by the approval service, for an action a person has approved. It
        never lifts a forbidden call."""
        if user and user.role == "guest":
            raise Refused(policy.NOT_ALLOWED)

        arguments = arguments or {}
        stop: Exception | None = None
        context_result: str | None = None
        result = None

        try:
            async with self._open() as client:
                if tool == "GetLiveContext":
                    res = await client.call_tool("GetLiveContext", {})
                    raw_text = "\n".join(c.text for c in res.content if getattr(c, "text", None))
                    if not user:
                        context_result = raw_text
                    else:
                        entities = parse_live_context(raw_text)
                        visible = []
                        for e in entities:
                            if await self._can_see_entity(user, e):
                                visible.append(e)
                        lines = []
                        for e in visible:
                            entry = f"- names: {e.name}\n  domain: {e.domain}\n  state: {e.state}"
                            if e.area:
                                entry += f"\n  area: {e.area}"
                            lines.append(entry)
                        context_result = "\n".join(lines)
                else:
                    entity = await self._find_entity(client, arguments)
                    if user and entity and not (await self._can_control_entity(user, entity)):
                        stop = Refused(policy.NOT_ALLOWED)
                    else:
                        domain = entity.domain if entity else None
                        stop = self._stop(tool, arguments, domain, approved)
                        if stop is None:
                            if self._delay:
                                await asyncio.sleep(self._delay)
                            result = await client.call_tool(tool, arguments)
        except Exception as err:  # boundary, as above
            raise self._unreachable(err) from None

        if stop is not None:  # raised out here: the MCP client wraps what is raised inside it
            raise stop
        if context_result is not None:
            return ToolResult(context_result, fake=self.fake)
        text = "\n".join(c.text for c in result.content if getattr(c, "text", None))
        if result.is_error:
            raise ConnectorError(text or "Home Assistant refused that")
        if self.fake:
            log.info("home-assistant: %s answered from fake data", tool)
        return ToolResult(text, fake=self.fake)

    async def _find_entity(self, client: Client, arguments: dict) -> LiveEntity | None:
        name = arguments.get("name")
        if not isinstance(name, str):
            return None
        context = await client.call_tool("GetLiveContext", {})
        text = "\n".join(c.text for c in context.content if getattr(c, "text", None))
        return entities_in(text).get(name.strip().lower())

    async def _can_see_entity(self, user: "User", entity: LiveEntity) -> bool:
        if user.role == "guest":
            return False
        if entity.area and self.room_store:
            room = await self.room_store.get_by_area_id(entity.area)
            if room and room.private_to is not None and room.private_to != user.id:
                return False
        return True

    async def _can_control_entity(self, user: "User", entity: LiveEntity) -> bool:
        return await self._can_see_entity(user, entity)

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
