from contextlib import asynccontextmanager

import httpx2
import pytest
from mcp.server.transport_security import TransportSecuritySettings

from tests.conftest import HA_TOKEN
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.home_assistant import HomeAssistant, mentions_sensitive_target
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
    assert "living room lights: on (40%)" in state.text
    assert state.render().endswith("(demo data)") and state.fake


async def test_an_unexposed_device_is_an_error_not_a_crash():
    with pytest.raises(ConnectorError, match="No device called"):
        await HomeAssistant.make_fake().call("HassTurnOn", {"name": "toaster"})


@pytest.mark.parametrize(
    "tool,args",
    [
        ("HassLockUnlock", {"name": "front door"}),
        ("HassTurnOn", {"name": "Alarm panel"}),
        ("HassTurnOn", {"name": "the garage lights"}),
        ("HassTurnOff", {"name": "back_door"}),
        ("HassTurnOn", {"name": "FrontDoor"}),
    ],
)
async def test_lock_alarm_door_and_garage_targets_need_an_approval(tool, args):
    assert mentions_sensitive_target(tool, args)
    with pytest.raises(NeedsApproval) as needs:
        await HomeAssistant.make_fake().call(tool, args)
    assert needs.value.action["server"] == "home-assistant"


@pytest.mark.parametrize(
    "tool,args",
    [
        ("HassTurnOn", {"name": "living room lights"}),
        ("HassLightSet", {"name": "clock radio", "brightness": 10}),
        ("HassTurnOff", {"name": "bedroom lamp"}),
    ],
)
def test_ordinary_targets_do_not(tool, args):
    assert not mentions_sensitive_target(tool, args)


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
