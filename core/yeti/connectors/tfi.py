"""Transport for Ireland: the timetable (static GTFS) and live trip updates (GTFS-Realtime v2).

The timetable is `GTFS_Realtime.zip`, checked daily (`yeti.timetable`), streamed and cut down to
the stops of the commute, so the tables stay small. Live updates are a protobuf feed with an
`x-api-key`. The feed is asked for at most once a minute, whoever asks: every caller reads the same
cached copy. A feed that is down leaves the timetable (`source` "timetable"), and no timetable
leaves an estimate.

The Luas may or may not appear in the live feed. `Tfi.report` counts how many of today's Luas and
bus rides had a live update, so the first real run says which it is.
"""

import csv
import hashlib
import io
import logging
import re
import zipfile
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

import httpx2
from google.transit import gtfs_realtime_pb2 as pb

from yeti import clock as clk
from yeti.commute import Ride
from yeti.connectors.base import ConnectorError

log = logging.getLogger(__name__)

POLL = timedelta(seconds=60)
STUCK = timedelta(minutes=30)  # a run older than this was killed, not slow
TRAM, BUS = "0", "3"  # GTFS route_type
MOST_STOPS = 50  # another person's commute name matching more is not a stop's name
FeedGetter = Callable[[], Awaitable[bytes]]


# --- the timetable --------------------------------------------------------------------------


@dataclass
class Row:
    trip_id: str
    stop_id: str
    route: str
    mode: str  # "bus" or "luas"
    service_id: str
    arrive: int  # seconds after the service day's midnight; may pass 86400
    seq: int


@dataclass
class Loaded:
    stops: dict[str, str] = field(default_factory=dict)  # stop_id -> name
    rows: list[Row] = field(default_factory=list)
    services: set[tuple[str, date]] = field(default_factory=set)
    version: str | None = None  # `feed_info.txt`, which is optional
    start: date | None = None


@dataclass
class CheckState:
    """The checking of the timetable: one row. `tried` and `loaded` name the stops and buses of the
    last attempt and of the file in use."""

    requested_at: datetime | None = None  # the button
    running_since: datetime | None = None
    checked_at: datetime | None = None
    result: str | None = None  # "updated", "current" or "failed"
    failures: int = 0
    tried: str | None = None
    loaded: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    sha256: str | None = None
    version: str | None = None
    dated: date | None = None

    def checking(self, now: datetime) -> bool:
        return bool(self.requested_at) or bool(
            self.running_since and now - self.running_since < STUCK
        )


class Timetable(Protocol):
    async def replace(self, data: Loaded, at: datetime, /, **state) -> None: ...
    async def state(self) -> CheckState: ...
    async def save(self, **state) -> None: ...
    async def press(self, now: datetime) -> None: ...
    def lock(self) -> AbstractAsyncContextManager[bool]: ...
    async def loaded_at(self) -> datetime | None: ...
    async def stop_ids(self, names: list[str]) -> list[str]: ...
    async def pairs(
        self, day: date, mode: str, routes: list[str] | None, start: list[str], end: list[str]
    ) -> list[dict]: ...


def base_name(name: str) -> str:
    """`Goldenbridge (Red Line)` -> `goldenbridge`. The bracket is the line, not the stop."""
    return re.sub(r"\s*\(.*?\)\s*", " ", name).strip().lower()


def load_zip(
    source,
    names: list[str],
    extra_ids: list[str],
    days: list[date],
    routes: list[str],
    others: list[str] = (),
) -> Loaded:
    """Read a GTFS zip once, keeping only what the commute needs. `names` are stop names (matched
    on the part before any bracket), `extra_ids` are stop ids from TFI_STOP_IDS, `routes` the bus
    numbers wanted. Every tram is kept, because the Luas line is the one named by its stops.
    `others` are matched like `names`, unless one matches more than `MOST_STOPS`."""
    wanted = {base_name(n) for n in names}
    capped = {base_name(n) for n in others} - wanted
    out = Loaded()
    with zipfile.ZipFile(source) as z:

        def table(name: str):
            with z.open(name) as raw:
                yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))

        found: dict[str, dict[str, str]] = {w: {} for w in capped if w}
        for s in table("stops.txt"):
            name = s["stop_name"].lower()
            if s["stop_id"] in extra_ids or any(w and w in name for w in wanted):
                out.stops[s["stop_id"]] = s["stop_name"]
            for w, stops in found.items():
                if len(stops) <= MOST_STOPS and w in name:
                    stops[s["stop_id"]] = s["stop_name"]
        for w, stops in found.items():
            # or a household member's "a" would keep the whole country's rows in memory
            if len(stops) > MOST_STOPS:
                log.warning("%r matches too many stops, so it is left out", w)
            else:
                out.stops.update(stops)
        kept = [r for r in table("stop_times.txt") if r["stop_id"] in out.stops]
        kept_ids = {k["trip_id"] for k in kept}
        trips = {t["trip_id"]: t for t in table("trips.txt") if t["trip_id"] in kept_ids}
        info = {r["route_id"]: r for r in table("routes.txt")}
        bus_wanted = {b.lower() for b in routes}
        for k in kept:
            trip = trips.get(k["trip_id"])
            route = info.get(trip["route_id"]) if trip else None
            if route is None:
                continue
            mode = "luas" if route["route_type"] == TRAM else "bus"
            label = route["route_short_name"]
            if mode == "bus" and label.lower() not in bus_wanted:
                continue
            out.rows.append(
                Row(k["trip_id"], k["stop_id"], label, mode, trip["service_id"],
                    _secs(k["arrival_time"]), int(k["stop_sequence"]))
            )  # fmt: skip
        services = {r.service_id for r in out.rows}
        out.services = _service_days(z, services, set(days))
        if "feed_info.txt" in z.namelist():
            about = next(table("feed_info.txt"), {})
            out.version = (about.get("feed_version") or "").strip()[:80] or None
            start = (about.get("feed_start_date") or "").strip()
            out.start = _gtfs_date(start) if start.isdigit() and len(start) == 8 else None
    return out


def _secs(text: str) -> int:
    h, m, s = (int(p) for p in text.split(":"))
    return h * 3600 + m * 60 + s


def _service_days(z: zipfile.ZipFile, services: set[str], days: set[date]) -> set:
    found: set[tuple[str, date]] = set()
    names = z.namelist()

    def table(name: str):
        with z.open(name) as raw:
            yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))

    if "calendar.txt" in names:
        weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        for c in table("calendar.txt"):
            if c["service_id"] not in services:
                continue
            first, last = _gtfs_date(c["start_date"]), _gtfs_date(c["end_date"])
            for d in days:
                if first <= d <= last and c[weekdays[d.weekday()]] == "1":
                    found.add((c["service_id"], d))
    if "calendar_dates.txt" in names:
        for c in table("calendar_dates.txt"):
            d = _gtfs_date(c["date"])
            if c["service_id"] in services and d in days:
                (found.add if c["exception_type"] == "1" else found.discard)((c["service_id"], d))
    return found


def _gtfs_date(text: str) -> date:
    return date(int(text[:4]), int(text[4:6]), int(text[6:]))


def pair_up(rows: list[Row], start: set[str], end: set[str]) -> list[dict]:
    """One ride per trip: from a stop in `start` to the next one after it in `end`."""
    by_trip: dict[str, list[Row]] = {}
    for r in rows:
        by_trip.setdefault(r.trip_id, []).append(r)
    out = []
    for trip, stops in by_trip.items():
        stops.sort(key=lambda r: r.seq)
        best = None
        for i, a in enumerate(stops):
            if a.stop_id not in start:
                continue
            b = next((x for x in stops[i + 1 :] if x.stop_id in end), None)
            if b and (best is None or b.arrive - a.arrive < best[1].arrive - best[0].arrive):
                best = (a, b)
        if best:
            a, b = best
            out.append(
                {
                    "trip": trip, "route": a.route, "board": a.arrive, "alight": b.arrive,
                    "board_stop": a.stop_id, "alight_stop": b.stop_id,
                    "board_seq": a.seq, "alight_seq": b.seq,
                }
            )  # fmt: skip
    return out


class MemoryTimetable:
    def __init__(self):
        self.data, self.at = Loaded(), None
        self._state, self._locked = CheckState(), False

    async def replace(self, data, at, /, **state):
        self.data, self.at = data, at
        await self.save(**state)

    async def state(self):
        return replace(self._state)

    async def save(self, **state):
        self._state = replace(self._state, **state)

    async def press(self, now):
        if not self._state.checking(now):
            await self.save(requested_at=now)

    @asynccontextmanager
    async def lock(self):
        if self._locked:
            yield False
            return
        self._locked = True
        try:
            yield True
        finally:
            self._locked = False

    async def loaded_at(self):
        return self.at

    async def stop_ids(self, names):
        wanted = {base_name(n) for n in names}
        return [i for i, n in self.data.stops.items() if any(w in n.lower() for w in wanted)]

    async def pairs(self, day, mode, routes, start, end):
        wanted = {r.lower() for r in routes} if routes else None
        rows = [
            r
            for r in self.data.rows
            if r.mode == mode
            and (r.service_id, day) in self.data.services
            and (wanted is None or r.route.lower() in wanted)
        ]
        return pair_up(rows, set(start), set(end))


class PgTimetable:
    def __init__(self, pool):
        self._pool = pool

    async def replace(self, data, at, /, **state):
        """The new timetable and what is known about its file, swapped in by one transaction."""
        async with self._pool.acquire() as conn, conn.transaction():
            for table in ("tfi_trips", "tfi_services", "tfi_stops"):
                await conn.execute(f"DELETE FROM {table}")  # noqa: S608  (fixed names)
            await conn.executemany(
                "INSERT INTO tfi_stops (stop_id, name) VALUES ($1, $2)", list(data.stops.items())
            )
            await conn.executemany(
                "INSERT INTO tfi_trips (trip_id, stop_id, route, mode, service_id, arrive, seq)"
                " VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT DO NOTHING",
                [
                    (r.trip_id, r.stop_id, r.route, r.mode, r.service_id, r.arrive, r.seq)
                    for r in data.rows
                ],
            )
            await conn.executemany(
                "INSERT INTO tfi_services (service_id, day) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                list(data.services),
            )
            await conn.execute(
                "INSERT INTO tfi_loaded (id, loaded_at) VALUES (true, $1)"
                " ON CONFLICT (id) DO UPDATE SET loaded_at = $1",
                at,
            )
            await self._save(conn, state)

    async def state(self):
        row = await self._pool.fetchrow(
            f"SELECT {', '.join(asdict(CheckState()))} FROM tfi_check"  # noqa: S608  (field names)
        )
        return CheckState(**dict(row))

    async def save(self, **state):
        await self._save(self._pool, state)

    async def _save(self, db, state: dict):
        if not state:
            return
        CheckState(**state)  # only its own fields become column names
        sets = ", ".join(f"{name} = ${i}" for i, name in enumerate(state, 1))
        await db.execute(f"UPDATE tfi_check SET {sets}", *state.values())  # noqa: S608

    async def press(self, now):
        await self._pool.execute(
            "UPDATE tfi_check SET requested_at = $1 WHERE requested_at IS NULL"
            " AND (running_since IS NULL OR running_since <= $2)",
            now,
            now - STUCK,
        )

    @asynccontextmanager
    async def lock(self):
        """One check at a time, across workers. A killed one's lock goes with its connection."""
        async with self._pool.acquire() as conn:
            got = await conn.fetchval("SELECT pg_try_advisory_lock(hashtext('yeti.timetable'))")
            try:
                yield got
            finally:
                if got:
                    await conn.execute("SELECT pg_advisory_unlock(hashtext('yeti.timetable'))")

    async def loaded_at(self):
        return await self._pool.fetchval("SELECT loaded_at FROM tfi_loaded")

    async def stop_ids(self, names):
        rows = await self._pool.fetch("SELECT stop_id, name FROM tfi_stops")
        wanted = {base_name(n) for n in names}
        return [r["stop_id"] for r in rows if any(w in r["name"].lower() for w in wanted)]

    async def pairs(self, day, mode, routes, start, end):
        rows = await self._pool.fetch(
            "SELECT t.trip_id, t.stop_id, t.route, t.mode, t.service_id, t.arrive, t.seq"
            " FROM tfi_trips t JOIN tfi_services s ON s.service_id = t.service_id"
            " WHERE s.day = $1 AND t.mode = $2 AND t.stop_id = ANY($3)",
            day,
            mode,
            [*start, *end],
        )
        keep = {r.lower() for r in routes} if routes else None
        got = [Row(*tuple(r)) for r in rows if keep is None or r["route"].lower() in keep]
        return pair_up(got, set(start), set(end))


# --- live updates ---------------------------------------------------------------------------


@dataclass
class Update:
    seq: int | None
    stop_id: str
    delay: int | None  # seconds
    at: int | None  # an absolute arrival time, epoch seconds


@dataclass
class Feed:
    at: datetime
    updates: dict[str, list[Update]] = field(default_factory=dict)
    cancelled: set[str] = field(default_factory=set)


def decode(raw: bytes, at: datetime) -> Feed:
    msg = pb.FeedMessage()
    try:
        msg.ParseFromString(raw)
    except Exception as err:  # protobuf raises its own DecodeError
        raise ConnectorError("The live transport feed was not readable.") from err
    feed = Feed(at)
    for e in msg.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        trip = tu.trip.trip_id
        if tu.trip.schedule_relationship == pb.TripDescriptor.CANCELED:
            feed.cancelled.add(trip)
            continue
        for s in tu.stop_time_update:
            if s.schedule_relationship == pb.TripUpdate.StopTimeUpdate.SKIPPED:
                continue
            ev = s.arrival if s.HasField("arrival") else s.departure
            feed.updates.setdefault(trip, []).append(
                Update(
                    s.stop_sequence if s.HasField("stop_sequence") else None,
                    s.stop_id,
                    ev.delay if ev.HasField("delay") else None,
                    ev.time or None,
                )
            )
    return feed


def delay_at(feed: Feed, trip: str, stop_id: str, seq: int) -> int | None:
    """Seconds late at a stop, or None if the feed says nothing about this trip's progress."""
    updates = feed.updates.get(trip)
    if not updates:
        return None
    for u in updates:
        if u.stop_id == stop_id and u.delay is not None:
            return u.delay
    earlier = [u for u in updates if u.seq is not None and u.seq <= seq and u.delay is not None]
    return max(earlier, key=lambda u: u.seq or 0).delay if earlier else None


class Tfi:
    def __init__(
        self,
        table: Timetable,
        get_feed: FeedGetter | None,
        *,
        clock: clk.Clock = clk.system_clock,
        fake: bool = False,
    ):
        self.table, self._get_feed, self._clock, self.fake = table, get_feed, clock, fake
        self._feed: Feed | None = None
        self._asked: datetime | None = None
        self.requests = 0
        self.report: dict[str, int] = {}
        self.names_found: dict[
            str, list[str]
        ] = {}  # what each commute name matched, for the dev page

    async def live(self) -> Feed | None:
        """The live feed, or None when it is down. At most one request a minute, for everyone."""
        now = self._clock()
        if self._asked and now - self._asked < POLL:
            return self._feed
        self._asked = now
        if self._get_feed is None:
            self._feed = None
            return None
        self.requests += 1
        try:
            self._feed = decode(await self._get_feed(), now)
        except (ConnectorError, httpx2.HTTPError) as err:
            log.warning("Live transport feed unavailable: %s", err)
            self._feed = None
        return self._feed

    async def rides(
        self, day: date, commute: dict, *, live: bool
    ) -> tuple[list[Ride], list[Ride], bool]:
        """Luas rides board to change, and bus rides change to alight, for a day. The flag says if
        a live feed was read. A trip the feed cancels is gone."""
        feed = await self.live() if live else None
        board = await self.table.stop_ids([commute["board"]])
        change = await self.table.stop_ids([commute["change"]])
        alight = await self.table.stop_ids([commute["alight"]])
        self.names_found = {"board": board, "change": change, "alight": alight}
        luas_raw = await self.table.pairs(day, "luas", None, board, change)
        bus_raw = await self.table.pairs(day, "bus", commute["buses"], change, alight)
        midnight = clk.at_local(day, clk.parse_time("00:00"))
        out, counts = ([], []), Counter()
        for k, (raws, kind) in enumerate(((luas_raw, "luas"), (bus_raw, "bus"))):
            for r in raws:
                if feed and r["trip"] in feed.cancelled:
                    continue
                late = delay_at(feed, r["trip"], r["board_stop"], r["board_seq"]) if feed else None
                late_end = (
                    delay_at(feed, r["trip"], r["alight_stop"], r["alight_seq"]) if feed else None
                )
                got = late is not None or late_end is not None
                counts[f"{kind}_live" if got else f"{kind}_timetable"] += 1
                out[k].append(
                    Ride(
                        r["trip"], r["route"],
                        midnight + timedelta(seconds=r["board"] + (late or late_end or 0)),
                        midnight + timedelta(seconds=r["alight"] + (late_end or late or 0)),
                        live=got,
                    )
                )  # fmt: skip
        self.report = dict(counts)
        return out[0], out[1], feed is not None


@dataclass
class Fetched:
    etag: str | None
    last_modified: str | None
    sha256: str


async def fetch_zip(
    url: str, dest, *, etag: str | None = None, last_modified: str | None = None
) -> Fetched | None:
    """Stream the timetable to a file. It is large, so it is never read into memory whole. With the
    last download's `etag` or `last_modified`, None says the file has not changed."""
    known = {"If-None-Match": etag, "If-Modified-Since": last_modified}
    known = {name: value for name, value in known.items() if value}
    digest = hashlib.sha256()
    async with httpx2.AsyncClient(timeout=300, follow_redirects=True) as http:
        async with http.stream("GET", url, headers=known) as resp:
            if resp.status_code == 304 and known:
                return None
            if resp.status_code != 200:
                raise ConnectorError(f"The timetable download answered {resp.status_code}.")
            with dest.open("wb") as out:  # noqa: ASYNC230  (a few large writes, once a day at most)
                async for chunk in resp.aiter_bytes():
                    out.write(chunk)
                    digest.update(chunk)
    return Fetched(resp.headers.get("etag"), resp.headers.get("last-modified"), digest.hexdigest())


def live_getter(url: str, key: str) -> FeedGetter:
    async def get() -> bytes:
        async with httpx2.AsyncClient(timeout=15) as http:
            resp = await http.get(url, headers={"x-api-key": key, "Cache-Control": "no-cache"})
        if resp.status_code != 200:
            raise ConnectorError(f"The transport feed answered {resp.status_code}.")
        return resp.content

    return get


# --- the fake ---------------------------------------------------------------------------------

FAKE_COMMUTE = {"board": "Goldenbridge", "change": "Abbey Street", "alight": "Damastown IBM"}


def fake_timetable(day: date) -> Loaded:
    """Luas every 10 minutes from 08:00 (12 minutes to Abbey Street), a 38 every 15 minutes from
    08:35 (45 minutes to Damastown). Enough to make a plan, a missed connection and a late Luas."""
    z = Loaded(
        stops={"G": "Goldenbridge", "A": "Abbey Street", "D": "Damastown IBM"},
        services={("WK", day)},
    )
    for i in range(18):
        t = f"L{i}"
        start = 8 * 3600 + i * 600
        z.rows += [
            Row(t, "G", "Red", "luas", "WK", start, 1),
            Row(t, "A", "Red", "luas", "WK", start + 720, 2),
        ]
    for i in range(12):
        t = f"B{i}"
        start = 8 * 3600 + 35 * 60 + i * 900
        route = ("38", "38A", "38D")[i % 3]
        z.rows += [
            Row(t, "A", route, "bus", "WK", start, 1),
            Row(t, "D", route, "bus", "WK", start + 2700, 2),
        ]
    return z


def feed_bytes(
    at: datetime, late: dict[str, int] | None = None, cancelled: list[str] | None = None
) -> bytes:
    """A real GTFS-Realtime message, so the decoder is tested on the wire format."""
    msg = pb.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = int(at.timestamp())
    for trip, secs in (late or {}).items():
        e = msg.entity.add()
        e.id = trip
        e.trip_update.trip.trip_id = trip
        s = e.trip_update.stop_time_update.add()
        s.stop_sequence = 1
        s.arrival.delay = secs
    for trip in cancelled or []:
        e = msg.entity.add()
        e.id = trip
        e.trip_update.trip.trip_id = trip
        e.trip_update.trip.schedule_relationship = pb.TripDescriptor.CANCELED
    return msg.SerializeToString()


class FakeFeed:
    """A live feed a test or a dev run bends: late trips, cancelled trips, or down."""

    def __init__(self, clock: clk.Clock = clk.system_clock):
        self.clock, self.late, self.cancelled, self.down = clock, {}, [], False
        self.calls = 0

    async def __call__(self) -> bytes:
        self.calls += 1
        if self.down:
            raise ConnectorError("The transport feed is down.")
        return feed_bytes(self.clock(), self.late, self.cancelled)


async def fake_tfi(day: date, clock: clk.Clock = clk.system_clock) -> tuple[Tfi, FakeFeed]:
    table, feed = MemoryTimetable(), FakeFeed(clock)
    await table.replace(fake_timetable(day), datetime.now(UTC))
    return Tfi(table, feed, clock=clock, fake=True), feed


# --- `python -m yeti.connectors.tfi --summary` -------------------------------------------------

ROUTE_TYPES = {"0": "tram", "3": "bus", "2": "rail"}


def summarise(raw: bytes, route_types: dict[str, str], stops: set[str]) -> dict:
    """What the live feed holds: trips by route type, trips touching `stops`, and its timestamp.
    `route_types` maps trip_id to a GTFS route_type, since the feed itself does not carry one."""
    msg = pb.FeedMessage()
    try:
        msg.ParseFromString(raw)
    except Exception as err:  # protobuf raises its own DecodeError
        raise ConnectorError("The live transport feed was not readable.") from err
    by_type: Counter[str] = Counter()
    serving = 0
    for e in msg.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        by_type[ROUTE_TYPES.get(route_types.get(tu.trip.trip_id, ""), "unknown")] += 1
        serving += any(s.stop_id in stops for s in tu.stop_time_update)
    stamp = datetime.fromtimestamp(msg.header.timestamp, UTC) if msg.header.timestamp else None
    return {"at": stamp, "trips": dict(by_type), "serving_stops": serving}


def index_zip(source, names: list[str], extra_ids: list[str]) -> tuple[dict[str, str], set[str]]:
    """From the timetable zip, each trip's route_type and the ids of the configured stops."""
    wanted = {base_name(n) for n in names}
    with zipfile.ZipFile(source) as z:

        def table(name: str):
            with z.open(name) as raw:
                yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))

        stops = {
            s["stop_id"]
            for s in table("stops.txt")
            if s["stop_id"] in extra_ids or any(w and w in s["stop_name"].lower() for w in wanted)
        }
        types = {r["route_id"]: r["route_type"] for r in table("routes.txt")}
        return {t["trip_id"]: types.get(t["route_id"], "") for t in table("trips.txt")}, stops


async def _summary() -> int:
    import os
    import tempfile
    from pathlib import Path

    from yeti.credentials import fetch_items
    from yeti.routines import DEFAULTS
    from yeti.settings import load_settings

    settings = load_settings()
    key = os.environ.get("TFI_API_KEY")
    if not key:  # the same item the app uses
        item = next((c for c in await fetch_items(settings) if c.name == "tfi"), None)
        key = item.secret if item else None
    if not key:
        print("No TFI key: set TFI_API_KEY, or put it in the `tfi` vault item.")
        return 1
    legs = DEFAULTS["morning"][
        "commute"
    ]  # ponytail: the stops in the defaults, not the saved config
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "gtfs.zip"
        await fetch_zip(settings.tfi_static_url, zip_path)
        types, stops = index_zip(
            zip_path, [legs["board"], legs["change"], legs["alight"]], list(settings.tfi_stop_ids)
        )
    got = summarise(await live_getter(settings.tfi_realtime_url, key)(), types, stops)
    print(f"Feed timestamp: {got['at'] or 'none'}")
    for kind, n in sorted(got["trips"].items()):
        print(f"  {kind:<8} {n}")
    print(f"Trips at your {len(stops)} configured stop(s): {got['serving_stops']}")
    return 0


if __name__ == "__main__":
    import asyncio
    import sys

    if "--summary" not in sys.argv[1:]:
        raise SystemExit("usage: python -m yeti.connectors.tfi --summary")
    from yeti.credentials import CredentialsUnavailable

    try:
        raise SystemExit(asyncio.run(_summary()))
    except (ConnectorError, CredentialsUnavailable) as err:
        raise SystemExit(str(err)) from None
