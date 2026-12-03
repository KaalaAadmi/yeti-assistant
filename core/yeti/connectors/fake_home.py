"""A fake Home Assistant: the same MCP tools Device control offers, over an in-memory house.

`GetLiveContext` lists each device as `- names: ...` / `domain: ...` / `state: ...` / `area: ...`,
the way Device control does, so the client can learn a device's domain and area before it acts.
"""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

# name -> [domain, state, area]
HOUSE: dict[str, tuple[str, str, str | None]] = {
    "living room lights": ("light", "off", "living_room"),
    "movie night": ("scene", "scening", "living_room"),
    "window blind": ("cover", "closed", "living_room"),
    "kitchen lights": ("light", "off", "kitchen"),
    "coffee machine plug": ("switch", "off", "kitchen"),
    "hall light": ("light", "off", "hall"),
    "front door": ("lock", "locked", "hall"),
    "bedroom lamp": ("light", "off", "arnav_bedroom"),
    "fan plug": ("switch", "off", "arnav_bedroom"),
    "garage lights": ("light", "off", "garage"),
    "garage door": ("cover", "closed", "garage"),
    "house alarm": ("alarm_control_panel", "disarmed", None),
    "morning announcement": ("script", "off", None),
}

AREAS: dict[str, str] = {
    "living_room": "Living Room",
    "kitchen": "Kitchen",
    "hall": "Hall",
    "arnav_bedroom": "Arnav's Bedroom",
    "garage": "Garage",
}

# HassTurnOn / HassTurnOff land on these states, as Home Assistant's intents do: on a lock, "on" is
# lock and "off" is unlock; on a cover, "on" is open and "off" is close.
SWITCHED = {
    "light": ("on", "off"),
    "switch": ("on", "off"),
    "lock": ("locked", "unlocked"),
    "cover": ("open", "closed"),
    "scene": ("scening", "scening"),
    "script": ("running", "off"),
}


def make_fake_house() -> MCPServer:
    things = {name: list(thing) for name, thing in HOUSE.items()}  # name -> [domain, state, area]
    server = MCPServer("fake-home-assistant")

    def known(name: str, *domains: str) -> str:
        key = name.strip().lower()
        if key not in things or (domains and things[key][0] not in domains):
            raise ToolError(f"No device called {name!r} is exposed")
        return key

    def switch(name: str, on: bool) -> str:
        key = known(name, *SWITCHED)
        domain = things[key][0]
        things[key][1] = SWITCHED[domain][0 if on else 1]
        if domain == "scene":
            return f"Activated {name}"
        if domain == "script":
            return f"Ran {name}"
        return f"Turned {'on' if on else 'off'} {name}"

    @server.tool()
    def HassTurnOn(name: str) -> str:
        return switch(name, True)

    @server.tool()
    def HassTurnOff(name: str) -> str:
        return switch(name, False)

    @server.tool()
    def HassLightSet(name: str, brightness: int) -> str:
        key = known(name, "light")
        level = max(0, min(100, brightness))
        things[key][1] = "on" if level else "off"
        return f"Set {name} to {level}%"

    @server.tool()
    def HassAlarmArm(name: str) -> str:
        things[known(name, "alarm_control_panel")][1] = "armed_away"
        return f"Armed {name}"

    @server.tool()
    def HassAlarmDisarm(name: str) -> str:
        things[known(name, "alarm_control_panel")][1] = "disarmed"
        return f"Disarmed {name}"

    @server.tool()
    def GetLiveContext() -> str:
        lines = []
        for name, data in things.items():
            domain, state = data[0], data[1]
            area = data[2] if len(data) > 2 else None
            entry = f"- names: {name}\n  domain: {domain}\n  state: {state}"
            if area:
                entry += f"\n  area: {area}"
            lines.append(entry)
        return "\n".join(lines)

    return server
