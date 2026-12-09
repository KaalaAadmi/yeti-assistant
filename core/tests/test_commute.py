"""Leave-by on a small fixture, the live feed rules and the timetable loader. No network."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta

from google.transit import gtfs_realtime_pb2 as pb

from yeti import clock as clk
from yeti.commute import Ride, arrive_if_leaving, plan
from yeti.connectors.tfi import (
    FAKE_COMMUTE,
    MemoryTimetable,
    Tfi,
    decode,
    fake_tfi,
    feed_bytes,
    index_zip,
    load_zip,
    summarise,
)
from yeti.routines import DEFAULTS

DAY = date(2026, 11, 20)
LEGS = DEFAULTS["morning"]["commute"] | FAKE_COMMUTE | {"buses": ["38", "38A", "38D"]}
TARGET = clk.at_local(DAY, clk.parse_time("10:15"))
NOW = clk.at_local(DAY, clk.parse_time("07:30"))


def local(plan_time):
    return clk.local(plan_time).strftime("%H:%M")


async def rides(feed_late=None, cancelled=None, down=False, live=True):
    tfi, feed = await fake_tfi(DAY, lambda: NOW)
    feed.late, feed.cancelled, feed.down = feed_late or {}, cancelled or [], down
    return tfi, feed, await tfi.rides(DAY, LEGS, live=live)


async def test_a_normal_morning_works_backwards_from_the_target():
    _, _, (luas, bus, live) = await rides()
    got = plan(TARGET, bus, luas, LEGS, buffer=5)
    assert (local(got.bus.board), local(got.luas.board), local(got.leave_by)) == (
        "09:20", "09:00", "08:50",
    )  # fmt: skip
    assert local(got.arrive) == "10:10"  # the 38 reaches Damastown 10:05, then the 5 minute walk
    assert got.source == "timetable" and got.label == "(timetable, not live)"
    assert live


async def test_a_late_luas_moves_the_plan_to_the_one_before():
    _, _, (luas, bus, _) = await rides(feed_late={"L6": 600})  # the 09:00 Luas, ten minutes late
    got = plan(TARGET, bus, luas, LEGS, buffer=5)
    assert (local(got.luas.board), local(got.bus.board), local(got.leave_by)) == (
        "08:50", "09:20", "08:40",
    )  # fmt: skip
    assert got.source == "timetable"  # the Luas it settled on had no update


async def test_leaving_when_the_plan_said_misses_the_bus_and_arrives_late():
    _, _, (luas, bus, _) = await rides()
    on_time = arrive_if_leaving(clk.at_local(DAY, clk.parse_time("08:50")), bus, luas, LEGS)
    late = arrive_if_leaving(clk.at_local(DAY, clk.parse_time("08:56")), bus, luas, LEGS)
    assert local(on_time.arrive) == "10:10"
    assert local(late.arrive) == "10:25"  # missed the Luas, missed the 09:20, caught the 09:35


async def test_a_cancelled_trip_is_gone_from_the_plan():
    _, _, (luas, bus, _) = await rides(cancelled=["L6"])
    got = plan(TARGET, bus, luas, LEGS, buffer=5)
    assert local(got.luas.board) == "08:50"


async def test_the_live_feed_down_gives_the_timetable_and_says_so():
    _, _, (luas, bus, live) = await rides(down=True)
    got = plan(TARGET, bus, luas, LEGS, buffer=5)
    assert not live and got.source == "timetable" and local(got.leave_by) == "08:50"


async def test_no_timetable_at_all_gives_an_estimate_and_says_so():
    tfi = Tfi(MemoryTimetable(), None, clock=lambda: NOW)
    luas, bus, live = await tfi.rides(DAY, LEGS, live=True)
    got = plan(TARGET, bus, luas, LEGS, buffer=5)
    assert (luas, bus, live) == ([], [], False)
    assert got.source == "estimated" and got.label == "(estimated)"
    assert local(got.leave_by) == "08:55"  # 10:15 less 75 minutes typical, less 5 buffer


async def test_a_live_feed_with_no_luas_in_it_says_which_it_found():
    tfi, _, _ = await rides(feed_late={"B3": 120})
    assert tfi.report["luas_timetable"] > 0 and tfi.report["bus_live"] == 1
    assert "luas_live" not in tfi.report


async def test_a_hundred_asks_in_a_minute_make_one_request_and_a_minute_later_another():
    clock = clk.FixedClock(NOW)
    tfi, feed = await fake_tfi(DAY, clock)
    for _ in range(100):
        await tfi.live()
        clock.advance(seconds=0.5)
    assert feed.calls == 1
    clock.advance(seconds=61)
    await tfi.live()
    assert feed.calls == 2


async def test_a_feed_that_is_down_is_not_asked_again_inside_the_minute():
    clock = clk.FixedClock(NOW)
    tfi, feed = await fake_tfi(DAY, clock)
    feed.down = True
    for _ in range(5):
        assert await tfi.live() is None
    assert feed.calls == 1


def test_the_feed_decodes_from_the_wire_format():
    got = decode(feed_bytes(NOW, {"B1": 90}, ["L2"]), NOW)
    assert got.cancelled == {"L2"} and got.updates["B1"][0].delay == 90


def test_the_buffer_and_the_walks_move_leave_by():
    bus = [Ride("b", "38", TARGET - timedelta(minutes=55), TARGET - timedelta(minutes=10))]
    luas = [Ride("l", "Red", TARGET - timedelta(minutes=80), TARGET - timedelta(minutes=70))]
    got = plan(TARGET, bus, luas, LEGS | {"walk_home_to_luas": 9}, buffer=10)
    assert got.leave_by == TARGET - timedelta(minutes=80 + 9 + 10)


# the timetable loader, on a tiny GTFS zip


def gtfs() -> io.BytesIO:
    files = {
        "stops.txt": "stop_id,stop_name\nG,Goldenbridge\nA,Abbey Street\nD,Damastown IBM\nX,Far\n",
        "routes.txt": ("route_id,route_short_name,route_type\nR,Red Line,0\nb38,38,3\nb99,99,3\n"),
        "trips.txt": "route_id,service_id,trip_id\nR,WK,L1\nb38,WK,B1\nb99,WK,B9\nb38,SAT,B2\n",
        "stop_times.txt": (
            "trip_id,arrival_time,stop_id,stop_sequence\n"
            "L1,08:00:00,G,1\nL1,08:12:00,A,2\n"
            "B1,08:40:00,A,1\nB1,09:25:00,D,2\nB1,09:30:00,X,3\n"
            "B9,08:40:00,A,1\nB9,09:25:00,D,2\n"
            "B2,08:40:00,A,1\nB2,09:25:00,D,2\n"
        ),
        "calendar.txt": (
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "WK,1,1,1,1,1,0,0,20260101,20261231\nSAT,0,0,0,0,0,1,0,20260101,20261231\n"
        ),
        "calendar_dates.txt": "service_id,date,exception_type\nWK,20261225,2\n",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    buf.seek(0)
    return buf


async def test_the_loader_keeps_only_the_commute_and_the_days_a_service_runs():
    days = [date(2026, 11, 20), date(2026, 11, 21), date(2026, 12, 25)]
    got = load_zip(gtfs(), ["Goldenbridge (Red Line)", "Abbey Street (Red Line)", "Damastown IBM"],
                   [], days, ["38"])  # fmt: skip
    assert set(got.stops) == {"G", "A", "D"}  # Far Away is not a commute stop
    assert {r.trip_id for r in got.rows} == {"L1", "B1", "B2"}  # the 99 is not on the list
    assert ("WK", date(2026, 11, 20)) in got.services
    assert ("WK", date(2026, 12, 25)) not in got.services  # removed by calendar_dates
    assert ("SAT", date(2026, 11, 21)) in got.services
    table = MemoryTimetable()
    await table.replace(got, datetime.now(UTC))
    names = ["Goldenbridge", "Abbey Street", "Damastown IBM"]
    start, end = await table.stop_ids(names[1:2]), await table.stop_ids(names[2:])
    pairs = await table.pairs(date(2026, 11, 20), "bus", ["38"], start, end)
    assert [(p["trip"], p["board"], p["alight"]) for p in pairs] == [("B1", 31200, 33900)]
    assert await table.pairs(date(2026, 11, 22), "bus", ["38"], start, end) == []


def test_the_summary_counts_trips_by_type_and_at_my_stops():
    types, stops = index_zip(gtfs(), ["Goldenbridge (Red Line)", "Damastown IBM"], [])
    assert stops == {"G", "D"} and types["L1"] == "0" and types["B1"] == "3"
    got = summarise(feed_bytes(NOW, {"L1": 60, "B1": 0, "B9": 0, "NEW": 5}), types, stops)
    assert got["trips"] == {"tram": 1, "bus": 2, "unknown": 1}
    msg = pb.FeedMessage.FromString(feed_bytes(NOW, {"L1": 60, "B9": 0}))
    msg.entity[0].trip_update.stop_time_update[0].stop_id = "G"
    got = summarise(msg.SerializeToString(), types, stops)
    assert got["serving_stops"] == 1  # only L1 touches a configured stop
    assert got["at"] == NOW.replace(microsecond=0)
