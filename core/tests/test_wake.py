"""The wake state: every signal, the quiet minutes, Back asleep, and the phone webhook."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from tests.memory import boot
from yeti import clock as clk
from yeti.live import MemoryBus
from yeti.routines import DEFAULTS
from yeti.wake import STATES, MemoryTransitions, Wake, WakeService, step, tick

CFG = DEFAULTS["morning"]
T0 = datetime(2026, 11, 20, 6, 30, tzinfo=UTC)
ARNAV = {"X-Dev-User": "owner"}
SECRET = {"Authorization": "Bearer ha-secret"}


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


@pytest.mark.parametrize("signal", ["charging_off", "focus_off"])
def test_taking_the_phone_off_the_charger_or_ending_sleep_focus_stirs(signal):
    got = step(Wake("asleep", T0), signal, at(1), CFG)
    assert got and got[0].state == "stirring" and got[1] == [signal]


@pytest.mark.parametrize("signal", ["im_up", "first_message"])
def test_saying_so_goes_straight_to_up(signal):
    got = step(Wake("asleep", T0), signal, at(1), CFG)
    assert got and got[0].state == "up" and got[0].up_at == at(1)
    assert step(Wake("up", T0, T0), signal, at(2), CFG) is None  # later messages change nothing


@pytest.mark.parametrize("signal", ["charging_on", "focus_on"])
def test_the_phone_going_back_before_fifteen_minutes_sends_it_back_to_sleep(signal):
    got = step(Wake("stirring", T0), signal, at(5), CFG)
    assert got and got[0].state == "asleep"


def test_stirring_becomes_up_after_fifteen_quiet_minutes_and_not_before():
    w = Wake("stirring", T0)
    assert tick(w, at(14), CFG) is None
    got = tick(w, at(15), CFG)
    assert got and got[0].state == "up" and got[0].up_at == at(15) and got[1] == ["quiet"]


@pytest.mark.parametrize("signal", ["charging_on", "focus_on"])
def test_the_phone_going_back_within_90_minutes_of_up_is_back_asleep(signal):
    up = Wake("up", T0, T0)
    got = step(up, signal, at(89), CFG)
    assert got and got[0].state == "back_asleep"
    assert step(up, signal, at(91), CFG) is None  # evening charging is not going back to bed


def test_a_back_asleep_person_stirs_again_when_the_phone_moves():
    w = Wake("back_asleep", at(30))
    assert step(w, "charging_off", at(60), CFG)[0].state == "stirring"
    assert step(w, "im_up", at(60), CFG)[0].state == "up"


def test_the_five_states_are_the_spec_names_and_away_is_not_one():
    assert STATES == ("asleep", "stirring", "up", "back_asleep", "rewake")


def test_the_phone_signals_count_wherever_the_phone_is():
    # nothing about Wi-Fi reaches `step`: a charger signal from anywhere stirs a sleeper
    got = step(Wake("asleep", T0), "charging_off", at(1), CFG)
    assert got and got[1] == ["charging_off"]


@pytest.mark.parametrize("hhmm", ["00:30", "04:50", "12:00", "23:00"])
@pytest.mark.parametrize("signal", ["charging_off", "focus_off", "im_up", "first_message"])
def test_a_signal_outside_the_morning_window_changes_nothing(hhmm, signal):
    w = Wake("asleep", clk.at_local(date(2026, 11, 20), clk.parse_time("00:10")))
    assert step(w, signal, clk.at_local(date(2026, 11, 20), clk.parse_time(hhmm)), CFG) is None


def test_the_window_opening_starts_the_morning_asleep_and_midnight_does_not():
    yesterday_up = Wake("up", at(-24 * 60), at(-24 * 60))
    midnight = datetime(2026, 11, 20, 0, 5, tzinfo=UTC)
    assert tick(yesterday_up, midnight, CFG) is None  # no reset at midnight
    opens = clk.at_local(date(2026, 11, 20), clk.parse_time("05:00"))
    got = tick(yesterday_up, opens, CFG)
    assert got and got[0].state == "asleep" and got[1] == ["window_open"]
    assert tick(Wake("up", T0, T0), at(60), CFG) is None  # the same morning
    # and a signal in the morning is read against a fresh asleep, not yesterday's up
    assert step(yesterday_up, "charging_off", at(1), CFG)[0].state == "stirring"


def test_the_window_comes_from_the_routine_config():
    late = {**CFG, "wake_window_start": "07:00"}
    assert step(Wake("asleep", T0), "charging_off", at(1), late) is None  # 06:31 is too early now


def test_rewake_is_entered_by_the_clock_and_left_by_the_same_signals():
    got = step(Wake("asleep", T0), "rewake_due", at(100), CFG)
    assert got and got[0].state == "rewake"
    assert step(Wake("up", T0, T0), "rewake_due", at(100), CFG) is None
    assert step(got[0], "rewake_due", at(101), CFG) is None
    assert step(got[0], "charging_off", at(102), CFG)[0].state == "stirring"
    assert step(got[0], "im_up", at(102), CFG)[0].state == "up"


def test_a_signal_that_changes_nothing_is_not_a_transition():
    assert step(Wake("asleep", T0), "charging_on", at(1), CFG) is None
    assert step(Wake("up", T0, T0), "charging_off", at(1), CFG) is None


async def test_every_change_is_one_row_that_names_signals_and_nothing_else():
    log = MemoryTransitions()
    svc = WakeService(MemoryBus(), log)
    who = uuid4()
    await svc.signal(who, "charging_off", at(0), CFG)
    await svc.tick(who, at(16), CFG)
    await svc.signal(who, "charging_on", at(40), CFG)
    rows = await log.of(who)
    assert [(r["from"], r["to"]) for r in rows] == [
        ("asleep", "stirring"), ("stirring", "up"), ("up", "back_asleep"),
    ]  # fmt: skip
    assert rows[0]["reason"] == ["charging_off"] and rows[1]["reason"] == ["quiet"]
    assert (await svc.state(who, at(41))).state == "back_asleep"
    await svc.signal(who, "charging_on", at(41), CFG)  # nothing changes
    assert len(await log.of(who)) == 3


async def test_the_state_survives_a_restart_because_it_is_held_outside_the_process():
    held, log = MemoryBus(), MemoryTransitions()
    who = uuid4()
    await WakeService(held, log).signal(who, "charging_off", at(0), CFG)
    after_restart = WakeService(held, log)
    assert (await after_restart.state(who, at(1))).state == "stirring"
    assert (await after_restart.tick(who, at(16), CFG)).state == "up"


# the webhook


@pytest.fixture
def client(make_settings, monkeypatch):
    c, users, access = boot(make_settings, monkeypatch, ha_webhook_secret="ha-secret")
    with c:
        c.access = access
        yield c


def phone(c, signal, **kw):
    body = {"person": "Arnav", "signal": signal, "at": "2026-11-20T06:30:00+00:00", **kw}
    return c.post("/v1/webhooks/ha/phone", json=body, headers=SECRET)


def test_each_phone_signal_moves_the_state_through_the_route(client):
    assert phone(client, "charging_off", wifi_home=True).json() == {"state": "stirring"}
    assert phone(client, "charging_on", wifi_home=True).json() == {"state": "asleep"}
    assert phone(client, "focus_off", wifi_home=True).json() == {"state": "stirring"}
    assert phone(client, "focus_on", wifi_home=True).json() == {"state": "asleep"}
    assert phone(client, "focus_on", wifi_home=True).json() == {"state": None}


def test_a_wifi_name_is_refused_because_core_never_sees_it(client):
    got = phone(client, "charging_off", wifi_home=True, ssid="HomeNet-5G")
    assert got.status_code == 422
    assert client.access.transitions.rows == []


def test_nothing_recorded_contains_a_wifi_name_or_a_value(client):
    phone(client, "charging_off", wifi_home=True)
    phone(client, "charging_on", wifi_home=False)
    text = repr(client.access.transitions.rows)
    assert "HomeNet" not in text and "ssid" not in text.lower()


def test_the_phone_webhook_needs_the_secret_and_a_known_person(client):
    body = {"person": "Arnav", "signal": "charging_off"}
    assert client.post("/v1/webhooks/ha/phone", json=body).status_code == 401
    bad = client.post("/v1/webhooks/ha/phone", json=body, headers={"Authorization": "Bearer no"})
    assert bad.status_code == 401
    missing = client.post(
        "/v1/webhooks/ha/phone", json={**body, "person": "Nobody"}, headers=SECRET
    )
    assert missing.status_code == 404


def test_the_phone_webhook_is_off_until_the_secret_is_set(make_settings, monkeypatch):
    c, _, _ = boot(make_settings, monkeypatch)
    with c:
        body = {"person": "Arnav", "signal": "charging_off"}
        assert c.post("/v1/webhooks/ha/phone", json=body, headers=SECRET).status_code == 404


def test_the_first_message_of_the_day_moves_a_sleeper_to_up(client):
    client.app.state.clock = clk.FixedClock(T0)  # inside the morning window
    client.post("/v1/chat", json={"message": "morning"}, headers=ARNAV)
    rows = client.access.transitions.rows
    assert [(r["from"], r["to"], r["reason"]) for r in rows] == [
        ("asleep", "up", ["first_message"])
    ]


def test_arriving_at_the_office_marks_the_day_and_leaving_home_leaves_the_wake_state_alone(client):
    client.post("/v1/dev/zone", json={"zone": "Home", "event": "leave"}, headers=ARNAV)
    assert client.access.transitions.rows == []
    client.post("/v1/dev/zone", json={"zone": "Office", "event": "arrive"}, headers=ARNAV)
    today = clk.today(datetime.now(UTC)).isoformat()
    week = client.get(f"/v1/office-days?week={today}", headers=ARNAV).json()
    assert week["done"] == 1
