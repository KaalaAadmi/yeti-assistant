"""What Today's weather, commute and running-late cards are drawn from (Q88 a). Real core, with the
connectors' fakes."""

from datetime import timedelta

from tests.test_day import ARNAV, FRI, local, world  # noqa: F401 (the fixture)
from yeti import clock as clk
from yeti.leave import leave_tick
from yeti.office_tools import plan_day


def today(c):
    return c.get("/v1/today", headers=ARNAV).json()


def go_to_office(st, owner, run):
    run(lambda: st.office.plan(owner.id, FRI, "office"))


def late(st, owner, run):
    """Tick late enough in the window that getting ready from now misses the target."""
    leave = run(lambda: leave_tick(st, owner, local(FRI, "07:00")))["leave_by"]
    st.clock = clk.FixedClock(clk.local(__import__("datetime").datetime.fromisoformat(leave)))
    st.clock.now += timedelta(minutes=10)
    run(lambda: leave_tick(st, owner, st.clock()))


def test_the_brief_carries_the_weather_now_and_for_the_day_and_the_legs(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    assert c.post("/v1/today/brief", headers=ARNAV).status_code == 200
    brief = today(c)["brief"]
    w = brief["weather"]
    assert w["at"] == "07:00" and w["fake"] is True
    assert (w["temp"], w["low"], w["high"]) == (9, 7, 14)  # the fake forecast
    assert w["summary"] == "Light rain"
    modes = [leg["mode"] for leg in brief["legs"]]
    assert modes == ["luas", "bus"]
    assert all(leg["board"] < leg["alight"] for leg in brief["legs"])
    assert brief["running_late"] is None


def test_running_late_shows_with_no_brief_yet_and_go_in_ends_it(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    late(st, owner, run)
    got = today(c)["brief"]
    assert got["text"] is None  # not up, so nothing wrote the brief: the card still shows
    card = got["running_late"]
    assert card["text"] and card["arrive"] > "09:00"
    assert card["next"]["mode"] == "bus"
    assert [x["value"] for x in card["choices"]] == ["office", "home"]

    put = c.put(f"/v1/office-days/{FRI}", headers=ARNAV, json={"planned": "office"})
    assert put.status_code == 200
    run(lambda: leave_tick(st, owner, st.clock()))  # the next tick does not bring it back
    assert today(c)["brief"]["running_late"] is None
    assert today(c)["brief"]["legs"]


def test_working_from_home_takes_the_commute_off_today(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    late(st, owner, run)
    c.put(f"/v1/office-days/{FRI}", headers=ARNAV, json={"planned": "home"})
    got = today(c)
    assert got["leave_by"] is None and got["brief"] is None


def test_a_brief_stored_before_these_fields_and_a_failed_run_still_read(world):  # noqa: F811
    c, st, tape, owner, run = world

    async def store(output, status):
        run_id = await st.runner.runs.claim(owner.id, "morning", FRI, True)
        await st.runner.runs.finish(run_id, status, output)

    run(lambda: store({"error": "ValueError"}, "error"))
    assert today(c)["brief"] is None


def test_a_written_brief_is_not_left_running(world):  # noqa: F811
    c, st, tape, owner, run = world
    assert c.post("/v1/today/brief", headers=ARNAV).status_code == 200
    since = st.clock() - timedelta(days=1)
    turns = st.chat_store.turns
    assert [t for t in turns.values() if t["channel"] == "routine"]
    assert run(lambda: st.chat_store.running_for(owner.id, since)) == []


def test_fake_times_stay_marked_before_any_brief_is_written(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    late(st, owner, run)
    brief = today(c)["brief"]
    assert brief["text"] is None and brief["legs"]
    assert brief["fake"] is True


def test_a_read_in_the_middle_of_a_tick_still_has_the_late_card(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    late(st, owner, run)
    key = f"late:{owner.id}:{FRI}"
    writes, real = [], st.wake.held.set

    async def watch(k, v, ttl):
        if k == key:
            writes.append(v)
        return await real(k, v, ttl)

    st.wake.held.set = watch
    run(lambda: leave_tick(st, owner, st.clock()))
    assert len(writes) == 1 and writes[0]  # one write, never blanked first


def test_go_in_said_in_chat_ends_the_card_too(world):  # noqa: F811
    c, st, tape, owner, run = world
    go_to_office(st, owner, run)
    late(st, owner, run)
    run(lambda: plan_day(st.office, owner, FRI, "office", None))
    run(lambda: leave_tick(st, owner, st.clock()))
    assert today(c)["brief"]["running_late"] is None


def test_the_weather_now_is_this_hours_not_the_last_ones(world):  # noqa: F811
    c, st, tape, owner, run = world
    st.clock = clk.FixedClock(local(FRI, "10:00"))  # the rain stopped at 10:00
    assert c.post("/v1/today/brief", headers=ARNAV).status_code == 200
    w = today(c)["brief"]["weather"]
    assert (w["at"], w["temp"], w["summary"]) == ("10:00", 10, "Partly cloud")
