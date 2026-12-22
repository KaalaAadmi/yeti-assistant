"""`light_set`: values checked in core, only lights reachable, private rooms stay private."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from tests.memory import boot
from tests.test_home import ARNAV, BEDROOM, MARCO, room_of, who
from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.home_assistant import HomeAssistant, light_arguments
from yeti.home import HomeService, MemoryRooms

LIGHT_SET = "light__HassLightSet"


@pytest.mark.parametrize(
    "given",
    [
        {"brightness": 0},
        {"brightness": 100},
        {"temperature": 2500},
        {"temperature": 6500, "brightness": 30},
        {"color": "darkorange"},
    ],
)
def test_values_in_range_pass_unchanged(given):
    assert light_arguments({"name": "Hall Light", **given}) == {"name": "Hall Light", **given}


@pytest.mark.parametrize(
    "given",
    [
        {},  # nothing to set
        {"brightness": -1},
        {"brightness": 101},
        {"brightness": True},
        {"brightness": "50"},
        {"brightness": 50.5},
        {"temperature": 2499},
        {"temperature": 6501},
        {"color": "#ff0000"},
        {"color": "warm orange"},
        {"color": [255, 0, 0]},
        {"color": "red", "temperature": 3000},
        {"brightness": 50, "transition": 600},
        {"brightness": 50, "rgb_color": [1, 2, 3]},
        {"brightness": 50, "domain": ["lock"]},
        {"brightness": 50, "domain": ["light", "lock"]},
        {"brightness": 50, "floor": "Ground"},
        {"brightness": 50, "name": "  "},
        {"brightness": 50, "name": ["Hall Light", "Front Door"]},
    ],
)
def test_values_out_of_range_and_unknown_keys_are_refused(given):
    with pytest.raises(Refused):
        light_arguments({"name": "Hall Light", **given})


def test_the_light_domain_and_empty_optionals_are_dropped():
    given = {"name": "Hall Light", "domain": ["light"], "brightness": 5, "color": None}
    assert light_arguments(given) == {"name": "Hall Light", "brightness": 5}


async def state_of(ha, name):
    return next(e for e in await ha.live_context() if e.name == name)


@pytest.mark.parametrize(
    "target",
    [
        {"name": "Front Door"},
        {"name": "Garage Door"},
        {"name": "House Alarm"},
        {"name": "Fan Plug"},
        {"name": "lock.front_door"},
        {"name": "Front Door", "domain": ["lock"]},
        {"area": "Arnav's Bedroom", "domain": ["switch"]},
    ],
)
async def test_light_set_refuses_crafted_requests(target):
    ha = HomeAssistant.make_fake()
    before = {e.name: e.state for e in await ha.live_context()}
    for approved in (False, True):
        with pytest.raises(ConnectorError):
            await ha.call(LIGHT_SET, {**target, "brightness": 50}, approved=approved)
    assert {e.name: e.state for e in await ha.live_context()} == before


async def test_an_area_with_a_lock_in_it_sets_only_its_light():
    ha = HomeAssistant.make_fake()
    result = await ha.call(LIGHT_SET, {"area": "Hall", "brightness": 40})
    assert "Set Hall Light" in result.text
    assert (await state_of(ha, "Hall Light")).brightness == 40
    assert (await state_of(ha, "Front Door")).state == "locked"


async def test_the_fake_house_keeps_state_across_clients_and_reports_brightness():
    house = make_fake_house()
    await HomeAssistant.make_fake(house=house).call(
        LIGHT_SET, {"name": "Hall Light", "color": "red", "brightness": 30}
    )
    light = await state_of(HomeAssistant.make_fake(house=house), "Hall Light")
    assert (light.state, light.brightness) == ("on", 30)
    await HomeAssistant.make_fake(house=house).call(
        LIGHT_SET, {"name": "Hall Light", "brightness": 0}
    )
    assert (await state_of(HomeAssistant.make_fake(house=house), "Hall Light")).state == "off"


async def test_light_set_keeps_marco_out_of_arnavs_bedroom():
    rooms = MemoryRooms()
    ha = HomeAssistant.make_fake(room_store=rooms)
    await HomeService(ha, rooms).sync_rooms()
    arnav, marco = User(uuid4(), "Arnav", "owner"), User(uuid4(), "Marco", "flatmate")
    await rooms.set_privacy((await rooms.get_by_area_id(BEDROOM)).id, arnav.id)
    for target in ({"name": "Bedroom Lamp"}, {"area": BEDROOM}):
        with pytest.raises(Refused, match=policy.NOT_ALLOWED):
            await ha.call(LIGHT_SET, {**target, "brightness": 50}, user=marco)
        with pytest.raises(Refused):
            await ha.check(LIGHT_SET, {**target, "brightness": 50}, user=marco)
    assert (await state_of(ha, "Bedroom Lamp")).state == "off"
    await ha.call(LIGHT_SET, {"name": "Bedroom Lamp", "brightness": 50}, user=arnav)
    assert (await state_of(ha, "Bedroom Lamp")).brightness == 50


def test_the_button_route_sets_a_light_refuses_marco_and_logs_both(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        client.get("/v1/home/rooms", headers=ARNAV)
        bedroom = room_of(client, BEDROOM)
        client.patch(
            f"/v1/home/rooms/{bedroom['id']}",
            json={"private_to": who(client, ARNAV)},
            headers=ARNAV,
        )

        def act(headers, **body):
            return client.post(
                "/v1/home/actions", json={"action": "light_set", **body}, headers=headers
            )

        done = act(ARNAV, name="Bedroom Lamp", color="darkorange", brightness=30)
        assert done.status_code == 200, done.text
        lamp = next(d for d in room_of(client, BEDROOM)["devices"] if d["name"] == "Bedroom Lamp")
        assert (lamp["state"], lamp["brightness"]) == ("on", 30)
        assert act(ARNAV, name="Bedroom Lamp", brightness=0).status_code == 200
        assert act(ARNAV, name="Bedroom Lamp", brightness=True).status_code == 422
        assert act(ARNAV, name="Bedroom Lamp", temperature=9000).status_code == 400
        refused = act(MARCO, name="Bedroom Lamp", brightness=80)
        assert refused.status_code == 400 and policy.NOT_ALLOWED in refused.json()["detail"]
        assert [c["result"] for c in access.calls] == ["ok", "ok", "denied", "denied"]


async def test_a_house_that_ignores_the_domain_filter_still_reaches_no_lock():
    house = make_fake_house()

    def everything(name: str | None = None, domain: list[str] | None = None) -> str:
        return (
            '{"result": "Live Context: x:\\n- names: Front Door\\n  domain: lock'
            '\\n  state: locked"}'
        )

    house.remove_tool("homeassistant__GetLiveContext")
    house.add_tool(everything, name="homeassistant__GetLiveContext")
    with pytest.raises(Refused, match="Only lights"):
        await HomeAssistant.make_fake(house=house).call(
            LIGHT_SET, {"name": "Front Door", "brightness": 5}
        )


def test_every_swatch_and_preset_in_the_design_tokens_is_accepted():
    tokens = json.loads((Path(__file__).parents[2] / "docs/design/tokens.json").read_text())
    for swatch in tokens["light"]["swatches"]:
        assert light_arguments({"name": "x", "color": swatch["css"]})
    for preset in tokens["light"]["presets"]:
        given = {k: preset[k] for k in ("temperature", "brightness")}
        assert light_arguments({"name": "x", **given})
