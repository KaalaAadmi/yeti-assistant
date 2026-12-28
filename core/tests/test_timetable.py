"""The bus and Luas timetable stays fresh: checked daily at 03:30 Dublin time, unpacked only when
it or the commute changed. A fake server answers: nothing here reaches the NTA."""

import asyncio
import io
import threading
import zipfile
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import httpx2
import pytest
from procrastinate.testing import InMemoryConnector

from yeti import timetable
from yeti.connectors import tfi
from yeti.connectors.registry import Mode
from yeti.jobs import make_jobs
from yeti.routines import DEFAULTS, MemoryRoutines, Routines

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)
TOMORROW = datetime(2026, 12, 29, 3, 31, tzinfo=UTC)  # just after 03:30 Dublin (GMT)
MODIFIED = "Sun, 27 Dec 2026 10:00:00 GMT"
OWNER = SimpleNamespace(id="arnav", role="owner")


def gtfs(*extra_stops: str, version: str | None = "v1") -> bytes:
    stops = [
        "Goldenbridge",
        "Abbey Street",
        "Damastown IBM",
        *extra_stops,
    ]
    files = {
        "stops.txt": "stop_id,stop_name\n" + "".join(f"S{i},{n}\n" for i, n in enumerate(stops)),
        "routes.txt": "route_id,route_short_name,route_type\nR,Red,0\n",
        "trips.txt": "route_id,service_id,trip_id\nR,WK,T1\n",
        "stop_times.txt": "trip_id,arrival_time,stop_id,stop_sequence\n"
        + "".join(f"T1,08:{i:02}:00,S{i},{i}\n" for i in range(len(stops))),
        "calendar_dates.txt": "service_id,date,exception_type\nWK,20261228,1\nWK,20271101,1\n",
    }
    if version:
        files["feed_info.txt"] = f"feed_publisher_name,feed_version\nNTA,{version}\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(zipfile.ZipInfo(name), text)  # a fixed date: the same files, the same bytes
    return out.getvalue()


class Server:
    """The NTA, pretended. `honours` False ignores conditional requests and always answers 200."""

    def __init__(self):
        self.body, self.etag, self.honours, self.status = gtfs(), '"a"', True, 200
        self.asked: list[httpx2.Request] = []
        self.gate: asyncio.Event | None = None

    async def __call__(self, request):
        self.asked.append(request)
        if self.gate:
            await self.gate.wait()
        if self.status != 200:
            return httpx2.Response(self.status)
        if self.honours and request.headers.get("if-none-match") == self.etag:
            return httpx2.Response(304)
        return httpx2.Response(
            200, content=self.body, headers={"ETag": self.etag, "Last-Modified": MODIFIED}
        )


@pytest.fixture
def world(monkeypatch):
    server, unpacked = Server(), []
    real_client, real_load = httpx2.AsyncClient, tfi.load_zip

    def client(**kw):
        return real_client(transport=httpx2.MockTransport(server), **kw)

    def load(*args):
        unpacked.append(threading.current_thread() is threading.main_thread())
        return real_load(*args)

    monkeypatch.setattr(tfi.httpx2, "AsyncClient", client)
    monkeypatch.setattr(tfi, "load_zip", load)
    routines = Routines(MemoryRoutines())
    mode, owner = [Mode.LIVE], [OWNER]

    async def registry():
        return SimpleNamespace(mode=lambda name: mode[0])

    async def by_role(role):
        if isinstance(owner[0], Exception):
            raise owner[0]
        return owner[0]

    st = SimpleNamespace(
        timetable=tfi.MemoryTimetable(),
        sources=SimpleNamespace(registry=registry),
        users=SimpleNamespace(by_role=by_role),
        routines=routines,
        settings=SimpleNamespace(tfi_static_url="https://timetable.test/x.zip", tfi_stop_ids=[]),
    )

    async def check(now=NOW):
        await timetable.check(st, now)
        return await st.timetable.state()

    return SimpleNamespace(
        st=st, server=server, unpacked=unpacked, check=check, mode=mode, owner=owner
    )


async def test_a_new_box_loads_it_off_the_main_thread_and_records_the_version(world):
    state = await world.check()
    assert state.result == "updated" and state.failures == 0 and state.running_since is None
    assert (state.version, state.dated) == ("v1", date(2026, 12, 27))
    assert world.unpacked == [False]
    assert (await world.st.timetable.stop_ids(["Abbey Street"])) == ["S1"]
    # a year of days, not ten: an unchanged file is never unpacked again
    assert ("WK", date(2027, 11, 1)) in world.st.timetable.data.services


async def test_no_feed_info_still_gives_a_date(world):
    world.server.body = gtfs(version=None)
    state = await world.check()
    assert (state.version, state.dated) == (None, date(2026, 12, 27))


async def test_it_is_checked_once_a_day(world):
    await world.check()
    await world.check(NOW + timedelta(hours=10))
    assert len(world.server.asked) == 1
    await world.check(TOMORROW)
    assert len(world.server.asked) == 2


@pytest.mark.parametrize("honours", [True, False])
async def test_an_unchanged_file_is_not_unpacked(world, honours):
    world.server.honours = honours
    await world.check()
    state = await world.check(TOMORROW)
    asked = world.server.asked[-1].headers
    assert (asked["if-none-match"], asked["if-modified-since"]) == ('"a"', MODIFIED)
    assert state.result == "current" and state.checked_at == TOMORROW
    assert len(world.unpacked) == 1


async def test_a_changed_file_is_swapped_in_whole(world):
    await world.check()
    world.server.body, world.server.etag = gtfs("Abbey Street Upper", version="v2"), '"b"'
    state = await world.check(TOMORROW)
    assert state.result == "updated" and state.version == "v2"
    assert await world.st.timetable.stop_ids(["Abbey Street"]) == ["S1", "S3"]


@pytest.mark.parametrize("broken", [503, b"not a zip"])
async def test_a_failure_keeps_the_old_one_and_retries_hourly_six_times(world, broken, caplog):
    await world.check()
    old = world.st.timetable.data
    if isinstance(broken, int):
        world.server.status = broken
    else:
        world.server.body, world.server.etag = broken, '"b"'
    state = await world.check(TOMORROW)
    assert state.result == "failed" and world.st.timetable.data is old
    assert "Timetable load failed" in caplog.text
    await world.check(TOMORROW + timedelta(minutes=59))
    assert len(world.server.asked) == 2
    for hour in range(1, 12):
        await world.check(TOMORROW + timedelta(hours=hour))
    assert len(world.server.asked) == 1 + 1 + 6
    await world.check(TOMORROW + timedelta(days=1))  # the next daily check starts again
    await world.check(TOMORROW + timedelta(days=1, hours=1))
    assert len(world.server.asked) == 10


async def test_a_changed_stop_is_loaded_at_once_even_from_the_same_file(world):
    world.server.body = gtfs("Heuston")
    await world.check()
    partner = SimpleNamespace(id="priya", role="partner")
    await world.st.routines.change(partner, "morning", config={"commute": {"board": "Heuston"}})
    state = await world.check(NOW + timedelta(seconds=10))
    assert "if-none-match" not in world.server.asked[-1].headers
    assert state.result == "updated" and len(world.unpacked) == 2
    assert await world.st.timetable.stop_ids(["Heuston"]) == ["S3"]
    assert await world.st.timetable.stop_ids([DEFAULTS["morning"]["commute"]["board"]]) == ["S0"]


@pytest.mark.parametrize("change", [{"buses": ["39A"]}, "TFI_STOP_IDS"])
async def test_new_buses_or_stop_ids_count_as_new_stops(world, change):
    await world.check()
    if change == "TFI_STOP_IDS":
        world.st.settings.tfi_stop_ids = ["8220DB000785"]
    else:
        await world.st.routines.change(OWNER, "morning", config={"commute": change})
    await world.check(NOW + timedelta(seconds=10))
    assert len(world.unpacked) == 2


async def test_the_button_checks_again_and_two_presses_run_once(world):
    await world.check()
    later = NOW + timedelta(hours=1)
    world.server.gate = asyncio.Event()
    await world.st.timetable.press(later)
    await world.st.timetable.press(later)
    first = asyncio.create_task(world.check(later))
    await asyncio.sleep(0.05)
    await world.st.timetable.press(later)  # while it runs: shows the running one
    await world.check(later)  # a second worker slot
    assert (await world.st.timetable.state()).requested_at is None
    world.server.gate.set()
    state = await first
    await world.check(later + timedelta(seconds=10))
    assert len(world.server.asked) == 2 and state.result == "current"


async def test_a_run_that_was_killed_is_retried_an_hour_later(world):
    world.server.gate = asyncio.Event()
    killed = asyncio.create_task(world.check())
    await asyncio.sleep(0.05)
    killed.cancel()
    await asyncio.gather(killed, return_exceptions=True)
    world.server.gate = None
    state = await world.check(NOW + timedelta(seconds=10))
    assert len(world.server.asked) == 1
    # the lock is free, so that run is dead: no more "Checking…", and the button works
    assert not state.checking(NOW + timedelta(seconds=10)) and state.result == "failed"
    assert (await world.check(NOW + timedelta(hours=1))).result == "updated"


async def test_a_run_still_going_after_half_an_hour_is_not_called_a_failure(world):
    await world.check()
    world.server.gate = asyncio.Event()
    running = asyncio.create_task(world.check(TOMORROW))
    await asyncio.sleep(0.05)
    assert (await world.st.timetable.state()).result == "updated"  # the last one that ended
    world.server.gate.set()
    await running


async def test_anothers_name_that_matches_half_the_country_is_left_out(world, caplog):
    world.server.body = gtfs(*(f"Stop a{i}" for i in range(60)))
    partner = SimpleNamespace(id="priya", role="partner")
    await world.st.routines.change(partner, "morning", config={"commute": {"alight": "a"}})
    assert (await world.check()).result == "updated"
    assert len(world.st.timetable.data.stops) == 3  # the owner's own three
    assert "matches too many stops" in caplog.text


async def test_the_owners_own_name_is_never_left_out(world):
    """ "Abbey Street" is matched inside longer names all over the country."""
    world.server.body = gtfs(*(f"Abbey Street {i}" for i in range(60)))
    partner = SimpleNamespace(id="priya", role="partner")
    await world.st.routines.change(partner, "morning", config={"commute": {"buses": ["39A"]}})
    await world.check()
    assert len(await world.st.timetable.stop_ids(["Abbey Street"])) == 61


async def test_a_file_with_none_of_the_stops_does_not_replace_a_good_one(world):
    await world.check()
    old = world.st.timetable.data
    empty = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(world.server.body)) as src, zipfile.ZipFile(empty, "w") as z:
        for name in src.namelist():
            text = src.read(name).decode()
            z.writestr(name, text.splitlines()[0] + "\n" if name == "stop_times.txt" else text)
    world.server.body, world.server.etag = empty.getvalue(), '"b"'
    state = await world.check(TOMORROW)
    assert state.result == "failed" and world.st.timetable.data is old


async def test_it_waits_for_an_owner(world):
    world.owner[0] = None
    await world.check()
    world.owner[0] = OSError("connection lost")
    with pytest.raises(OSError):
        await world.check()
    assert world.server.asked == []
    world.owner[0] = OWNER
    assert (await world.check()).result == "updated"


async def test_with_no_live_timetable_a_press_is_dropped_and_nothing_is_asked(world):
    world.mode[0] = Mode.FAKE
    await world.st.timetable.press(NOW)
    state = await world.check()
    assert state.requested_at is None and world.server.asked == []
    assert state.result == "failed"  # said, not the last "Up to date"


def test_the_daily_check_is_at_half_past_three_in_dublin_across_the_clock_change():
    done = tfi.CheckState(checked_at=datetime(2027, 3, 27, 3, 30, tzinfo=UTC), tried="x")

    def due(*when):
        return timetable.due(done, "x", datetime(*when, tzinfo=UTC))

    # clocks went forward at 01:00 UTC on 28 March: 03:30 in Dublin is now 02:30 UTC
    assert due(2027, 3, 28, 2, 29) is None
    assert due(2027, 3, 28, 2, 30) == "daily"
    done.checked_at = datetime(2027, 10, 30, 2, 30, tzinfo=UTC)
    # and back on 31 October: 03:30 is 03:30 UTC again
    assert due(2027, 10, 31, 2, 30) is None
    assert due(2027, 10, 31, 3, 30) == "daily"


async def test_the_worker_job_checks_and_survives_an_error(world, caplog):
    app = make_jobs(world.st, InMemoryConnector())
    job = app.tasks["timetable_tick"]
    world.st.clock = lambda: NOW
    await job(timestamp=0)
    assert (await world.st.timetable.state()).result == "updated"
    world.owner[0] = OSError("connection lost")
    await job(timestamp=0)
    assert "Timetable check failed" in caplog.text
