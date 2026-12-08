"""The clock, routine settings, office days and the runner: the base of the morning routines."""

from datetime import UTC, date, datetime, time

import pytest

from tests.conftest import MemoryUsers
from tests.memory import boot
from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from yeti import clock as clk
from yeti.office_days import MemoryOffice, OfficeDays, is_bank_holiday
from yeti.routines import MemoryRoutines, Routines
from yeti.runner import MemoryRuns, Runner

ARNAV = {"X-Dev-User": "owner"}
MARCO = {"X-Dev-User": "flatmate"}


# the clock, across both daylight-saving changes (2026: 29 March forward, 25 October back)


def test_a_wall_time_is_the_same_every_side_of_the_spring_change():
    before = clk.at_local(date(2026, 3, 28), time(8, 0))
    after = clk.at_local(date(2026, 3, 30), time(8, 0))
    assert before == datetime(2026, 3, 28, 8, 0, tzinfo=UTC)  # winter, UTC+0
    assert after == datetime(2026, 3, 30, 7, 0, tzinfo=UTC)  # summer, UTC+1


def test_a_wall_time_is_the_same_every_side_of_the_autumn_change():
    before = clk.at_local(date(2026, 10, 24), time(21, 30))
    after = clk.at_local(date(2026, 10, 26), time(21, 30))
    assert before == datetime(2026, 10, 24, 20, 30, tzinfo=UTC)
    assert after == datetime(2026, 10, 26, 21, 30, tzinfo=UTC)


def test_the_day_is_dublin_s_not_utc_s():
    just_before_midnight_in_utc = datetime(2026, 7, 1, 23, 30, tzinfo=UTC)  # 00:30 on the 2nd
    assert clk.today(just_before_midnight_in_utc) == date(2026, 7, 2)


def test_the_week_is_monday_to_sunday():
    assert clk.week_of(date(2026, 11, 22)) == (date(2026, 11, 16), date(2026, 11, 22))  # a Sunday
    assert clk.week_of(date(2026, 11, 23)) == (date(2026, 11, 23), date(2026, 11, 29))


def test_the_fixed_clock_moves_by_hand():
    now = clk.FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    now.advance(hours=2)
    assert now() == datetime(2026, 1, 1, 2, tzinfo=UTC)


# routine settings


@pytest.fixture
def client(make_settings, monkeypatch):
    c, users, _ = boot(make_settings, monkeypatch)
    with c:
        yield c


def test_only_the_owners_routines_are_on_by_default(client):
    mine = {r["name"]: r for r in client.get("/v1/routines", headers=ARNAV).json()}
    assert mine["morning"]["enabled"] and mine["night_checkin"]["enabled"]
    assert mine["morning"]["config"]["target_arrival"] == "10:15"
    assert mine["morning"]["config"]["commute"]["buses"] == ["38D", "38A", "38"]
    theirs = client.get("/v1/routines", headers=MARCO).json()
    assert not any(r["enabled"] for r in theirs)


def test_a_person_changes_their_own_routine_only(client):
    got = client.patch(
        "/v1/routines/morning",
        json={"enabled": True, "config": {"weekly_target": 2, "news": True}},
        headers=MARCO,
    )
    assert got.status_code == 200 and got.json()["config"]["weekly_target"] == 2
    arnav = client.get("/v1/routines", headers=ARNAV).json()
    assert next(r for r in arnav if r["name"] == "morning")["config"]["weekly_target"] == 3


@pytest.mark.parametrize(
    "config",
    [
        {"target_arrival": "25:00"},
        {"weekly_target": 9},
        {"weekly_target": True},
        {"nonsense": 1},
        {"commute": {"buses": []}},
        {"commute": {"wifi": "home"}},
    ],
)
def test_a_bad_setting_is_refused_and_changes_nothing(client, config):
    got = client.patch("/v1/routines/morning", json={"config": config}, headers=ARNAV)
    assert got.status_code == 422
    kept = client.get("/v1/routines", headers=ARNAV).json()
    assert next(r for r in kept if r["name"] == "morning")["config"]["weekly_target"] == 3


def test_an_unknown_routine_is_not_found(client):
    assert client.patch("/v1/routines/nope", json={}, headers=ARNAV).status_code == 404


def test_a_guest_has_no_routines(client):
    assert client.get("/v1/routines", headers={"X-Dev-User": "guest"}).status_code == 403


def test_a_commute_patch_keeps_the_legs_it_did_not_name(client):
    got = client.patch(
        "/v1/routines/morning",
        json={"config": {"commute": {"walk_home_to_luas": 7}}},
        headers=ARNAV,
    ).json()["config"]["commute"]
    assert got["walk_home_to_luas"] == 7 and got["board"] == "Goldenbridge (Red Line)"


# office days


def test_office_days_are_your_own_and_the_week_counts_actual_office_days(client):
    for day, kind in (("2026-11-16", "office"), ("2026-11-17", "home"), ("2026-11-18", "office")):
        assert (
            client.put(f"/v1/office-days/{day}", json={"actual": kind}, headers=ARNAV).status_code
            == 200
        )
    week = client.get("/v1/office-days?week=2026-11-20", headers=ARNAV).json()
    assert (week["done"], week["target"], week["week_start"]) == (2, 3, "2026-11-16")
    assert client.get("/v1/office-days?week=2026-11-20", headers=MARCO).json()["done"] == 0


def test_a_day_can_be_off_and_a_bad_word_is_refused(client):
    ok = client.put("/v1/office-days/2026-11-19", json={"planned": "off"}, headers=ARNAV)
    assert ok.json()["planned"] == "off"
    bad = client.put("/v1/office-days/2026-11-19", json={"planned": "remote"}, headers=ARNAV)
    assert bad.status_code == 422
    assert client.put("/v1/office-days/2026-11-19", json={}, headers=ARNAV).status_code == 422
    assert (
        client.put("/v1/office-days/soon", json={"planned": "home"}, headers=ARNAV).status_code
        == 422
    )


async def test_a_bank_holiday_is_off_and_is_not_asked_about():
    days = OfficeDays(MemoryOffice())
    assert is_bank_holiday(date(2026, 12, 25)) and is_bank_holiday(date(2026, 12, 26))
    assert await days.planned(OWNER.id, date(2026, 12, 25)) == "off"
    assert not await days.needs_answer(OWNER.id, date(2026, 12, 25))
    assert not await days.needs_answer(OWNER.id, date(2026, 11, 21))  # a Saturday
    assert await days.needs_answer(OWNER.id, date(2026, 11, 20))  # an ordinary Friday
    await days.plan(OWNER.id, date(2026, 11, 20), "home")
    assert not await days.needs_answer(OWNER.id, date(2026, 11, 20))


async def test_the_week_count_turns_over_at_dublin_midnight_on_sunday():
    days = OfficeDays(MemoryOffice())
    await days.record(OWNER.id, date(2026, 11, 22), "office")  # Sunday, the old week
    await days.record(OWNER.id, date(2026, 11, 23), "office")  # Monday, the new one
    sunday_night = datetime(2026, 11, 22, 23, 59, tzinfo=UTC)
    monday_early = datetime(2026, 11, 23, 0, 1, tzinfo=UTC)
    assert (await days.week(OWNER.id, clk.today(sunday_night), 3))["done"] == 1
    assert (await days.week(OWNER.id, clk.today(monday_early), 3))["done"] == 1
    summer_sunday = datetime(2026, 7, 5, 23, 30, tzinfo=UTC)  # already Monday 6 July in Dublin
    assert clk.today(summer_sunday) == date(2026, 7, 6)
    assert clk.week_of(clk.today(summer_sunday))[0] == date(2026, 7, 6)


# the runner: once a day, and the dev route


def make_runner():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    return Runner(Routines(MemoryRoutines()), MemoryRuns(), users), users


async def test_a_routine_fires_once_even_with_two_workers():
    seen = []

    async def routine(user, config, now, day):
        seen.append((user.id, day))
        return {"sent": True}

    runner_a, _ = make_runner()
    runner_a.register("night_checkin", routine, at_key="at")
    runner_b = Runner(
        runner_a.routines, runner_a.runs, runner_a.users
    )  # a second worker, one store
    runner_b.register("night_checkin", routine, at_key="at")
    now = datetime(2026, 11, 20, 21, 31, tzinfo=UTC)
    await runner_a.tick(now)
    await runner_b.tick(now)
    await runner_a.tick(now.replace(minute=40))
    assert seen == [(OWNER.id, date(2026, 11, 20))]  # only Arnav is on by default


async def test_a_restart_late_in_the_evening_still_runs_it_once_then_never_again():
    seen = []

    async def routine(user, config, now, day):
        seen.append(now)

    runner, _ = make_runner()
    runner.register("night_checkin", routine, at_key="at", late_minutes=90)
    await runner.tick(datetime(2026, 11, 20, 21, 29, tzinfo=UTC))  # not yet
    await runner.tick(datetime(2026, 11, 20, 22, 40, tzinfo=UTC))  # the worker was down at 21:30
    await runner.tick(datetime(2026, 11, 20, 22, 41, tzinfo=UTC))
    await runner.tick(datetime(2026, 11, 20, 23, 5, tzinfo=UTC))  # past the window
    assert len(seen) == 1


async def test_a_routine_runs_at_its_local_time_on_both_sides_of_the_clock_change():
    seen = []

    async def routine(user, config, now, day):
        seen.append(day)

    runner, _ = make_runner()
    runner.register("night_checkin", routine, at_key="at")
    winter = datetime(2026, 10, 24, 20, 31, tzinfo=UTC)  # 21:31 in Dublin, still summer time
    assert clk.local(winter).hour == 21
    await runner.tick(winter.replace(hour=19, minute=59))  # 20:59 in Dublin: not yet
    assert seen == []
    await runner.tick(winter)
    after = datetime(2026, 10, 26, 21, 31, tzinfo=UTC)  # 21:31 in Dublin, now winter time
    await runner.tick(after)
    assert seen == [date(2026, 10, 24), date(2026, 10, 26)]


async def test_a_failing_routine_is_recorded_and_does_not_stop_the_next_person():
    async def routine(user, config, now, day):
        raise RuntimeError("down")

    runner, _ = make_runner()
    runner.register("night_checkin", routine, at_key="at")
    out = await runner.run("night_checkin", OWNER, datetime(2026, 11, 20, 21, 31, tzinfo=UTC))
    assert out["status"] == "error" and out["output"] == {"error": "RuntimeError"}


def test_the_dev_route_runs_a_routine_as_of_a_moment(client):
    seen = []

    async def routine(user, config, now, day):
        seen.append((now, day))
        return {"ok": True}

    client.app.state.runner.register(
        "night_checkin", routine, at_key="at", for_day=lambda n: clk.today(n)
    )
    got = client.post(
        "/v1/dev/routines/night_checkin/run",
        json={"at": "2026-03-29T21:30:00+01:00"},
        headers=ARNAV,
    )
    assert got.status_code == 200 and got.json()["status"] == "ok"
    assert seen[0][1] == date(2026, 3, 29)
    again = client.post(
        "/v1/dev/routines/night_checkin/run",
        json={"at": "2026-03-29T21:30:00+01:00"},
        headers=ARNAV,
    )
    assert again.json()["status"] == "already_ran"
    assert (
        client.post(
            "/v1/dev/routines/night_checkin/run", json={"at": "2026-03-29T21:30:00"}, headers=ARNAV
        ).status_code
        == 422
    )
    assert client.post("/v1/dev/routines/nope/run", headers=ARNAV).status_code == 404


def test_the_dev_route_does_not_exist_in_production(make_settings, monkeypatch):
    c, _, _ = boot(make_settings, monkeypatch)
    c.app.state.settings = make_settings(yeti_env="production", yeti_dev_login=True)
    with c:
        c.app.state.settings = make_settings(yeti_env="production", yeti_dev_login=True)
        assert c.post("/v1/dev/routines/night_checkin/run", headers=ARNAV).status_code == 404
