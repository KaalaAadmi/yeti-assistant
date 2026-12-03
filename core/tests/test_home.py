"""Milestone 7: Home control, rooms, device permissions and privacy rules."""

import pytest
from uuid import UUID, uuid4

from tests.conftest import users_in
from tests.memory import MemoryAccess, SoftwarePasskey, boot
from tests.test_chat import MemoryChat, Models, calls_tool, events, text_of
from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, Risk
from yeti.connectors.fake_home import make_fake_house
from yeti.connectors.home_assistant import HomeAssistant, LiveEntity, parse_live_context
from yeti.home import HomeService, MemoryRooms, Room

ARNAV = {"X-Dev-User": "owner"}
PRIYA = {"X-Dev-User": "partner"}
MARCO = {"X-Dev-User": "flatmate"}
JESS = {"X-Dev-User": "guest"}


def ask(client, headers, message):
    reply = client.post("/v1/chat", json={"message": message}, headers=headers)
    return events(reply.text)


@pytest.fixture
def fake_home():
    return HomeAssistant.make_fake()


@pytest.fixture
def rooms_store():
    return MemoryRooms()


@pytest.mark.asyncio
async def test_room_store_upsert_and_privacy():
    store = MemoryRooms()
    room = await store.upsert_room("living_room", "Living Room")
    assert room.ha_area_id == "living_room"
    assert room.name == "Living Room"
    assert room.private_to is None

    # Upsert with same area id updates name if changed
    updated = await store.upsert_room("living_room", "Main Living Room")
    assert updated.id == room.id
    assert updated.name == "Main Living Room"

    # Set privacy
    user_id = uuid4()
    private_room = await store.set_privacy(room.id, user_id)
    assert private_room.private_to == user_id

    # Retrieve
    found = await store.get_room(room.id)
    assert found == private_room
    found_by_area = await store.get_by_area_id("living_room")
    assert found_by_area == private_room


@pytest.mark.asyncio
async def test_home_service_syncs_rooms_from_live_context():
    home = HomeAssistant.make_fake()
    rooms = MemoryRooms()
    service = HomeService(home, rooms)

    synced = await service.sync_rooms()
    area_ids = {r.ha_area_id for r in synced}
    assert "living_room" in area_ids
    assert "kitchen" in area_ids
    assert "hall" in area_ids
    assert "arnav_bedroom" in area_ids
    assert "garage" in area_ids


@pytest.mark.asyncio
async def test_home_service_rooms_for_different_roles():
    home = HomeAssistant.make_fake()
    rooms = MemoryRooms()
    service = HomeService(home, rooms)
    await service.sync_rooms()

    arnav = User(uuid4(), "Arnav", "owner")
    priya = User(uuid4(), "Priya", "partner")
    marco = User(uuid4(), "Marco", "flatmate")
    jess = User(uuid4(), "Jess", "guest")

    # Set arnav_bedroom private to Arnav
    bedroom = await rooms.get_by_area_id("arnav_bedroom")
    await rooms.set_privacy(bedroom.id, arnav.id)

    # 1. Guest gets empty list
    assert await service.rooms_for(jess) == []

    # 2. Owner sees bedroom and global devices
    arnav_rooms = await service.rooms_for(arnav)
    arnav_room_names = {r["name"] for r in arnav_rooms}
    assert "Arnav's Bedroom" in arnav_room_names
    assert "House" in arnav_room_names  # global devices

    # 3. Priya (partner) sees shared rooms but NOT Arnav's private bedroom
    priya_rooms = await service.rooms_for(priya)
    priya_room_names = {r["name"] for r in priya_rooms}
    assert "Arnav's Bedroom" not in priya_room_names
    assert "Living Room" in priya_room_names
    assert "Kitchen" in priya_room_names

    # 4. Marco (flatmate) sees shared rooms with lights/plugs/scenes only
    marco_rooms = await service.rooms_for(marco)
    marco_room_names = {r["name"] for r in marco_rooms}
    assert "Arnav's Bedroom" not in marco_room_names
    assert "Living Room" in marco_room_names
    # Check that locks/alarms/garages are excluded for flatmate in shared rooms
    hall_room = next(r for r in marco_rooms if r["ha_area_id"] == "hall")
    hall_devices = {d["name"] for d in hall_room["devices"]}
    assert "hall light" in hall_devices
    assert "front door" not in hall_devices  # lock is excluded


@pytest.mark.asyncio
async def test_home_actions_execution_and_privacy():
    rooms = MemoryRooms()
    home = HomeAssistant.make_fake(room_store=rooms)
    service = HomeService(home, rooms)
    await service.sync_rooms()

    arnav = User(uuid4(), "Arnav", "owner")
    marco = User(uuid4(), "Marco", "flatmate")

    # Private room
    bedroom = await rooms.get_by_area_id("arnav_bedroom")
    await rooms.set_privacy(bedroom.id, arnav.id)

    # Allowed for Arnav: turn on bedroom lamp
    res = await service.execute_action(arnav, "on", "bedroom lamp")
    assert "Turned on bedroom lamp" in res.text

    # Refused for Marco: bedroom lamp is private to Arnav
    with pytest.raises(Refused) as exc:
        await service.execute_action(marco, "on", "bedroom lamp")
    assert str(exc.value) == policy.NOT_ALLOWED

    # Allowed for Marco: living room lights
    res_living = await service.execute_action(marco, "off", "living room lights")
    assert "Turned off living room lights" in res_living.text

    # Allowed for Marco: scene
    res_scene = await service.execute_action(marco, "set_scene", "movie night")
    assert "Activated movie night" in res_scene.text


@pytest.mark.asyncio
async def test_lock_and_alarm_policy_rules():
    rooms = MemoryRooms()
    home = HomeAssistant.make_fake(room_store=rooms)
    service = HomeService(home, rooms)
    arnav = User(uuid4(), "Arnav", "owner")

    # Unlock is FORBIDDEN
    with pytest.raises(Refused) as exc:
        await home.call("HassTurnOff", {"name": "front door"}, user=arnav)
    assert str(exc.value) == policy.NEVER

    # Disarm is FORBIDDEN
    with pytest.raises(Refused) as exc:
        await home.call("HassAlarmDisarm", {"name": "house alarm"}, user=arnav)
    assert str(exc.value) == policy.NEVER

    # Lock is SENSITIVE -> NeedsApproval
    with pytest.raises(NeedsApproval):
        await home.call("HassTurnOn", {"name": "front door"}, user=arnav)

    # Arm is SENSITIVE -> NeedsApproval
    with pytest.raises(NeedsApproval):
        await home.call("HassAlarmArm", {"name": "house alarm"}, user=arnav)

    # Once approved, lock runs
    res = await home.call("HassTurnOn", {"name": "front door"}, user=arnav, approved=True)
    assert "Turned on front door" in res.text


def test_home_api_routes(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        # 1. GET /v1/home/rooms as owner
        r = client.get("/v1/home/rooms", headers=ARNAV)
        assert r.status_code == 200
        rooms = r.json()
        room_map = {room["ha_area_id"]: room for room in rooms}
        assert "living_room" in room_map
        assert "arnav_bedroom" in room_map

        # 2. PATCH /v1/home/rooms/{room_id} as owner to set privacy
        bedroom_id = room_map["arnav_bedroom"]["id"]
        arnav_user = client.get("/v1/me", headers=ARNAV).json()
        patch_res = client.patch(
            f"/v1/home/rooms/{bedroom_id}",
            json={"private_to": arnav_user["id"]},
            headers=ARNAV,
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["private_to"] == arnav_user["id"]

        # 3. Non-owner cannot PATCH room privacy
        forbidden_patch = client.patch(
            f"/v1/home/rooms/{bedroom_id}",
            json={"private_to": None},
            headers=MARCO,
        )
        assert forbidden_patch.status_code == 403

        # 4. Marco (flatmate) GET /v1/home/rooms no longer sees private bedroom
        marco_rooms = client.get("/v1/home/rooms", headers=MARCO).json()
        marco_area_ids = {rm["ha_area_id"] for rm in marco_rooms}
        assert "arnav_bedroom" not in marco_area_ids
        assert "living_room" in marco_area_ids

        # 5. POST /v1/home/actions
        act_res = client.post(
            "/v1/home/actions",
            json={"action": "turn_on", "name": "kitchen lights"},
            headers=MARCO,
        )
        assert act_res.status_code == 200
        assert "Turned on kitchen lights" in act_res.json()["text"]

        # 6. POST /v1/home/actions on private room is refused (400)
        act_private = client.post(
            "/v1/home/actions",
            json={"action": "turn_on", "name": "bedroom lamp"},
            headers=MARCO,
        )
        assert act_private.status_code == 400
        assert policy.NOT_ALLOWED in act_private.json()["detail"]


def test_chat_with_private_room(make_settings, monkeypatch):
    tool_stream = calls_tool(
        "home_assistant",
        {"tool": "HassTurnOn", "arguments": {"name": "bedroom lamp"}},
        "Turned on",
    )
    chat = MemoryChat()
    client, users, access = boot(make_settings, monkeypatch, chat=chat, models=Models(tool_stream))
    with client:
        # Sync rooms and set arnav_bedroom private to owner
        rooms_res = client.get("/v1/home/rooms", headers=ARNAV).json()
        bedroom = next(r for r in rooms_res if r["ha_area_id"] == "arnav_bedroom")
        arnav = client.get("/v1/me", headers=ARNAV).json()
        client.patch(
            f"/v1/home/rooms/{bedroom['id']}",
            json={"private_to": arnav["id"]},
            headers=ARNAV,
        )

        # Marco asks to turn on bedroom lamp -> refused
        evs = ask(client, MARCO, "turn on bedroom lamp")
        assert evs[-1][0] == "done"
        assert any(call["result"] == "denied" for call in access.calls)
