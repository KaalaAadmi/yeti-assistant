import json
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
from mcp.server.transport_security import TransportSecuritySettings

from tests.conftest import HA_TOKEN
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.home_assistant import HomeAssistant, confirmed, parse_live_context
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


ON, OFF = "intent__HassTurnOn", "intent__HassTurnOff"


async def test_only_the_items_uri_is_ever_requested():
    async with live_ha() as (ha, seen):
        await ha.tools()
        await ha.call(ON, {"name": "living room lights"})
        await ha.call("homeassistant__GetLiveContext")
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
        assert set(await ha.tools()) == {
            "intent__HassTurnOn",
            "intent__HassTurnOff",
            "light__HassLightSet",
            "homeassistant__GetLiveContext",
        }
        result = await ha.call(ON, {"name": "kitchen lights"})
    assert result.text == "Turned on Kitchen Lights" and not result.fake


async def test_a_tool_name_without_its_prefix_still_reaches_the_prefixed_tool():
    ha = HomeAssistant.make_fake()
    assert (
        await ha.call("HassTurnOn", {"name": "kitchen lights"})
    ).text == "Turned on Kitchen Lights"


async def test_fake_house_does_the_same_tools_and_marks_answers_as_demo_data():
    ha = HomeAssistant.make_fake()
    await ha.call(ON, {"name": "living room lights"})
    await ha.call("light__HassLightSet", {"name": "living room lights", "brightness": 40})
    state = await ha.call("GetLiveContext", {"name": "living room lights"})
    assert "names: Living Room Lights\n  domain: light\n  state: 'on'" in state.text
    assert state.render().endswith("(demo data)") and state.fake


async def test_an_unexposed_device_is_an_error_not_a_crash():
    with pytest.raises(ConnectorError, match="don't have a device"):
        await HomeAssistant.make_fake().call(ON, {"name": "toaster"})


# Q18, both directions of every pair. The rule is the entity's domain plus the service the tool
# ends up calling, so the same tool is harmless on a light and an unlock on a lock.
FORBIDDEN_CALLS = [
    (OFF, "front door"),  # lock.unlock
    (ON, "garage door"),  # cover.open_cover on a garage
    (OFF, "house alarm"),  # alarm_control_panel.alarm_disarm
]
SENSITIVE_CALLS = [
    (ON, "front door"),  # lock.lock
    (OFF, "garage door"),  # cover.close_cover on a garage
    (ON, "house alarm"),  # alarm_control_panel.alarm_arm_away
]
FREE_CALLS = [
    (ON, "living room lights"),
    (ON, "garage lights"),  # the word "garage" doesn't make a light sensitive
    (OFF, "bedroom lamp"),
    (ON, "window blind"),  # a cover that isn't a garage
    (OFF, "window blind"),
]


@pytest.mark.parametrize("tool,name", FORBIDDEN_CALLS)
async def test_unlock_garage_open_and_disarm_are_refused_even_when_approved(tool, name):
    ha = HomeAssistant.make_fake()
    before = (await ha.call("GetLiveContext", {"name": name})).text
    for approved in (False, True):
        with pytest.raises(Refused, match="never"):
            await ha.call(tool, {"name": name}, approved=approved)
    assert (await ha.call("GetLiveContext", {"name": name})).text == before  # nothing changed


@pytest.mark.parametrize("tool,name", SENSITIVE_CALLS)
async def test_locking_closing_the_garage_and_arming_wait_for_an_approval(tool, name):
    ha = HomeAssistant.make_fake()
    with pytest.raises(NeedsApproval) as needs:
        await ha.call(tool, {"name": name})
    action = needs.value.action
    assert {k: action[k] for k in ("server", "tool", "input")} == {
        "server": "home-assistant",
        "tool": tool,
        "input": {"name": name},
    }


@pytest.mark.parametrize(
    "tool,name,device",
    [
        (ON, "front door", "front door lock"),
        (OFF, "garage door", "garage door"),
        (ON, "house alarm", "house alarm"),
    ],
)
async def test_the_stored_action_says_what_the_sheet_shows_as_the_device(tool, name, device):
    ha = HomeAssistant.make_fake()
    with pytest.raises(NeedsApproval) as needs:
        await ha.call(tool, {"name": name})
    assert needs.value.action["device"] == device


@pytest.mark.parametrize("tool,name", SENSITIVE_CALLS[:2])
async def test_an_approved_lock_or_garage_close_runs_and_says_what_home_assistant_confirmed(
    tool, name
):
    result = await HomeAssistant.make_fake().call(tool, {"name": name}, approved=True)
    assert result.text in ("Locked Front Door", "Closed Garage Door")


async def test_an_approved_arm_does_not_say_done_because_home_assistant_cannot_arm_it():
    """Real Device control has no alarm intent (Q35): the call fails, and so does YETI's answer."""
    with pytest.raises(ConnectorError, match="couldn't do that"):
        await HomeAssistant.make_fake().call(ON, {"name": "house alarm"}, approved=True)


@pytest.mark.parametrize("tool,name", FREE_CALLS)
async def test_ordinary_devices_run_without_an_approval(tool, name):
    assert (await HomeAssistant.make_fake().call(tool, {"name": name})).text


@pytest.mark.parametrize(
    "tool,arguments",
    [
        (OFF, {"domain": ["lock"]}),  # every lock
        (OFF, {"area": "Hall", "domain": ["lock"]}),
        (ON, {"domain": ["cover"], "area": "Garage"}),  # opens the garage
        (OFF, {"area": "Hall"}),  # a whole area holds a lock
    ],
)
async def test_a_call_that_names_a_domain_or_area_is_classified_by_what_it_reaches(tool, arguments):
    """Measured on real Home Assistant: HassTurnOff with only a domain unlocked every lock."""
    ha = HomeAssistant.make_fake()
    with pytest.raises(Refused, match="never"):
        await ha.call(tool, arguments)
    assert "state: locked" in (await ha.call("GetLiveContext", {"name": "front door"})).text


async def test_closing_everything_in_an_area_waits_for_an_approval():
    with pytest.raises(NeedsApproval):
        await HomeAssistant.make_fake().call(OFF, {"area": "Garage", "domain": ["cover"]})


async def test_a_call_that_names_nothing_or_goes_by_floor_is_refused():
    ha = HomeAssistant.make_fake()
    for arguments in ({}, {"floor": "Ground"}, {"name": "hall light", "floor": "Ground"}):
        with pytest.raises(Refused):
            await ha.call(ON, arguments)


async def test_an_entity_id_is_the_same_device_as_its_name():
    ha = HomeAssistant.make_fake()
    with pytest.raises(Refused, match="never"):
        await ha.call(OFF, {"name": "lock.front_door"})


async def test_a_tool_that_is_not_offered_is_refused():
    with pytest.raises(Refused):
        await HomeAssistant.make_fake().call("vacuum__HassVacuumStart", {"name": "robot"})


async def test_the_garage_is_a_garage_by_its_device_class_not_only_its_name():
    parsed = parse_live_context(
        '{"result": "Live Context: x\\n- names: Big Door\\n  domain: cover\\n  state: closed\\n'
        '  attributes:\\n    device_class: garage\\n"}'
    )
    assert parsed[0].is_garage and parsed[0].name == "Big Door"


async def test_home_assistant_not_confirming_is_never_done():
    """A reply with no `action_done`, or with a failed target, is an error, not "Done"."""
    for text in (
        "{}",
        "not json",
        json.dumps({"response_type": "error", "data": {}}),
        json.dumps(
            {
                "response_type": "action_done",
                "data": {"success": [{"name": "A"}], "failed": [{"name": "B"}]},
            }
        ),
        json.dumps({"response_type": "action_done", "data": {"success": [], "failed": []}}),
    ):
        assert confirmed(text) is None
    assert confirmed(
        json.dumps(
            {"response_type": "action_done", "data": {"success": [{"name": "A"}], "failed": []}}
        )
    ) == ["A"]


async def test_the_real_live_context_sample_parses():
    entities = {
        e.name: e
        for e in parse_live_context(
            (Path(__file__).parent / "fixtures" / "ha_live_context.json").read_text()
        )
    }
    assert entities["Bed Light"].area == "Bedroom" and entities["Bed Light"].state == "off"
    assert entities["Garage Door"].is_garage and entities["Garage Door"].device_class == "garage"
    assert entities["Front Door"].domain == "lock" and entities["Front Door"].area is None
    assert entities["Security"].domain == "alarm_control_panel"
    assert "Ceiling Lights" not in entities  # not exposed to Assist, so not in the answer


def test_the_rule_table_is_keyed_on_domain_and_service_not_the_tool_name():
    from yeti import policy
    from yeti.connectors.base import Risk

    assert policy.home_risk("lock", "unlock", "front door") == Risk.FORBIDDEN
    assert policy.home_risk("lock", "lock", "front door") == Risk.SENSITIVE
    assert policy.home_risk("cover", "open_cover", "garage door") == Risk.FORBIDDEN
    assert policy.home_risk("cover", "close_cover", "garage door") == Risk.SENSITIVE
    assert policy.home_risk("cover", "open_cover", "gate", "garage") == Risk.FORBIDDEN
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
    assert any(s.startswith("intent__HassTurnOn(name: string") for s in sigs)
    assert any(s.startswith("light__HassLightSet(name: string") for s in sigs)
    assert any(s.startswith("homeassistant__GetLiveContext(") for s in sigs)
