"""Routines: saved only with the right person's device, run once, never past their rights."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest

from tests.memory import boot
from tests.test_chat import Models, calls_tool
from tests.test_home import ARNAV, BEDROOM, JESS, MARCO, PRIYA, room_of, who
from tests.test_permissions import decide, pending, register
from yeti.clock import FixedClock
from yeti.home_routines import sun_time

START = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)  # Dublin is on UTC in December
AT = datetime(2026, 12, 22, 22, 30, tzinfo=UTC)


def wind_down(**over):
    return {
        "name": "Wind down",
        "trigger": {"type": "time", "at": "22:30"},
        "days": "every",
        "steps": [
            {"device": "Bedroom Lamp", "action": "set", "brightness": 30, "color": "darkorange"},
            {"device": "Bedroom Lamp", "action": "off", "at": "00:00"},
        ],
        "only_if_home": False,
        **over,
    }


KITCHEN = [{"device": "Kitchen Lights", "action": "on"}]


@pytest.fixture
def house(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch)
    with client:
        st = client.app.state
        st.clock = FixedClock(START)
        client.get("/v1/home/rooms", headers=ARNAV)
        bedroom = room_of(client, BEDROOM)
        mine = {"private_to": who(client, ARNAV)}
        client.patch(f"/v1/home/rooms/{bedroom['id']}", json=mine, headers=ARNAV)
        yield client, st, users, access, bedroom["id"]


def propose(client, headers, definition, routine=None):
    body = {"definition": definition, "routine_id": routine}
    return client.post("/v1/home/routines", json=body, headers=headers)


def save(client, headers, definition, approver=None, routine=None):
    """Propose, then sign it with the approver's own passkey."""
    asked = propose(client, headers, definition, routine)
    assert asked.status_code == 201, asked.text
    signer = approver or headers
    done = decide(client, signer, asked.json()["approval_id"], register(client, signer))
    assert done.status_code == 200 and done.json()["ran"], done.text
    assert done.json()["approval"]["outcome"] == "ran", done.json()
    return listing(client, headers)["routines"][-1]["id"]


def listing(client, headers):
    return client.get("/v1/home/routines", headers=headers).json()


def tick(st, now):
    st.clock.now = now
    asyncio.run(st.home_routines.tick(now))


def lamp(client, name="Bedroom Lamp"):
    rooms = client.get("/v1/home/rooms", headers=ARNAV).json()
    d = next(d for r in rooms for d in r["devices"] if d["name"] == name)
    return d["state"], d["brightness"]


def test_your_own_room_is_saved_by_your_own_device_and_nothing_before(house):
    client, st, users, access, _ = house
    asked = propose(client, ARNAV, wind_down()).json()
    assert asked["own"] is True
    assert listing(client, ARNAV)["routines"] == []  # a request saves nothing
    (card,) = pending(client, ARNAV)
    assert card["category"] == "own"
    for words in ("every day at 22:30", "Bedroom Lamp", "30%", "darkorange", "00:00"):
        assert words in card["summary"]
    tick(st, AT)
    assert lamp(client)[0] == "off"
    for headers in (MARCO, PRIYA):  # nobody else may sign it
        assert (
            client.get(
                f"/v1/approvals/{card['id']}/challenge",
                params={"decision": "approve"},
                headers=headers,
            ).status_code
            == 403
        )
    decide(client, ARNAV, card["id"], register(client, ARNAV))
    (saved,) = listing(client, ARNAV)["routines"]
    assert (saved["scope"], saved["enabled"]) == ("own", True)


def test_a_shared_room_waits_for_arnav_or_a_house_routines_grantee(house):
    client, st, users, access, _ = house
    asked = propose(client, MARCO, wind_down(steps=KITCHEN)).json()
    assert asked["own"] is False
    (card,) = pending(client, ARNAV)
    assert (card["category"], card["area"]) == ("shared_house", "house_routines")
    assert pending(client, MARCO) == []  # Marco can't approve his own
    assert listing(client, MARCO)["waiting"][0]["summary"] == card["summary"]
    done = decide(client, ARNAV, card["id"], register(client, ARNAV))
    assert done.json()["approval"]["outcome"] == "ran"
    assert listing(client, MARCO)["routines"][0]["scope"] == "house"


def test_a_private_room_is_approved_by_its_own_person_and_never_reached_by_others(house):
    client, st, users, access, _ = house
    refused = propose(client, MARCO, wind_down())
    assert refused.status_code == 400 and listing(client, ARNAV)["waiting"] == []
    asked = propose(client, PRIYA, wind_down())  # Priya may enter; it is still Arnav's room
    assert asked.status_code == 201 and asked.json()["own"] is False
    (card,) = pending(client, ARNAV)
    assert card["category"] == "arnav"
    mixed = wind_down(steps=[*wind_down()["steps"], *KITCHEN])
    assert propose(client, PRIYA, mixed).status_code == 400


@pytest.mark.parametrize(
    "step",
    [
        {"device": "Front Door", "action": "off"},
        {"device": "Front Door", "action": "on"},
        {"device": "Garage Door", "action": "on"},
        {"device": "House Alarm", "action": "off"},
        {"device": "Window Blind", "action": "on"},
        {"device": "Morning Announcement", "action": "on"},
        {"device": "Hall", "action": "off"},  # an area is not a device
        {"device": "Kitchen Lights", "action": "unlock"},
        {"device": "Coffee Machine Plug", "action": "set", "brightness": 5},
        {"device": "Movie Night", "action": "off"},
        {"device": "Kitchen Lights", "action": "set", "brightness": 101},
        {"device": "Kitchen Lights", "action": "set", "transition": 60},
        {"device": "Kitchen Lights", "action": "on", "server": "email"},
    ],
)
def test_no_routine_can_hold_a_lock_a_garage_an_alarm_or_anything_else(house, step):
    client, *_ = house
    assert propose(client, ARNAV, wind_down(steps=[step])).status_code in (400, 422)
    assert pending(client, ARNAV) == []


def test_chat_and_discord_cannot_approve_and_a_guest_has_no_routines(house):
    client, st, *_ = house
    assert propose(client, JESS, wind_down(steps=KITCHEN)).status_code == 403
    card = propose(client, ARNAV, wind_down()).json()["approval_id"]
    for proof in ({}, {"kind": "chat"}, {"kind": "discord"}):
        body = {"decision": "approve", "proof": proof}
        sent = client.post(f"/v1/approvals/{card}/decision", json=body, headers=ARNAV)
        assert sent.status_code in (400, 403)
    assert listing(client, ARNAV)["routines"] == []


def test_approval_activates_exactly_what_was_shown(house):
    client, st, *_ = house
    rid = save(client, ARNAV, wind_down())
    quiet = wind_down(steps=[{"device": "Bedroom Lamp", "action": "set", "brightness": 10}])
    loud = wind_down(steps=[{"device": "Bedroom Lamp", "action": "set", "brightness": 90}])
    first = propose(client, ARNAV, quiet, rid).json()["approval_id"]
    propose(client, ARNAV, loud, rid)  # asked after, not approved
    decide(client, ARNAV, first, register(client, ARNAV))
    (saved,) = listing(client, ARNAV)["routines"]
    assert saved["definition"]["steps"][0]["brightness"] == 10
    assert propose(client, PRIYA, wind_down(), rid).status_code == 404  # not hers to edit


def test_one_occurrence_runs_once(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down())
    access.calls.clear()
    tick(st, AT - timedelta(minutes=1))
    assert lamp(client)[0] == "off" and access.calls == []
    for _ in range(3):
        tick(st, AT)
    tick(st, AT + timedelta(minutes=1))
    assert lamp(client) == ("on", 30)
    assert [c["result"] for c in access.calls] == ["ok"]


def test_a_later_step_survives_a_restart_and_belongs_to_the_start_day(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down(days=[1]))  # Tuesday only; 22 Dec 2026 is one
    tick(st, AT)
    st.home_routines = type(st.home_routines)(st, st.home_routines.store)  # a new process
    tick(st, datetime(2026, 12, 23, 0, 1, tzinfo=UTC))  # Wednesday
    assert lamp(client)[0] == "off"


def test_a_time_missed_while_down_is_skipped_and_logged(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down())
    tick(st, AT + timedelta(hours=1))
    assert lamp(client)[0] == "off"
    (turn,) = [t for t in access.turns.values() if t["channel"] == "routine"]
    assert "YETI wasn't running at 22:30" in turn["reply_text"]
    assert turn["data_class"] == "personal"


def test_a_room_that_changes_while_the_approval_waits_saves_nothing(house):
    client, st, users, access, room = house
    card = propose(client, ARNAV, wind_down()).json()["approval_id"]
    client.patch(f"/v1/home/rooms/{room}", json={"private_to": None}, headers=ARNAV)
    done = decide(client, ARNAV, card, register(client, ARNAV))
    assert done.json()["approval"]["outcome"] == "failed"
    assert listing(client, ARNAV)["routines"] == []


def test_saving_after_the_time_records_no_skip(house):
    client, st, users, access, _ = house
    st.clock.now = AT + timedelta(minutes=30)
    save(client, ARNAV, wind_down())
    tick(st, AT + timedelta(minutes=31))
    assert [t for t in access.turns.values() if t["channel"] == "routine"] == []


def test_a_run_rechecks_the_room(house):
    client, st, users, access, room = house
    save(client, ARNAV, wind_down())
    client.patch(f"/v1/home/rooms/{room}", json={"private_to": None}, headers=ARNAV)
    access.calls.clear()
    tick(st, AT)  # approved as his own room, now a shared one
    assert lamp(client)[0] == "off"
    assert [c["result"] for c in access.calls] == ["denied"]


def test_a_demoted_persons_routine_stops(house):
    client, st, users, access, _ = house
    marco = who(client, MARCO)
    save(client, MARCO, wind_down(steps=KITCHEN), approver=ARNAV)
    client.patch(f"/v1/people/{marco}", json={"role": "guest"}, headers=ARNAV)
    access.calls.clear()
    tick(st, AT)
    assert lamp(client, "Kitchen Lights")[0] == "off" and access.calls == []
    tick(st, AT + timedelta(days=1, hours=1))  # nor is it listed as missed
    assert [t for t in access.turns.values() if t["channel"] == "routine"] == []


def test_off_pauses_and_drops_the_later_step_and_only_if_home_is_judged_at_the_start(house):
    client, st, users, access, _ = house
    rid = save(client, ARNAV, wind_down())
    tick(st, AT)
    off = client.patch(f"/v1/home/routines/{rid}", json={"enabled": False}, headers=ARNAV)
    assert off.status_code == 200
    tick(st, datetime(2026, 12, 23, 0, 0, tzinfo=UTC))
    assert lamp(client)[0] == "on"
    client.patch(f"/v1/home/routines/{rid}", json={"enabled": True}, headers=ARNAV)
    assert (
        client.patch(f"/v1/home/routines/{rid}", json={"enabled": False}, headers=MARCO).status_code
        == 404
    )
    assert client.delete(f"/v1/home/routines/{rid}", headers=MARCO).status_code == 404
    assert client.delete(f"/v1/home/routines/{rid}", headers=ARNAV).status_code == 204


def test_only_if_home_skips_when_away(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down(only_if_home=True))
    arnav = next(u for u in users.users.values() if u.role == "owner")
    asyncio.run(st.location.store.record(arnav.id, "Home", "leave", START, "test"))
    tick(st, AT)
    assert lamp(client)[0] == "off"


def test_run_now_is_the_owners_alone(house):
    client, st, *_ = house
    rid = save(client, ARNAV, wind_down())
    assert client.post(f"/v1/home/routines/{rid}/run", headers=PRIYA).status_code == 404
    assert client.post(f"/v1/home/routines/{rid}/run", headers=ARNAV).status_code == 200
    assert lamp(client) == ("on", 30)


def fade(**over):
    step = {"device": "Bedroom Lamp", "action": "set", "brightness": 80, "over_minutes": 10, **over}
    return wind_down(steps=[step])


def test_a_fade_steps_by_the_clock_and_catches_up_after_a_gap(house):
    client, st, *_ = house
    save(client, ARNAV, fade(temperature=5000))
    tick(st, AT)
    assert lamp(client) == ("on", 1)
    tick(st, AT + timedelta(minutes=1))
    assert lamp(client)[1] == 9
    tick(st, AT + timedelta(minutes=5))  # four ticks missed
    assert lamp(client)[1] == 40
    tick(st, AT + timedelta(minutes=12))
    assert lamp(client)[1] == 80
    tick(st, AT + timedelta(minutes=13))
    assert lamp(client)[1] == 80


@pytest.mark.parametrize(
    "change", [{"action": "turn_off"}, {"action": "light_set", "brightness": 55}]
)
def test_a_persons_change_ends_the_fade(house, change):
    client, st, *_ = house
    save(client, ARNAV, fade())
    tick(st, AT)
    tick(st, AT + timedelta(minutes=2))
    client.post("/v1/home/actions", json={"name": "Bedroom Lamp", **change}, headers=ARNAV)
    theirs = lamp(client)
    tick(st, AT + timedelta(minutes=3))
    tick(st, AT + timedelta(minutes=10))
    assert lamp(client) == theirs


@pytest.mark.parametrize(
    "day,event,expected",
    [
        (date(2026, 6, 21), "sunrise", "03:57"),
        (date(2026, 6, 21), "sunset", "20:57"),
        (date(2026, 12, 21), "sunrise", "08:38"),
        (date(2026, 12, 21), "sunset", "16:08"),
    ],
)
def test_the_sun_over_dublin(day, event, expected):
    got = sun_time(day, event, 53.3498, -6.2603)
    hour, minute = map(int, expected.split(":"))
    assert abs(got - datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)) < timedelta(
        minutes=4
    )


def test_a_change_saved_after_todays_run_adds_no_stray_step(house):
    client, st, users, access, _ = house
    one = wind_down(steps=[{"device": "Bedroom Lamp", "action": "set", "brightness": 30}])
    rid = save(client, ARNAV, one)
    tick(st, AT)
    client.post("/v1/home/actions", json={"name": "Bedroom Lamp", "action": "off"}, headers=ARNAV)
    st.clock.now = START
    two = wind_down(
        steps=[*one["steps"], {"device": "Bedroom Lamp", "action": "set", "brightness": 90}]
    )
    save(client, ARNAV, two, routine=rid)
    access.calls.clear()
    tick(st, AT)  # that occurrence has happened: none of the new steps, not just the second
    assert access.calls == []


def test_an_edit_that_moves_the_time_later_today_still_runs(house):
    client, st, users, access, _ = house
    rid = save(client, ARNAV, wind_down())
    tick(st, AT)
    client.post("/v1/home/actions", json={"name": "Bedroom Lamp", "action": "off"}, headers=ARNAV)
    st.clock.now = AT + timedelta(minutes=10)
    save(client, ARNAV, wind_down(trigger={"type": "time", "at": "23:00"}), routine=rid)
    tick(st, datetime(2026, 12, 22, 23, 0, tzinfo=UTC))
    assert lamp(client) == ("on", 30)


def test_run_now_says_when_it_could_not(house):
    client, st, users, access, room = house
    rid = save(client, ARNAV, wind_down())
    client.patch(f"/v1/home/rooms/{room}", json={"private_to": None}, headers=ARNAV)
    refused = client.post(f"/v1/home/routines/{rid}/run", headers=ARNAV)
    assert refused.status_code == 400 and "room has changed" in refused.json()["detail"]


def test_a_removed_persons_routines_are_deleted_with_their_things(house):
    client, st, users, access, _ = house
    marco = who(client, MARCO)
    save(client, MARCO, wind_down(steps=KITCHEN), approver=ARNAV)
    assert client.delete(f"/v1/people/{marco}", headers=ARNAV).status_code in (200, 204)
    st.removal.clock = lambda: datetime.now(UTC) + timedelta(days=8)
    assert asyncio.run(st.removal.purge_due()) == 1
    assert st.home_routines.store.routines == {}


def chat_uses(st, **args):
    st.chat.models = Models(calls_tool("routines", args, "Done."))


def say(client, headers, text="routines please"):
    return client.post("/v1/chat", json={"message": text}, headers=headers).text


def test_chat_can_only_ask_for_a_save_never_make_one(house):
    client, st, users, access, _ = house
    chat_uses(st, action="save", definition=wind_down())
    assert "Done." in say(client, ARNAV)
    assert listing(client, ARNAV)["routines"] == []
    (card,) = pending(client, ARNAV)
    assert "Bedroom Lamp" in card["summary"] and card["category"] == "own"


def test_chat_runs_pauses_and_deletes_the_askers_own_by_name(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down())
    chat_uses(st, action="run", name="wind down")
    say(client, ARNAV)
    assert lamp(client) == ("on", 30)
    chat_uses(st, action="pause", name="Wind down")
    say(client, PRIYA)  # not hers
    assert listing(client, ARNAV)["routines"][0]["enabled"] is True
    say(client, ARNAV)
    assert listing(client, ARNAV)["routines"][0]["enabled"] is False
    chat_uses(st, action="delete", name="Wind down")
    say(client, ARNAV)
    assert listing(client, ARNAV)["routines"] == []
