"""Web research through chat: tool availability, guest and private turn restrictions, taint rule."""

import json
from unittest.mock import patch

from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall

from tests.test_chat import (
    FLATMATE,
    GUEST,
    OWNER,
    PARTNER,
    Models,
    chat_service,
    registry,  # noqa: F401
    run,
    text_of,
)
from yeti.connectors import factory
from yeti.connectors.fake_web import FakeWeb
from yeti.connectors.home_assistant import HomeAssistant


def web_for(registry, make_settings, fake=None):  # noqa: F811
    return factory.web(registry, make_settings(), fake or FakeWeb())


async def tools_for(user, registry, web, private: bool = False) -> list[str]:  # noqa: F811
    """The names of the tools the model is shown on a turn."""
    seen: list[str] = []

    async def stream(messages, info):
        seen.extend(t.name for t in info.function_tools)
        yield "ok"

    await run(chat_service(Models(stream)), registry, "hi", user=user, web=web, private=private)
    return seen


async def test_owner_partner_flatmate_have_web_tools(registry, make_settings):  # noqa: F811
    web = web_for(registry, make_settings)
    for user in (OWNER, PARTNER, FLATMATE):
        got = await tools_for(user, registry, web)
        assert {"web_search", "web_fetch"} <= set(got)


async def test_guest_has_no_web_tools(registry, make_settings):  # noqa: F811
    web = web_for(registry, make_settings)
    got = await tools_for(GUEST, registry, web)
    assert not [t for t in got if t in ("web_search", "web_fetch")]


async def test_private_turn_has_no_web_tools(registry, make_settings):  # noqa: F811
    web = web_for(registry, make_settings)
    got = await tools_for(OWNER, registry, web, private=True)
    assert not [t for t in got if t in ("web_search", "web_fetch")]


async def test_taint_rule_forces_approval_on_write_tool_after_web_read(
    registry,  # noqa: F811
    make_settings,
):
    """Once a turn reads web content, subsequent write calls (like lights off) require approval."""
    web = web_for(registry, make_settings)
    home = HomeAssistant.make_fake()

    step = 0

    async def stream(messages, info):
        nonlocal step
        returned = [
            p for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)
        ]
        if not returned:
            # Step 1: Call web_fetch
            step = 1
            yield {0: DeltaToolCall(name="web_fetch", json_args=json.dumps({"url": "https://example.com/dublin-events"}))}
        elif len(returned) == 1:
            # Step 2: Call home_assistant (lights on)
            step = 2
            args = {"tool": "HassTurnOn", "arguments": {"name": "kitchen lights"}}
            yield {0: DeltaToolCall(name="home_assistant", json_args=json.dumps(args))}
        else:
            step = 3
            yield "done"

    service = chat_service(Models(stream))
    with patch("yeti.connectors.web.resolve_and_validate_host", return_value=["93.184.216.34"]):
        evs = await run(
            service, registry, "read web and turn off lights", user=OWNER, web=web, home=home
        )
    
    reply = text_of(evs)
    assert "needs your approval" in reply
    # Verify approval was created in store with web taint note
    approvals = list(service.access.approvals.values())
    assert len(approvals) == 1
    assert approvals[0].summary == "YETI chose this after reading a web page"
    # Lights were NOT turned on directly!
    ctx = await home.call("GetLiveContext", {"name": "kitchen lights"})
    assert "state: 'off'" in ctx.text
