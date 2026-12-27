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
from dataclasses import dataclass, field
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

# The tools YETI uses: reading the house, turning things on and off, and setting a light. Device
# control offers many more (vacuum, climate, broadcast...). They are not offered and not callable.
# Names are as Device control lists them, with a prefix (`intent__HassTurnOn`).
LIVE_CONTEXT = "homeassistant__GetLiveContext"
FULL_NAME = {  # a model may drop the prefix; the call goes out with it
    "GetLiveContext": LIVE_CONTEXT,
    "HassTurnOn": "intent__HassTurnOn",
    "HassTurnOff": "intent__HassTurnOff",
    "HassLightSet": "light__HassLightSet",
}
OFFERED = frozenset(FULL_NAME)

# Which Home Assistant service a tool ends up calling, per entity domain (Q18), keyed on the tool
# without its prefix. Measured on a real Home Assistant: on a lock, HassTurnOn locks and
# HassTurnOff unlocks; on a cover, they open and close. Home Assistant has no alarm intent, so the
# alarm pair is YETI's reading (arm, disarm), and the call itself fails there (Q35). A pair
# missing here has no known service, and a guarded domain fails closed (`policy.home_risk`).
SERVICE = {
    ("HassTurnOn", "lock"): "lock",
    ("HassTurnOff", "lock"): "unlock",
    ("HassTurnOn", "cover"): "open_cover",
    ("HassTurnOff", "cover"): "close_cover",
    ("HassTurnOn", "alarm_control_panel"): "alarm_arm_away",
    ("HassTurnOff", "alarm_control_panel"): "alarm_disarm",
}
WORDS = {  # service -> (to do, done)
    "lock": ("Lock", "Locked"),
    "unlock": ("Unlock", "Unlocked"),
    "open_cover": ("Open", "Opened"),
    "close_cover": ("Close", "Closed"),
    "alarm_arm_away": ("Arm", "Armed"),
    "alarm_disarm": ("Disarm", "Disarmed"),
}
NOUN = {"lock": "lock", "alarm_control_panel": "alarm"}  # said after the name on an approval sheet
FLATMATE_DOMAINS = frozenset({"light", "switch", "scene", "lock", "alarm_control_panel"})
HEADER = "Live Context: An overview of the areas and the devices in this smart home:"


@dataclass(frozen=True)
class LiveEntity:
    name: str
    domain: str
    state: str
    area: str | None = None  # the area's name: Device control shows no area id
    device_class: str | None = None
    aliases: tuple[str, ...] = ()
    brightness: int | None = None  # percent, only while a light is on
    block: str = field(default="", compare=False)  # its text as Home Assistant wrote it

    def called(self, name: str) -> bool:
        return name.strip().lower() in (n.lower() for n in (self.name, *self.aliases))

    @property
    def is_garage(self) -> bool:
        return self.domain == "cover" and (
            self.device_class == "garage" or "garage" in self.name.lower()
        )


def parse_live_context(context: str) -> list[LiveEntity]:
    """Parse `GetLiveContext`'s answer. Measured on Home Assistant 2026.12 (tests/fixtures): the
    answer is `{"result": "Live Context: ..."}`. Each device is `- names: ...`, `domain:`, a quoted
    `state:`, `areas:` (its name) and an `attributes:` block whose entries sit one level deeper."""
    try:
        wrapped = json.loads(context)
        if isinstance(wrapped, dict) and isinstance(wrapped.get("result"), str):
            context = wrapped["result"]
    except ValueError:
        pass  # plain text
    entities: list[LiveEntity] = []
    fields: dict[str, str] = {}
    lines: list[str] = []
    in_attributes = False

    def flush() -> None:
        if names := [n.strip() for n in fields.get("names", "").split(",") if n.strip()]:
            entities.append(
                LiveEntity(
                    names[0],
                    fields.get("domain", "unknown"),
                    fields.get("state", ""),
                    fields.get("areas") or None,
                    fields.get("device_class"),
                    tuple(names[1:]),
                    _percent(fields.get("brightness_pct")),
                    "\n".join(lines),
                )
            )
        fields.clear()
        lines.clear()

    for raw in context.splitlines():
        if not raw.strip():
            continue
        if raw.startswith("- "):
            flush()
            in_attributes = False
        elif not raw.startswith(" "):
            continue  # the header line
        lines.append(raw)
        key, _, value = raw.removeprefix("- ").strip().partition(":")
        value = value.strip().strip("'\"")
        if raw.startswith("    "):  # one level deeper: an attribute
            if in_attributes and key in ("device_class", "brightness_pct"):
                fields[key] = value
            continue
        in_attributes = key == "attributes"
        if not in_attributes:
            fields[key] = value
    flush()
    return entities


def _percent(value: str | None) -> int | None:
    return int(value) if value and value.isdigit() else None


def role_may(role: str, entity: LiveEntity) -> bool:
    """What a role may see and ask of a device. A flatmate gets lights, plugs and scenes, and may
    read and ask to lock a lock or arm an alarm or close the garage (an approval, never a
    forbidden call). Not the other covers, and not a script that belongs to no room."""
    if role in ("owner", "partner"):
        return True
    if role != "flatmate":
        return False
    if entity.domain == "cover":
        return entity.is_garage
    if entity.domain == "script":
        return bool(entity.area)
    return entity.domain in FLATMATE_DOMAINS


def words(base: str, domain: str, service: str) -> tuple[str, str]:
    if service in WORDS:
        return WORDS[service]
    if domain == "scene":
        return ("Activate", "Activated")
    if domain == "script":
        return ("Run", "Ran")
    return {
        "HassTurnOn": ("Turn on", "Turned on"),
        "HassTurnOff": ("Turn off", "Turned off"),
        "HassLightSet": ("Set", "Set"),
    }.get(base, (base, base))


def confirmed(text: str) -> list[str] | None:
    """The names Home Assistant says it acted on, or None when it doesn't say it did."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("response_type") != "action_done":
        return None
    body = data.get("data") or {}
    done, failed = body.get("success") or [], body.get("failed") or []
    names = [d["name"] for d in done if isinstance(d, dict) and isinstance(d.get("name"), str)]
    return names if names and not failed else None


LIGHT_SET = "HassLightSet"
# CSS colour names Home Assistant accepts. The apps' swatches are a subset (design tokens).
COLOURS = frozenset(
    "red orange darkorange gold yellow lime limegreen green teal lightseagreen turquoise cyan "
    "blue royalblue indigo blueviolet purple violet magenta pink hotpink deeppink coral salmon "
    "white".split()
)
# The design's slider and the Tapo L530 both run 2500 to 6500 K.
LIGHT_RANGES = {"brightness": (0, 100), "temperature": (2500, 6500)}
LIGHT_KEYS = ("name", "area", "brightness", "color", "temperature")


def light_arguments(arguments: dict) -> dict:
    """What `HassLightSet` may be sent, or Refused. Nothing else ever reaches Home Assistant.
    Its light intent has no transition and no RGB value (Q53)."""
    given = {k: v for k, v in arguments.items() if v is not None}
    if given.pop("domain", None) not in (None, "light", ["light"]):
        raise Refused("Only lights can be set.")
    if extra := sorted(set(given) - set(LIGHT_KEYS)):
        raise Refused(f"I can't set {', '.join(extra)} on a light.")
    for key in ("name", "area"):
        if key in given and not (isinstance(given[key], str) and given[key].strip()):
            raise Refused("Tell me which light.")
    if not ("name" in given or "area" in given):
        raise Refused("Tell me which light.")
    if not set(given) & {"brightness", "color", "temperature"}:
        raise Refused("Give a brightness, a colour or a white temperature.")
    for key, (low, high) in LIGHT_RANGES.items():
        value = given.get(key, low)
        if type(value) is not int or not low <= value <= high:  # `True` is not a brightness
            raise Refused(f"{key} must be a whole number from {low} to {high}.")
    if "color" in given:
        if not isinstance(given["color"], str) or given["color"] not in COLOURS:
            raise Refused("I don't know that colour.")
        if "temperature" in given:
            raise Refused("A light takes a colour or a white temperature, not both.")
    return given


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
        http_factory: HttpFactory = lambda headers: httpx2.AsyncClient(headers=headers),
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
        cls, delay_ms: int = 0, room_store: "RoomStore | None" = None, house=None
    ) -> "HomeAssistant":
        """`house` is passed to keep what was switched: without it each call gets a new one."""
        house = make_fake_house() if house is None else house
        return cls(lambda: Client(house), fake=True, delay_ms=delay_ms, room_store=room_store)

    async def _offered(self):
        try:
            async with self._open() as client:
                tools = (await client.list_tools()).tools
        except (
            Exception
        ) as err:  # boundary: network, protocol and server errors all mean "can't reach it"
            raise self._unreachable(err) from None
        return [t for t in tools if policy.base_tool(t.name) in OFFERED]

    async def tools(self) -> list[str]:
        return [t.name for t in await self._offered()]

    async def signatures(self) -> list[str]:
        """Each offered tool with its arguments, like `intent__HassTurnOn(name: string, ...)`."""
        out = []
        for t in await self._offered():
            props = t.input_schema.get("properties", {})
            args = ", ".join(f"{k}: {_type(v)}" for k, v in props.items())
            out.append(f"{t.name}({args})")
        return out

    async def live_context(self) -> list[LiveEntity]:
        try:
            async with self._open() as client:
                res = await client.call_tool(LIVE_CONTEXT, {})
                return parse_live_context(_text(res))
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
        base = policy.base_tool(tool)
        if base not in OFFERED:
            raise Refused("I can't do that through Home Assistant.")
        tool = FULL_NAME[base]
        arguments = arguments or {}
        if base == LIGHT_SET:
            arguments = light_arguments(arguments)
        stop: Exception | None = None
        result = None
        targets: list[LiveEntity] = []

        try:
            async with self._open() as client:
                if base == "GetLiveContext":
                    asked = {
                        k: arguments[k] for k in ("name", "domain", "area") if arguments.get(k)
                    }
                    res = await client.call_tool(tool, asked)
                    entities = [] if res.is_error else parse_live_context(_text(res))
                    visible = [e for e in entities if await self.may_control(user, e)]
                    if not visible:  # nothing exposed, or nothing this person may see: same answer
                        stop = ConnectorError("I don't have a device like that.")
                    else:
                        result = ToolResult(
                            "\n".join([HEADER, *(e.block for e in visible)]), self.fake
                        )
                else:
                    targets, stop = await self._targets(client, arguments, base == LIGHT_SET)
                    stop = stop or await self._stop(base, tool, arguments, targets, user, approved)
                    if stop is None:
                        if self._delay:
                            await asyncio.sleep(self._delay)
                        result = await client.call_tool(tool, arguments)
        except Exception as err:  # boundary, as above
            raise self._unreachable(err) from None

        if stop is not None:  # raised out here: the MCP client wraps what is raised inside it
            raise stop
        if isinstance(result, ToolResult):
            return result
        if self.fake:
            log.info("home-assistant: %s answered from fake data", tool)
        text = _text(result)
        done = None if result.is_error else confirmed(text)
        if done is None:  # Home Assistant didn't say it did it: neither do we
            log.info("home-assistant: %s not confirmed", tool)  # not what it said
            raise ConnectorError(
                "Home Assistant didn't confirm that, so I can't say it's done."
                if not result.is_error
                else "Home Assistant couldn't do that."
            )
        service = SERVICE.get((base, targets[0].domain), base)
        past = words(base, targets[0].domain, service)[1]
        return ToolResult(f"{past} {', '.join(done)}", self.fake)

    async def check(self, tool: str, arguments: dict | None = None, *, user: "User | None" = None):
        """Raises when the call is forbidden or not allowed for this person. Never acts. The gate
        asks this before it turns a call into an approval, so a forbidden call is refused and
        never put in front of anyone."""
        base = policy.base_tool(tool)
        if base not in OFFERED:
            raise Refused("I can't do that through Home Assistant.")
        if base == "GetLiveContext":
            return
        arguments = arguments or {}
        if base == LIGHT_SET:
            arguments = light_arguments(arguments)
        try:
            async with self._open() as client:
                targets, stop = await self._targets(client, arguments, base == LIGHT_SET)
                stop = stop or await self._stop(
                    base, FULL_NAME[base], arguments, targets, user, False
                )
        except Exception as err:  # boundary, as in `call`
            raise self._unreachable(err) from None
        if isinstance(stop, ConnectorError):  # a NeedsApproval is fine: that is where it is going
            raise stop

    async def _targets(
        self, client: Client, arguments: dict, light: bool = False
    ) -> tuple[list[LiveEntity], Exception | None]:
        """The devices a call would reach, as Home Assistant itself names them. A call that names
        no device, area or domain, or that goes by floor, can't be classified and is refused."""
        asked = {k: arguments[k] for k in ("name", "area", "domain") if arguments.get(k)}
        if not asked or arguments.get("floor"):
            return [], Refused("Tell me which device.")
        if light:  # so a lock's name finds nothing, and a mixed room gives its lights
            asked["domain"] = ["light"]
        res = await client.call_tool(LIVE_CONTEXT, asked)
        found = [] if res.is_error else parse_live_context(_text(res))
        if light and any(e.domain != "light" for e in found):
            return [], Refused("Only lights can be set.")
        name = arguments.get("name")
        if isinstance(name, str) and (exact := [e for e in found if e.called(name)]):
            return exact, None  # otherwise every device it might be, to be safe
        return found, None

    async def may_control(self, user: "User | None", entity: LiveEntity) -> bool:
        if user is None:  # an approved action, or the service itself
            return True
        if user.role == "guest" or not role_may(user.role, entity):
            return False
        if entity.area and self.room_store:
            room = await self.room_store.get_by_area_id(entity.area)
            if room and not await self.room_store.allows(room, user.id):
                return False
        return True

    async def _stop(
        self,
        base: str,
        tool: str,
        arguments: dict,
        targets: list[LiveEntity],
        user: "User | None",
        approved: bool,
    ) -> Exception | None:
        if not targets:  # not exposed to Assist: Home Assistant doesn't offer it, so neither do we
            return ConnectorError("I don't have a device like that.")
        for e in targets:
            if not await self.may_control(user, e):
                return Refused(policy.NOT_ALLOWED)
        risks = {
            e.name: policy.home_risk(
                e.domain, SERVICE.get((base, e.domain), base), e.name, e.device_class
            )
            for e in targets
        }
        if Risk.FORBIDDEN in risks.values():
            return Refused(policy.NEVER)
        if Risk.SENSITIVE in risks.values() and not approved:
            asking = [e for e in targets if risks[e.name] == Risk.SENSITIVE]
            to_do = words(base, asking[0].domain, SERVICE.get((base, asking[0].domain), base))[0]
            action = {"server": "home-assistant", "tool": tool, "input": arguments}
            asked, noun = arguments.get("name"), NOUN.get(asking[0].domain, "")
            if isinstance(asked, str) and asked.strip():  # what the sheet says it touches
                action["device"] = asked if noun in asked.lower() else f"{asked} {noun}".strip()
            return NeedsApproval(f"{to_do} {', '.join(e.name for e in asking)}", action)
        return None

    @staticmethod
    def _unreachable(err: Exception) -> ConnectorError:
        log.warning(
            "home-assistant call failed (%s)", type(err).__name__
        )  # no message: it could echo a URL
        return ConnectorError("I can't reach Home Assistant right now.")


def _type(schema: dict) -> str:
    """A parameter's type for the model: its own, or the first non-null one of an `anyOf`."""
    if "type" in schema:
        return schema["type"]
    kinds = [_type(o) for o in schema.get("anyOf", []) if o.get("type") != "null"]
    return kinds[0] if kinds else "any"


def _text(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))
