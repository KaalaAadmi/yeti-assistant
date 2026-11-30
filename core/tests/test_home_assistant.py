from contextlib import asynccontextmanager

import httpx2
import pytest
from mcp.server.transport_security import TransportSecuritySettings

from tests.conftest import HA_TOKEN
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.home_assistant import HomeAssistant
from yeti.credentials import Credential

URL = "http://homelab:8123/api/mcp/assist"


@asynccontextmanager
async def live_ha():
    """The live client wired to the fake house in-process, recording every request."""
    house = make_fake_house()
    app = house.streamable_http_app(
        streamable_http_path="/api/mcp/assist",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    seen: list[tuple[str, str]] = []

    async def record(request):
        seen.append((str(request.url), request.headers.get("authorization", "")))

    def http_factory(headers):
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            headers=headers,
            event_hooks={"request": [record]},
        )

    async with app.router.lifespan_context(app):
        cred = Credential("home-assistant", "yeti", HA_TOKEN, URL)
        yield HomeAssistant.live(cred, http_factory), seen


async def test_only_the_items_uri_is_ever_requested():
    async with live_ha() as (ha, seen):
        await ha.tools()
        await ha.call("HassTurnOn", {"name": "living room lights"})
        await ha.call("GetLiveContext")
    assert seen
    assert {url for url, _ in seen} == {URL}
    assert not any(
        "/api/services" in url or "/api/states" in url or "/api/websocket" in url for url, _ in seen
    )


async def test_bearer_token_is_sent():
    async with live_ha() as (ha, seen):
        await ha.tools()
    assert {auth for _, auth in seen} == {f"Bearer {HA_TOKEN}"}


@pytest.mark.parametrize(
    "url",
    [
        "http://homelab:8123",
        "http://homelab:8123/api/",
        "http://homelab:8123/api/states",
        "http://homelab:8123/api/services/light/turn_on",
        "ws://homelab:8123/api/websocket",
        None,
    ],
)
def test_an_item_that_is_not_the_device_control_url_is_refused(url):
    with pytest.raises(Refused):
        HomeAssistant.live(Credential("home-assistant", "yeti", HA_TOKEN, url))


async def test_live_client_lists_and_calls_what_the_url_offers():
    async with live_ha() as (ha, _):
        assert {"HassTurnOn", "HassTurnOff", "HassLightSet", "GetLiveContext"} <= set(
            await ha.tools()
        )
        result = await ha.call("HassTurnOn", {"name": "kitchen lights"})
    assert result.text == "Turned on kitchen lights" and not result.fake


async def test_fake_house_does_the_same_tools_and_marks_answers_as_demo_data():
    ha = HomeAssistant.make_fake()
    assert {"HassTurnOn", "HassTurnOff", "HassLightSet", "GetLiveContext"} <= set(await ha.tools())
    await ha.call("HassTurnOn", {"name": "living room lights"})
    await ha.call("HassLightSet", {"name": "living room lights", "brightness": 40})
    state = await ha.call("GetLiveContext")
    assert "names: living room lights\n  domain: light\n  state: on" in state.text
    assert state.render().endswith("(demo data)") and state.fake


async def test_an_unexposed_device_is_an_error_not_a_crash():
    with pytest.raises(ConnectorError, match="No device called"):
        await HomeAssistant.make_fake().call("HassTurnOn", {"name": "toaster"})


# Q18, both directions of every pair. The rule is the entity's domain plus the service the tool
# ends up calling, so the same tool is harmless on a light and an unlock on a lock.
FORBIDDEN_CALLS = [
    ("HassTurnOff", "front door"),  # lock.unlock
    ("HassTurnOn", "garage door"),  # cover.open_cover on a garage
    ("HassAlarmDisarm", "house alarm"),  # alarm_control_panel.alarm_disarm
]
SENSITIVE_CALLS = [
    ("HassTurnOn", "front door"),  # lock.lock
    ("HassTurnOff", "garage door"),  # cover.close_cover on a garage
    ("HassAlarmArm", "house alarm"),  # alarm_control_panel.alarm_arm_away
]
FREE_CALLS = [
    ("HassTurnOn", "living room lights"),
    ("HassTurnOn", "garage lights"),  # the word "garage" doesn't make a light sensitive
    ("HassTurnOff", "bedroom lamp"),
    ("HassTurnOn", "window blind"),  # a cover that isn't a garage
    ("HassTurnOff", "window blind"),
]


@pytest.mark.parametrize("tool,name", FORBIDDEN_CALLS)
async def test_unlock_garage_open_and_disarm_are_refused_even_when_approved(tool, name):
    ha = HomeAssistant.make_fake()
    for approved in (False, True):
        with pytest.raises(Refused, match="never"):
            await ha.call(tool, {"name": name}, approved=approved)
    assert f"names: {name}" in (await ha.call("GetLiveContext")).text  # and nothing changed


@pytest.mark.parametrize("tool,name", SENSITIVE_CALLS)
async def test_locking_closing_the_garage_and_arming_wait_for_an_approval_then_run(tool, name):
    ha = HomeAssistant.make_fake()
    with pytest.raises(NeedsApproval) as needs:
        await ha.call(tool, {"name": name})
    assert needs.value.action == {"server": "home-assistant", "tool": tool, "input": {"name": name}}
    assert (await ha.call(tool, {"name": name}, approved=True)).text


@pytest.mark.parametrize("tool,name", FREE_CALLS)
async def test_ordinary_devices_run_without_an_approval(tool, name):
    assert (await HomeAssistant.make_fake().call(tool, {"name": name})).text


def test_the_rule_table_is_keyed_on_domain_and_service_not_the_tool_name():
    from yeti import policy
    from yeti.connectors.base import Risk

    assert policy.home_risk("lock", "unlock", "front door") == Risk.FORBIDDEN
    assert policy.home_risk("lock", "lock", "front door") == Risk.SENSITIVE
    assert policy.home_risk("cover", "open_cover", "garage door") == Risk.FORBIDDEN
    assert policy.home_risk("cover", "close_cover", "garage door") == Risk.SENSITIVE
    assert policy.home_risk("cover", "open_cover", "window blind") == Risk.WRITE
    assert policy.home_risk("alarm_control_panel", "alarm_disarm", "alarm") == Risk.FORBIDDEN
    for mode in ("home", "away", "night", "vacation", "custom_bypass"):
        assert policy.home_risk("alarm_control_panel", f"alarm_arm_{mode}", "a") == Risk.SENSITIVE
    assert policy.home_risk("alarm_control_panel", "alarm_trigger", "a") == Risk.FORBIDDEN
    assert policy.home_risk("light", "turn_on", "garage lights") == Risk.WRITE


async def test_unreachable_home_assistant_gives_a_plain_error_without_the_token(caplog):
    def broken(headers):
        return httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda r: httpx2.Response(500)), headers=headers
        )

    ha = HomeAssistant.live(Credential("home-assistant", "yeti", HA_TOKEN, URL), broken)
    with pytest.raises(ConnectorError, match="can't reach Home Assistant") as err:
        await ha.tools()
    assert HA_TOKEN not in str(err.value) and all(
        HA_TOKEN not in r.getMessage() for r in caplog.records
    )


async def test_signatures_name_each_tools_arguments():
    sigs = await HomeAssistant.make_fake().signatures()
    assert "HassTurnOn(name: string)" in sigs
    assert "HassLightSet(name: string, brightness: integer)" in sigs
    assert "GetLiveContext()" in sigs
