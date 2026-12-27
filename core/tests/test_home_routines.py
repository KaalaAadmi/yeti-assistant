"""Routines: saved only with the right person's device, run once, never past their rights."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import pytest

from tests.memory import boot, remove_person, set_person
from tests.test_chat import Models, calls_tool, events
from tests.test_home import ARNAV, BEDROOM, JESS, MARCO, PRIYA, room_of, who
from tests.test_permissions import decide, pending, register
from yeti.chat import Outcome
from yeti.clock import FixedClock
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError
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


def key_of(client, headers):
    """This person's passkey, registered once: with a real sign-in a second one waits for the
    first to approve it."""
    keys = client.__dict__.setdefault("passkeys_by_role", {})
    role = headers["X-Dev-User"]
    if role not in keys:
        keys[role] = register(client, headers)
    return keys[role]


def save(client, headers, definition, approver=None, routine=None):
    """Propose, then sign it with the approver's own passkey."""
    asked = propose(client, headers, definition, routine)
    assert asked.status_code == 201, asked.text
    signer = approver or headers
    done = decide(client, signer, asked.json()["approval_id"], key_of(client, signer))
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
    for words in ("every day at 22:30 Dublin", "Bedroom Lamp", "30%", "darkorange", "00:00 Dublin"):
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
    decide(client, ARNAV, card["id"], key_of(client, ARNAV))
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
    done = decide(client, ARNAV, card["id"], key_of(client, ARNAV))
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
    second = propose(client, ARNAV, loud, rid).json()["approval_id"]  # replaces the first
    key = key_of(client, ARNAV)
    stale = client.get(f"/v1/approvals/{first}/challenge?decision=approve", headers=ARNAV)
    assert stale.status_code != 200 or decide(client, ARNAV, first, key).json()["ran"] is False
    (saved,) = listing(client, ARNAV)["routines"]
    assert saved["definition"]["steps"][0]["brightness"] == 30  # nothing ran for the old one
    decide(client, ARNAV, second, key)
    (saved,) = listing(client, ARNAV)["routines"]
    assert saved["definition"]["steps"][0]["brightness"] == 90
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
    assert "YETI wasn't running at 22:30 Dublin" in turn["reply_text"]
    assert turn["data_class"] == "personal"


def test_a_room_that_changes_while_the_approval_waits_saves_nothing(house):
    client, st, users, access, room = house
    card = propose(client, ARNAV, wind_down()).json()["approval_id"]
    client.patch(f"/v1/home/rooms/{room}", json={"private_to": None}, headers=ARNAV)
    done = decide(client, ARNAV, card, key_of(client, ARNAV))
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
    set_person(client, marco, {"role": "guest"})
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
    remove_person(client, marco)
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


class Broken:
    """The house answers what is in it, but every action fails."""

    def __init__(self, real):
        self.real = real

    def __call__(self, *a, **kw):
        home = self.real(*a, **kw)

        async def fail(*a, **kw):
            raise ConnectorError("The bulb didn't answer.")

        home.call = fail
        return home


def runs_of(access):
    return [t for t in access.turns.values() if t["channel"] == "routine"]


def test_history_never_says_a_failed_run_ran(house, monkeypatch):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down())
    monkeypatch.setattr(factory, "home_assistant", Broken(factory.home_assistant))
    tick(st, AT)
    (turn,) = runs_of(access)
    assert turn["status"] == "error"
    assert turn["reply_text"].startswith("Didn't run: The bulb didn't answer.")


def test_a_run_on_the_fake_house_says_it_is_demo_data(house):
    client, st, users, access, _ = house
    rid = save(client, ARNAV, wind_down())
    ran = client.post(f"/v1/home/routines/{rid}/run", headers=ARNAV)
    assert ran.json()["demo"] is True
    (turn,) = runs_of(access)
    assert turn["used_fake_data"] is True and turn["reply_text"].endswith("(demo data)")


def test_approving_a_change_to_a_deleted_routine_does_not_bring_it_back(house):
    client, st, *_ = house
    rid = save(client, ARNAV, wind_down())
    card = propose(client, ARNAV, wind_down(name="Later"), rid).json()["approval_id"]
    client.delete(f"/v1/home/routines/{rid}", headers=ARNAV)
    done = decide(client, ARNAV, card, key_of(client, ARNAV))
    assert done.json()["approval"]["outcome"] == "failed"
    assert listing(client, ARNAV)["routines"] == []


def test_changing_a_paused_routine_leaves_it_paused(house):
    client, st, *_ = house
    rid = save(client, ARNAV, wind_down())
    client.patch(f"/v1/home/routines/{rid}", json={"enabled": False}, headers=ARNAV)
    save(client, ARNAV, wind_down(name="Later"), routine=rid)
    assert listing(client, ARNAV)["routines"][0]["enabled"] is False


def test_run_now_with_only_timed_steps_says_there_is_nothing_to_run(house):
    client, st, *_ = house
    rid = save(
        client, ARNAV, wind_down(steps=[{"device": "Bedroom Lamp", "action": "on", "at": "23:00"}])
    )
    assert client.post(f"/v1/home/routines/{rid}/run", headers=ARNAV).status_code == 400


def test_a_shared_room_turned_private_stops_a_routine_for_someone_on_its_list(house):
    client, st, users, access, _ = house
    hall = [{"device": "Hall Light", "action": "on"}]
    save(client, PRIYA, wind_down(steps=hall), approver=ARNAV)
    room = room_of(client, "Hall")
    client.patch(
        f"/v1/home/rooms/{room['id']}", json={"private_to": who(client, ARNAV)}, headers=ARNAV
    )
    tick(st, AT)  # same approver, but it was approved as a shared room
    assert lamp(client, "Hall Light")[0] == "off"


def test_a_house_routines_grantee_may_sign_someone_elses(house):
    client, st, *_ = house
    priya = who(client, PRIYA)
    set_person(client, priya, grants=["house_routines"])
    save(client, MARCO, wind_down(steps=KITCHEN), approver=PRIYA)


def test_a_private_room_of_someone_else_is_theirs_alone_to_approve(house):
    client, st, *_ = house
    room = room_of(client, "Hall")
    marco = who(client, MARCO)
    client.patch(f"/v1/home/rooms/{room['id']}", json={"private_to": marco}, headers=ARNAV)
    client.put(
        f"/v1/home/rooms/{room['id']}/access",
        json={"user_id": who(client, PRIYA)},
        headers=ARNAV,
    )
    hall = wind_down(steps=[{"device": "Hall Light", "action": "on"}])
    card = propose(client, PRIYA, hall).json()["approval_id"]
    ask = {"params": {"decision": "approve"}}
    url = f"/v1/approvals/{card}/challenge"
    assert client.get(url, headers=ARNAV, **ask).status_code == 403
    assert decide(client, MARCO, card, key_of(client, MARCO)).json()["ran"]
    assert listing(client, PRIYA)["routines"][0]["scope"] == "house"


def test_only_if_home_is_judged_once_at_the_start(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down(only_if_home=True))
    arnav = next(u for u in users.users.values() if u.role == "owner")
    tick(st, AT)
    asyncio.run(st.location.store.record(arnav.id, "Home", "leave", AT, "test"))
    tick(st, datetime(2026, 12, 23, 0, 0, tzinfo=UTC))
    assert lamp(client)[0] == "off"


def owner_of(users):
    return next(u for u in users.users.values() if u.role == "owner")


def went(st, users, when):
    asyncio.run(st.location.store.record(owner_of(users).id, "Gym", "arrive", when, "test"))


def woke(st, users, when):
    held = json.dumps({"state": "up", "since": when.isoformat(), "up_at": when.isoformat()})
    asyncio.run(st.wake.held.set(f"wake:{owner_of(users).id}", held, 3600))


def leave_by(st, users, when):
    key = f"leave_by:{owner_of(users).id}:{when.date()}"
    asyncio.run(st.wake.held.set(key, (when + timedelta(minutes=10)).isoformat(), 3600))


@pytest.mark.parametrize(
    "trigger,happen,at",
    [
        ({"type": "zone", "event": "arrive", "zone": "gym"}, went, AT),
        ({"type": "wake"}, woke, AT),
        ({"type": "leave_by", "minutes_before": 10}, leave_by, AT),
        ({"type": "sun", "event": "sunset"}, None, sun_time(AT.date(), "sunset", 53.3498, -6.2603)),
    ],
)
def test_each_kind_of_trigger_fires_once(house, trigger, happen, at):
    client, st, users, access, _ = house
    st.clock.now = at - timedelta(hours=1)
    save(
        client,
        ARNAV,
        wind_down(trigger=trigger, steps=[{"device": "Bedroom Lamp", "action": "on"}]),
    )
    access.calls.clear()
    if happen:
        happen(st, users, at)
    tick(st, at + timedelta(seconds=30))
    tick(st, at + timedelta(seconds=90))
    assert [c["result"] for c in access.calls] == ["ok"]


def test_a_late_trigger_that_is_not_a_clock_time_does_not_blame_downtime(house):
    client, st, users, access, _ = house
    save(client, ARNAV, wind_down(trigger={"type": "wake"}))
    woke(st, users, AT)
    tick(st, AT + timedelta(minutes=20))
    (turn,) = runs_of(access)
    assert turn["reply_text"] == "Skipped: its time (22:30 Dublin) had already passed."


# --- how long a routine waits, and what is never stored or shown (Q55, Q56) ---------------


def lasts(client, headers, approval):
    card = next(c for c in pending(client, headers) if c["id"] == approval)
    return datetime.fromisoformat(card["expires_at"]) - datetime.now(UTC)


def test_a_routine_waiting_on_someone_else_lasts_a_day(house):
    client, *_ = house
    asked = propose(client, MARCO, wind_down(steps=KITCHEN)).json()
    assert timedelta(hours=23, minutes=59) < lasts(client, ARNAV, asked["approval_id"])
    assert lasts(client, ARNAV, asked["approval_id"]) <= timedelta(hours=24)


def test_other_approvals_keep_ten_minutes(house):
    client, *_ = house
    asked = propose(client, ARNAV, wind_down()).json()  # his own: he signs it now
    assert lasts(client, ARNAV, asked["approval_id"]) <= timedelta(minutes=10)


def test_a_lapsed_routine_never_runs(house):
    client, st, *_ = house
    card = propose(client, MARCO, wind_down(steps=KITCHEN)).json()["approval_id"]
    passkey = key_of(client, ARNAV)
    url = f"/v1/approvals/{card}/challenge"
    challenge = client.get(url, params={"decision": "approve"}, headers=ARNAV).json()
    st.approvals.now = lambda: datetime.now(UTC) + timedelta(hours=24, seconds=1)
    proof = {"kind": "passkey", "credential": passkey.assert_(challenge)}
    body = {"decision": "approve", "proof": proof}
    done = client.post(f"/v1/approvals/{card}/decision", json=body, headers=ARNAV).json()
    assert done["ran"] is False and done["approval"]["status"] == "expired"
    tick(st, AT)
    assert listing(client, MARCO)["routines"] == [] and lamp(client, "Kitchen Lights")[0] == "off"


@pytest.mark.parametrize("gone", ["removed", "demoted"])
def test_a_person_gone_while_their_routine_waits_gets_nothing_saved(house, gone):
    client, st, *_ = house
    marco = who(client, MARCO)
    card = propose(client, MARCO, wind_down(steps=KITCHEN)).json()["approval_id"]
    if gone == "removed":
        remove_person(client, marco)
    else:
        set_person(client, marco, {"role": "guest"})
    done = decide(client, ARNAV, card, key_of(client, ARNAV))
    assert done.json()["approval"]["outcome"] == "failed"
    assert st.home_routines.store.routines == {}


def test_history_never_holds_another_persons_approval_summary(house):
    client, st, *_ = house
    propose(client, MARCO, wind_down(name="Marcos secret", steps=KITCHEN))
    st.approvals.now = lambda: datetime.now(UTC) + timedelta(hours=25)
    chat_uses(st, action="list")
    say(client, MARCO)
    seen = client.get("/v1/history", headers=ARNAV).text
    assert "Done." in seen  # Marco's turn is there; only the notice is not
    assert "Marcos secret" not in seen and "expired" not in seen


def test_the_asker_still_sees_the_notice(house):
    client, st, *_ = house
    propose(client, MARCO, wind_down(name="Marcos secret", steps=KITCHEN))
    st.approvals.now = lambda: datetime.now(UTC) + timedelta(hours=25)
    chat_uses(st, action="list")
    got = events(say(client, MARCO))
    (notice,) = [d["text"] for name, d in got if name == "notice"]
    assert "Marcos secret" in notice and "expired" in notice
    text = "".join(d["text"] for name, d in got if name == "text")
    assert "Marcos secret" not in text


# --- the card in Chat ---------------------------------------------------------------------


def cards(client, st, headers, definition):
    chat_uses(st, action="save", definition=definition)
    return [d for name, d in events(say(client, headers)) if name == "card"]


def test_the_card_is_what_the_approval_holds(house):
    client, st, *_ = house
    (card,) = cards(client, st, ARNAV, wind_down())
    (waiting,) = pending(client, ARNAV)
    assert card["kind"] == "routine" and card["mine"] is True
    assert card["approval_id"] == waiting["id"] and card["summary"] == waiting["summary"]
    held = waiting["action"]["input"]
    assert card["definition"] == held["definition"] and card["routine_id"] == held["routine_id"]
    done = decide(client, ARNAV, card["approval_id"], key_of(client, ARNAV))
    assert done.json()["approval"]["outcome"] == "ran"
    (saved,) = listing(client, ARNAV)["routines"]
    assert saved["definition"] == card["definition"] and saved["id"] == card["routine_id"]


def test_arnavs_shared_room_routine_is_his_to_sign_and_marcos_is_not(house):
    client, st, *_ = house
    (mine,) = cards(client, st, ARNAV, wind_down(steps=KITCHEN))
    assert mine["mine"] is True
    (theirs,) = cards(client, st, MARCO, wind_down(steps=KITCHEN))
    assert theirs["mine"] is False and theirs["approver"] != "Marco"


def test_an_edit_replaces_the_waiting_one_with_no_expired_notice(house):
    client, st, *_ = house
    (card,) = cards(client, st, ARNAV, wind_down())
    later = wind_down(name="Later")
    again = propose(client, ARNAV, later, card["routine_id"])  # Edit, before anything is saved
    assert again.status_code == 201, again.text
    assert [c["id"] for c in pending(client, ARNAV)] == [again.json()["approval_id"]]
    decide(client, ARNAV, again.json()["approval_id"], key_of(client, ARNAV))
    (saved,) = listing(client, ARNAV)["routines"]
    assert (saved["id"], saved["definition"]["name"]) == (card["routine_id"], "Later")
    st.approvals.now = lambda: datetime.now(UTC) + timedelta(hours=25)
    chat_uses(st, action="list")
    assert [n for n, _ in events(say(client, ARNAV)) if n == "notice"] == []


def test_only_the_newest_of_two_changes_can_be_saved(house):
    client, st, *_ = house
    rid = save(client, ARNAV, wind_down())
    first = propose(client, ARNAV, wind_down(name="A"), rid).json()["approval_id"]
    second = propose(client, ARNAV, wind_down(name="B"), rid).json()["approval_id"]
    assert [c["id"] for c in pending(client, ARNAV)] == [second]
    key = key_of(client, ARNAV)
    decide(client, ARNAV, second, key)
    old = client.get(f"/v1/approvals/{first}/challenge?decision=approve", headers=ARNAV)
    assert old.status_code != 200 or decide(client, ARNAV, first, key).json()["ran"] is False
    assert listing(client, ARNAV)["routines"][0]["definition"]["name"] == "B"


def test_another_persons_waiting_routine_cannot_be_replaced(house):
    client, st, *_ = house
    card = propose(client, MARCO, wind_down(steps=KITCHEN)).json()
    rid = listing(client, MARCO)["waiting"][0]["routine_id"]
    assert propose(client, PRIYA, wind_down(steps=KITCHEN), rid).status_code == 404
    assert [c["id"] for c in pending(client, ARNAV)] == [card["approval_id"]]


def test_arnav_signs_his_own_shared_room_routine_now(house):
    client, *_ = house
    asked = propose(client, ARNAV, wind_down(steps=KITCHEN)).json()
    assert asked["own"] is True  # he is the approver, so his app signs it at once


def test_one_card_per_routine_and_none_left_from_an_escalated_try():
    out = Outcome()
    out.show({"routine_id": "r1", "approval_id": "a"})
    out.show({"routine_id": "r1", "approval_id": "b"})
    out.show({"kind": "outfit"})
    assert [c.get("approval_id") for c in out.cards] == ["b", None]
