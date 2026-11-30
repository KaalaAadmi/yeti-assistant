"""A fake Home Assistant: the same MCP tools Device control offers, over an in-memory house.

`GetLiveContext` lists each device as `- names: ...` / `domain: ...` / `state: ...`, the way Device
control does, so the client can learn a device's domain before it acts (see `home_assistant.py`).
"""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

# name -> (domain, state)
HOUSE = {
    "living room lights": ("light", "off"),
    "kitchen lights": ("light", "off"),
    "bedroom lamp": ("light", "off"),
    "garage lights": ("light", "off"),  # a light with "garage" in its name is still only a light
    "front door": ("lock", "locked"),
    "garage door": ("cover", "closed"),
    "window blind": ("cover", "closed"),
    "house alarm": ("alarm_control_panel", "disarmed"),
}
# HassTurnOn / HassTurnOff land on these states, as Home Assistant's intents do: on a lock, "on" is
# lock and "off" is unlock; on a cover, "on" is open and "off" is close.
SWITCHED = {"light": ("on", "off"), "lock": ("locked", "unlocked"), "cover": ("open", "closed")}


def make_fake_house() -> MCPServer:
    things = {name: list(thing) for name, thing in HOUSE.items()}  # name -> [domain, state]
    server = MCPServer("fake-home-assistant")

    def known(name: str, *domains: str) -> str:
        key = name.strip().lower()
        if key not in things or (domains and things[key][0] not in domains):
            raise ToolError(f"No device called {name!r} is exposed")
        return key

    def switch(name: str, on: bool) -> str:
        key = known(name, *SWITCHED)
        things[key][1] = SWITCHED[things[key][0]][0 if on else 1]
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

    # ponytail: Device control has no alarm intents today. These two stand in for them, so the
    # alarm rules can be tested.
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
        return "\n".join(
            f"- names: {name}\n  domain: {domain}\n  state: {state}"
            for name, (domain, state) in things.items()
        )

    return server
