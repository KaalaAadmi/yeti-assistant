"""A fake Home Assistant: the tools and answers Device control gives, over an in-memory house.

Shaped from a real Home Assistant (2026.12, Demo integration), measured in milestone 7's close:
- tools are prefixed (`intent__HassTurnOn`, `light__HassLightSet`, `homeassistant__GetLiveContext`);
- `GetLiveContext` answers `{"result": "Live Context: ..."}` with `names:`, `domain:`, a quoted
  `state:`, `areas:` (the area's name) and an `attributes:` block;
- an intent answers `{"response_type": "action_done", "data": {"success": [...], "failed": []}}`;
- a device can be named by its name or its entity id, and an intent with no name acts on every
  match of its `domain` and `area`;
- there is no arm or disarm intent: turning an alarm panel on or off fails.
"""

import json
import re

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

# name -> (domain, state, area name)
HOUSE: dict[str, tuple[str, str, str | None]] = {
    "Living Room Lights": ("light", "off", "Living Room"),
    "Movie Night": ("scene", "scening", "Living Room"),
    "Window Blind": ("cover", "closed", "Living Room"),
    "Kitchen Lights": ("light", "off", "Kitchen"),
    "Coffee Machine Plug": ("switch", "off", "Kitchen"),
    "Hall Light": ("light", "off", "Hall"),
    "Front Door": ("lock", "locked", "Hall"),
    "Bedroom Lamp": ("light", "off", "Arnav's Bedroom"),
    "Fan Plug": ("switch", "off", "Arnav's Bedroom"),
    "Garage Lights": ("light", "off", "Garage"),
    "Garage Door": ("cover", "closed", "Garage"),
    "House Alarm": ("alarm_control_panel", "disarmed", None),
    "Morning Announcement": ("script", "off", None),
}
DEVICE_CLASS = {"Garage Door": "garage", "Window Blind": "blind"}

# On and off land on these states, as Home Assistant's intents do: on a lock, "on" is lock and
# "off" is unlock; on a cover, "on" is open and "off" is close.
SWITCHED = {
    "light": ("on", "off"),
    "switch": ("on", "off"),
    "lock": ("locked", "unlocked"),
    "cover": ("open", "closed"),
    "scene": ("scening", "scening"),
    "script": ("running", "off"),
}
HEADER = "Live Context: An overview of the areas and the devices in this smart home:"


def entity_id(name: str, domain: str) -> str:
    return f"{domain}.{re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')}"


def make_fake_house() -> MCPServer:
    things = {name: list(thing) for name, thing in HOUSE.items()}  # name -> [domain, state, area]
    server = MCPServer("fake-home-assistant")
    levels: dict[str, int] = {}  # a light's brightness percent, kept while it is off

    def matching(name, area, domain) -> list[str]:
        domains = [domain] if isinstance(domain, str) else (domain or [])
        if not (name or area or domains):
            raise ToolError("Error calling tool: no name, area or domain given")
        return [
            n
            for n, (d, _, a) in things.items()
            if (not name or name.strip().lower() in (n.lower(), entity_id(n, d)))
            and (not area or (a or "").lower() == area.strip().lower())
            and (not domains or d in domains)
        ]

    def confirmed(names: list[str]) -> str:
        done = [{"name": n, "type": "entity", "id": entity_id(n, things[n][0])} for n in names]
        return json.dumps(
            {"speech": {}, "response_type": "action_done", "data": {"success": done, "failed": []}}
        )

    def switch(on: bool, name, area, domain) -> str:
        found = matching(name, area, domain)
        if not found:
            raise ToolError(
                f"Error calling tool: No entities matched the name (given name {name!r})"
            )
        verb = "turn_on" if on else "turn_off"
        for n in found:
            if things[n][0] not in SWITCHED:  # an alarm panel: Home Assistant has no intent for it
                eid = entity_id(n, things[n][0])
                raise ToolError(f"Error calling tool: Failed to call {verb} for: ['{eid}']")
        for n in found:
            things[n][1] = SWITCHED[things[n][0]][0 if on else 1]
        return confirmed(found)  # a light comes back at the level it had

    @server.tool(name="intent__HassTurnOn")
    def turn_on(
        name: str | None = None,
        area: str | None = None,
        floor: str | None = None,
        domain: list[str] | None = None,
        device_class: list[str] | None = None,
    ) -> str:
        return switch(True, name, area, domain)

    @server.tool(name="intent__HassTurnOff")
    def turn_off(
        name: str | None = None,
        area: str | None = None,
        floor: str | None = None,
        domain: list[str] | None = None,
        device_class: list[str] | None = None,
    ) -> str:
        return switch(False, name, area, domain)

    @server.tool(name="light__HassLightSet")
    def light_set(
        name: str | None = None,
        area: str | None = None,
        brightness: int | None = None,
        color: str | None = None,  # accepted, never reported: the real context shows no colour
        temperature: int | None = None,
    ) -> str:
        found = matching(name, area, ["light"])
        if not found:
            raise ToolError(
                f"Error calling tool: No entities matched the name (given name {name!r})"
            )
        for n in found:
            level = levels.get(n, 100) if brightness is None else max(0, min(100, brightness))
            things[n][1] = "on" if level else "off"
            if level:
                levels[n] = level
        return confirmed(found)

    @server.tool(name="homeassistant__GetLiveContext")
    def live_context(
        name: str | None = None, domain: str | list[str] | None = None, area: str | None = None
    ) -> str:
        domains = [domain] if isinstance(domain, str) else (domain or [])
        found = [
            n
            for n, (d, _, a) in things.items()
            if (not name or name.strip().lower() in (n.lower(), entity_id(n, d)))
            and (not area or (a or "").lower() == area.strip().lower())
            and (not domains or d in domains)
        ]
        if not found:
            raise ToolError(json.dumps({"error": f"No exposed entities matched name {name!r}"}))
        blocks = []
        for n in found:
            d, state, a = things[n]
            block = (
                f"- names: {n}\n  domain: {d}\n  state: {state!r}"
                if state in ("on", "off")
                else (f"- names: {n}\n  domain: {d}\n  state: {state}")
            )
            if a:
                block += f"\n  areas: {a}"
            if n in DEVICE_CLASS:
                block += f"\n  attributes:\n    device_class: {DEVICE_CLASS[n]}"
            if d == "light" and state == "on":
                pct = levels.get(n, 100)
                block += f"\n  attributes:\n    brightness: '{round(pct * 2.55)}'"
                block += f"\n    brightness_pct: '{pct}'"
            blocks.append(block)
        return json.dumps({"result": "\n".join([HEADER, *blocks])})

    return server
