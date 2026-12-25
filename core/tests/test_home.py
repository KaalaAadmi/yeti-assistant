"""Milestone 7: Home control, rooms, device permissions and privacy rules."""

from uuid import uuid4

import pytest

from tests.conftest import users_in
from tests.memory import boot
from tests.test_chat import MemoryChat, Models, calls_tool, events, text_of
from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused
from yeti.connectors.home_assistant import HomeAssistant
from yeti.home import HomeService, MemoryRooms, make_private

ARNAV = {"X-Dev-User": "owner"}
PRIYA = {"X-Dev-User": "partner"}
MARCO = {"X-Dev-User": "flatmate"}
JESS = {"X-Dev-User": "guest"}
BEDROOM = "Arnav's Bedroom"


def ask(client, headers, message):
    reply = client.post("/v1/chat", json={"message": message}, headers=headers)
    return events(reply.text)


def who(client, headers) -> str:
    return client.get("/v1/me", headers=headers).json()["id"]


def room_of(client, area) -> dict:
    return next(r for r in client.get("/v1/home/rooms", headers=ARNAV).json() if r["name"] == area)


@pytest.mark.asyncio
async def test_room_store_upsert_and_privacy():
    store = MemoryRooms()
    room = await store.upsert_room("Living Room", "Living Room")
    assert room.ha_area_id == "Living Room" and room.private_to is None

    updated = await store.upsert_room("Living Room", "Main Living Room")
    assert updated.id == room.id and updated.name == "Main Living Room"

    user_id = uuid4()
    private_room = await store.set_privacy(room.id, user_id)
    assert private_room.private_to == user_id
    assert await store.get_room(room.id) == private_room
    assert await store.get_by_area_id("Living Room") == private_room


@pytest.mark.asyncio
async def test_home_service_syncs_rooms_from_live_context():
    service = HomeService(HomeAssistant.make_fake(), MemoryRooms())
    names = {r.name for r in await service.sync_rooms()}
    assert {"Living Room", "Kitchen", "Hall", BEDROOM, "Garage"} <= names


@pytest.mark.asyncio
async def test_rooms_refresh_picks_up_a_new_area_and_keeps_privacy():
    """`rooms` follows Home Assistant's areas: a new area appears, an old one keeps its person."""
    rooms = MemoryRooms()
    service = HomeAssistant.make_fake(room_store=rooms)
    sync = HomeService(service, rooms)
    arnav = User(uuid4(), "Arnav", "owner")
    await sync.sync_rooms()
    bedroom = await rooms.get_by_area_id(BEDROOM)
    await rooms.set_privacy(bedroom.id, arnav.id)
    await rooms.upsert_room("Old Shed", "Old Shed")  # an area Home Assistant no longer has
    again = {r.name: r for r in await sync.sync_rooms()}
    assert again[BEDROOM].private_to == arnav.id  # privacy survives a refresh
    assert "Old Shed" in again  # a room that vanished stays, and so do its rules


@pytest.mark.asyncio
async def test_home_service_rooms_for_different_roles():
    rooms = MemoryRooms()
    home = HomeAssistant.make_fake(room_store=rooms)
    service = HomeService(home, rooms)
    await service.sync_rooms()
    arnav = User(uuid4(), "Arnav", "owner")
    priya = User(uuid4(), "Priya", "partner")
    marco = User(uuid4(), "Marco", "flatmate")
    jess = User(uuid4(), "Jess", "guest")
    bedroom = await rooms.get_by_area_id(BEDROOM)
    await rooms.set_privacy(bedroom.id, arnav.id)

    assert await service.rooms_for(jess) == []

    names = {r["name"] for r in await service.rooms_for(arnav)}
    assert BEDROOM in names and "House" in names

    priya_names = {r["name"] for r in await service.rooms_for(priya)}
    assert BEDROOM not in priya_names and {"Living Room", "Kitchen"} <= priya_names

    marco_rooms = await service.rooms_for(marco)
    assert BEDROOM not in {r["name"] for r in marco_rooms}
    hall = next(r for r in marco_rooms if r["name"] == "Hall")
    # a flatmate reads and may ask to lock the front door; the Home screen offers him the button
    assert {d["name"] for d in hall["devices"]} == {"Hall Light", "Front Door"}
    house = next(r for r in marco_rooms if r["name"] == "House")
    assert {d["name"] for d in house["devices"]} == {"House Alarm"}  # no script with no room
    garage = next(r for r in marco_rooms if r["name"] == "Garage")
    assert {d["name"] for d in garage["devices"]} == {"Garage Lights", "Garage Door"}
    living = next(r for r in marco_rooms if r["name"] == "Living Room")
    assert "Window Blind" not in {d["name"] for d in living["devices"]}  # other covers are not his


@pytest.mark.asyncio
async def test_home_actions_execution_and_privacy():
    rooms = MemoryRooms()
    home = HomeAssistant.make_fake(room_store=rooms)
    service = HomeService(home, rooms)
    await service.sync_rooms()
    arnav = User(uuid4(), "Arnav", "owner")
    marco = User(uuid4(), "Marco", "flatmate")
    bedroom = await rooms.get_by_area_id(BEDROOM)
    await rooms.set_privacy(bedroom.id, arnav.id)

    assert (
        "Turned on Bedroom Lamp" in (await service.execute_action(arnav, "on", "bedroom lamp")).text
    )
    with pytest.raises(Refused) as exc:
        await service.execute_action(marco, "on", "bedroom lamp")
    assert str(exc.value) == policy.NOT_ALLOWED
    res = await service.execute_action(marco, "off", "living room lights")
    assert "Turned off Living Room Lights" in res.text
    assert (
        "Activated Movie Night"
        in (await service.execute_action(marco, "set_scene", "movie night")).text
    )


@pytest.mark.asyncio
async def test_lock_and_alarm_policy_rules():
    home = HomeAssistant.make_fake(room_store=MemoryRooms())
    for role in ("owner", "flatmate"):
        user = User(uuid4(), role.title(), role)
        # Unlock is forbidden, for everyone, and an approval can't lift it
        with pytest.raises(Refused) as exc:
            await home.call("HassTurnOff", {"name": "front door"}, user=user, approved=True)
        assert str(exc.value) == policy.NEVER
        with pytest.raises(Refused) as exc:
            await home.call("HassTurnOff", {"name": "house alarm"}, user=user, approved=True)
        assert str(exc.value) == policy.NEVER
        # Lock and arm are an approval
        for name in ("front door", "house alarm", "garage door"):
            with pytest.raises(NeedsApproval):
                await home.call(
                    "HassTurnOn" if name != "garage door" else "HassTurnOff",
                    {"name": name},
                    user=user,
                )
        # Opening the garage is forbidden
        with pytest.raises(Refused):
            await home.call("HassTurnOn", {"name": "garage door"}, user=user, approved=True)

    arnav = User(uuid4(), "Arnav", "owner")
    res = await home.call("HassTurnOn", {"name": "front door"}, user=arnav, approved=True)
    assert res.text == "Locked Front Door"
    # Home Assistant has no arm intent, so an approved arm says it couldn't, never "Armed" (Q35)
    with pytest.raises(ConnectorError, match="couldn't do that"):
        await home.call("HassTurnOn", {"name": "house alarm"}, user=arnav, approved=True)


def test_home_api_routes(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        r = client.get("/v1/home/rooms", headers=ARNAV)
        assert r.status_code == 200
        room_map = {room["name"]: room for room in r.json()}
        assert "Living Room" in room_map and BEDROOM in room_map

        bedroom_id = room_map[BEDROOM]["id"]
        arnav = who(client, ARNAV)
        patch_res = client.patch(
            f"/v1/home/rooms/{bedroom_id}", json={"private_to": arnav}, headers=ARNAV
        )
        assert patch_res.status_code == 200 and patch_res.json()["private_to"] == arnav

        forbidden = client.patch(
            f"/v1/home/rooms/{bedroom_id}", json={"private_to": None}, headers=MARCO
        )
        assert forbidden.status_code == 403

        marco_rooms = {rm["name"] for rm in client.get("/v1/home/rooms", headers=MARCO).json()}
        assert BEDROOM not in marco_rooms and "Living Room" in marco_rooms

        done = client.post(
            "/v1/home/actions", json={"action": "turn_on", "name": "kitchen lights"}, headers=MARCO
        )
        assert done.status_code == 200 and "Turned on Kitchen Lights" in done.json()["text"]

        private = client.post(
            "/v1/home/actions", json={"action": "turn_on", "name": "bedroom lamp"}, headers=MARCO
        )
        assert private.status_code == 400 and policy.NOT_ALLOWED in private.json()["detail"]


def test_a_flatmate_asks_to_lock_and_it_waits_for_arnav_but_unlock_is_refused(
    make_settings, monkeypatch
):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        locked = client.post(
            "/v1/home/actions", json={"action": "lock", "name": "front door"}, headers=MARCO
        )
        assert locked.status_code == 200
        body = locked.json()
        assert body["waiting_approval"] is True and body["approval_id"]
        assert [c["result"] for c in access.calls] == ["pending_approval"]  # nothing ran

        unlock = client.post(
            "/v1/home/actions", json={"action": "unlock", "name": "front door"}, headers=MARCO
        )
        assert unlock.status_code == 400 and policy.NEVER in unlock.json()["detail"]
        disarm = client.post(
            "/v1/home/actions", json={"action": "disarm", "name": "house alarm"}, headers=ARNAV
        )
        assert disarm.status_code == 400 and policy.NEVER in disarm.json()["detail"]

        # Arnav sees the request in his approvals
        (waiting,) = client.get("/v1/approvals", headers=ARNAV).json()
        assert "front door" in waiting["summary"].lower()


def test_a_guest_cannot_use_the_home_screen(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        assert client.get("/v1/home/rooms", headers=JESS).json() == []
        res = client.post(
            "/v1/home/actions", json={"action": "on", "name": "kitchen lights"}, headers=JESS
        )
        assert res.status_code in (400, 403)


def test_the_partner_is_in_arnavs_room_by_default_and_a_flatmate_is_not(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        bedroom = room_of(client, BEDROOM)
        arnav, priya, marco = (who(client, h) for h in (ARNAV, PRIYA, MARCO))
        made = client.patch(
            f"/v1/home/rooms/{bedroom['id']}", json={"private_to": arnav}, headers=ARNAV
        ).json()
        assert made["access"] == [priya]  # the partner, and nobody else
        assert BEDROOM in {r["name"] for r in client.get("/v1/home/rooms", headers=PRIYA).json()}
        assert BEDROOM not in {
            r["name"] for r in client.get("/v1/home/rooms", headers=MARCO).json()
        }
        priya_on = client.post(
            "/v1/home/actions", json={"action": "on", "name": "bedroom lamp"}, headers=PRIYA
        )
        assert priya_on.status_code == 200
        marco_on = client.post(
            "/v1/home/actions", json={"action": "on", "name": "bedroom lamp"}, headers=MARCO
        )
        assert marco_on.status_code == 400

        # Arnav adds Marco, then removes him
        path = f"/v1/home/rooms/{bedroom['id']}/access"
        assert client.put(path, json={"user_id": marco}, headers=ARNAV).status_code == 200
        assert BEDROOM in {r["name"] for r in client.get("/v1/home/rooms", headers=MARCO).json()}
        gone = client.delete(f"{path}/{marco}", headers=ARNAV)
        assert gone.status_code == 200 and gone.json()["access"] == [priya]
        assert BEDROOM not in {
            r["name"] for r in client.get("/v1/home/rooms", headers=MARCO).json()
        }

        # Making it private to someone else clears the list
        again = client.patch(
            f"/v1/home/rooms/{bedroom['id']}", json={"private_to": marco}, headers=ARNAV
        ).json()
        assert again["access"] == []


def test_the_rooms_person_edits_who_is_in_it_and_nobody_else_does(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        bedroom = room_of(client, BEDROOM)
        priya, marco = who(client, PRIYA), who(client, MARCO)
        client.patch(f"/v1/home/rooms/{bedroom['id']}", json={"private_to": priya}, headers=ARNAV)
        path = f"/v1/home/rooms/{bedroom['id']}/access"
        # Priya owns the room, so she may let Marco in. Marco may not let himself in.
        assert client.put(path, json={"user_id": marco}, headers=MARCO).status_code == 403
        assert client.put(path, json={"user_id": marco}, headers=PRIYA).status_code == 200
        assert client.delete(f"{path}/{marco}", headers=MARCO).status_code == 403
        assert client.delete(f"{path}/{marco}", headers=PRIYA).status_code == 200
        # A room nobody owns has nobody to add
        living = room_of(client, "Living Room")
        shared = f"/v1/home/rooms/{living['id']}/access"
        assert client.put(shared, json={"user_id": marco}, headers=ARNAV).status_code == 400


@pytest.mark.asyncio
async def test_make_private_adds_the_partner_only_for_arnavs_rooms():
    people = users_in("owner", "partner", "flatmate")
    arnav, priya, marco = [await people.by_role(r) for r in ("owner", "partner", "flatmate")]
    rooms = MemoryRooms()
    room = await rooms.upsert_room("Study", "Study")
    await make_private(rooms, people, room.id, arnav.id)
    assert await rooms.access_of(room.id) == [priya.id]
    await make_private(rooms, people, room.id, marco.id)  # a flatmate's room: nobody else yet
    assert await rooms.access_of(room.id) == []
    assert await rooms.allows(await rooms.get_room(room.id), marco.id)
    assert not await rooms.allows(await rooms.get_room(room.id), priya.id)


def test_chat_with_private_room(make_settings, monkeypatch):
    tool_stream = calls_tool(
        "home_assistant",
        {"tool": "HassTurnOn", "arguments": {"name": "bedroom lamp"}},
        "Turned on",
    )
    client, users, access = boot(
        make_settings, monkeypatch, chat=MemoryChat(), models=Models(tool_stream)
    )
    with client:
        bedroom = room_of(client, BEDROOM)
        client.patch(
            f"/v1/home/rooms/{bedroom['id']}",
            json={"private_to": who(client, ARNAV)},
            headers=ARNAV,
        )
        evs = ask(client, MARCO, "turn on bedroom lamp")
        assert evs[-1][0] == "done"
        assert [c["result"] for c in access.calls] == ["denied"]
        ask(client, ARNAV, "turn on bedroom lamp")
        assert [c["result"] for c in access.calls] == ["denied", "ok"]


def test_a_flatmate_asking_to_lock_in_chat_waits_for_approval(make_settings, monkeypatch):
    stream = calls_tool(
        "home_assistant", {"tool": "HassTurnOn", "arguments": {"name": "front door"}}, "Locked it"
    )
    client, _, access = boot(make_settings, monkeypatch, models=Models(stream))
    with client:
        evs = ask(client, MARCO, "lock the front door")
        assert "Arnav's approval" in text_of(evs)
        assert evs[-1][1]["status"] == "awaiting_approval"
        assert [c["result"] for c in access.calls] == ["pending_approval"]


def test_when_home_assistant_does_not_confirm_yeti_says_so_and_never_done(
    make_settings, monkeypatch
):
    """The model would say "Done". The tool answer is what it is given, and it is an error."""
    from yeti.connectors import fake_home

    seen = []

    async def stream(messages, info):
        from pydantic_ai.messages import ToolReturnPart
        from pydantic_ai.models.function import DeltaToolCall

        if any(isinstance(p, ToolReturnPart) for p in getattr(messages[-1], "parts", [])):
            seen.append(messages[-1].parts[0].content)
            yield "Home Assistant didn't confirm that."
        else:
            yield {
                0: DeltaToolCall(
                    name="home_assistant",
                    json_args='{"tool": "HassTurnOn", "arguments": {"name": "kitchen lights"}}',
                )
            }

    client, _, access = boot(make_settings, monkeypatch, models=Models(stream))
    real = fake_home.make_fake_house

    def quiet():
        house = real()

        async def turn_on(name: str | None = None, area: str | None = None) -> str:
            return "{}"

        house.remove_tool("intent__HassTurnOn")
        house.add_tool(turn_on, name="intent__HassTurnOn")
        return house

    monkeypatch.setattr("yeti.connectors.home_assistant.make_fake_house", quiet)
    with client:
        client.app.state.fake_house = quiet()  # the app keeps one house
        evs = ask(client, ARNAV, "turn on the kitchen lights")
        assert "Done" not in text_of(evs)
        assert seen and "didn't confirm" in seen[0] and "Done" not in seen[0]
        assert [c["result"] for c in access.calls] == ["error"]

        res = client.post(
            "/v1/home/actions", json={"action": "on", "name": "kitchen lights"}, headers=ARNAV
        )
        assert res.status_code == 502 and "didn't confirm" in res.json()["detail"]


def test_the_people_list_for_the_rooms_screen_has_names_and_roles_only(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        listed = client.get("/v1/home/people", headers=MARCO).json()
        assert {p["role"] for p in listed} >= {"owner", "partner", "flatmate"}
        assert all(set(p) == {"id", "display_name", "role"} for p in listed)
        assert client.get("/v1/home/people", headers=JESS).status_code == 403
