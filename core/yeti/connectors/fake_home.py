"""A fake Home Assistant: the same MCP tools Device control offers, over an in-memory house."""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


def make_fake_house() -> MCPServer:
    lights = {  # brightness %
        "living room lights": 0,
        "kitchen lights": 0,
        "bedroom lamp": 0,
        "garage lights": 0,  # "garage" is a sensitive word: a call that needs approval and can run
    }
    server = MCPServer("fake-home-assistant")

    def known(name: str) -> str:
        key = name.strip().lower()
        if key not in lights:
            raise ToolError(f"No device called {name!r} is exposed")
        return key

    @server.tool()
    def HassTurnOn(name: str) -> str:
        lights[known(name)] = 100
        return f"Turned on {name}"

    @server.tool()
    def HassTurnOff(name: str) -> str:
        lights[known(name)] = 0
        return f"Turned off {name}"

    @server.tool()
    def HassLightSet(name: str, brightness: int) -> str:
        lights[known(name)] = max(0, min(100, brightness))
        return f"Set {name} to {lights[known(name)]}%"

    @server.tool()
    def GetLiveContext() -> str:
        return "\n".join(f"{n}: {'on' if b else 'off'} ({b}%)" for n, b in lights.items())

    return server
