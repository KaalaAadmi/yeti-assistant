"""What the day routines share: where their data comes from, how a notice goes out, and a claim that
makes one thing happen once a day.

`st` is the app state (core) or the worker's namespace. Everything is read from it at call time, so
core and the worker run the same code over the same stores.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from functools import partial

from yeti import clock as clk
from yeti.connectors import factory
from yeti.connectors.registry import Mode, build_registry
from yeti.connectors.tfi import PgTimetable, Tfi
from yeti.runner import tomorrow

log = logging.getLogger("yeti.day")

REGISTRY_SECONDS = 300  # the worker has no registry of its own, so it rebuilds one this often
OFFICE, HOME, OFF = (
    {"label": "Office", "value": "office"},
    {"label": "Home", "value": "home"},
    {"label": "Off", "value": "off"},
)


class Sources:
    """The weather, news, calendar and transport, each fake or live as the registry says."""

    def __init__(self, st):
        self.st = st
        self._registry = None
        self._built: datetime | None = None
        self._tfi: dict[date | None, Tfi] = {}

    async def registry(self):
        held = getattr(self.st, "registry", None)  # core keeps its own, refreshed with credentials
        if held is not None:
            return held
        now = self.st.clock()
        if (
            self._registry is None
            or not self._built
            or now - self._built > timedelta(seconds=REGISTRY_SECONDS)
        ):
            self._registry = await build_registry(self.st.settings, self.st.credentials)
            self._built = now
        return self._registry

    async def weather(self):
        return factory.weather(await self.registry(), self.st.settings, self.st.clock)

    async def news(self):
        return factory.news(await self.registry(), self.st.credentials)

    def calendar(self):
        """Google comes in session 2. Until then only a development run has a calendar, a fake one:
        a real household never sees invented events."""
        return factory.calendar() if self.st.settings.is_dev else None

    async def tfi(self, day: date) -> Tfi | None:
        registry = await self.registry()
        live = registry.mode("tfi") in (Mode.LIVE, Mode.LIVE_READ_ONLY)
        key = None if live else day  # the live one keeps its minute of cache across days
        if key not in self._tfi:
            table = PgTimetable(self.st.pool) if live else None
            made = await factory.tfi(
                registry, self.st.credentials, self.st.settings, table, day, self.st.clock
            )
            if made is None:
                return None
            self._tfi[key] = made
        return self._tfi[key]


async def events_of(st, day: date) -> tuple[list, bool]:
    """The calendar's events for a Dublin day, and whether they are fake."""
    cal = st.sources.calendar()
    if cal is None:
        return [], False
    start = clk.at_local(day, clk.parse_time("00:00"))
    return await cal.list_events(
        start, clk.at_local(day + timedelta(days=1), clk.parse_time("00:00"))
    ), bool(getattr(cal, "fake", False))


async def notify(
    st,
    user,
    kind: str,
    *,
    text: str,
    day: date,
    buttons: list | tuple = (),
    dm: str | None = None,
    dm_ttl: timedelta | None = None,
) -> None:
    """A `routine.notice` for the web app, a log line for push, and, when `dm` is given, a direct
    message through the outbox. Never a channel post: the text is private to the person. `dm_ttl`:
    a message that is stale after that long is dropped unsent."""
    await st.live.emit(
        [user.id],
        {
            "type": "routine.notice",
            "kind": kind,
            "day": day.isoformat(),
            "text": text,
            "buttons": list(buttons),
        },
    )
    await st.delivery.notifier.push(user.id, kind, day.isoformat())  # a log line, no text
    if dm:
        await st.outbox.dm(user.id, dm, dm_ttl)


async def once(st, user, name: str, day: date, fn: Callable[[], Awaitable[dict | None]]):
    """Do `fn` once for this person and day, however many workers ask. The claim is the unique
    `(routine, for_day)` row the routine runner uses. None: it had already happened."""
    run_id = await st.runner.runs.claim(user.id, name, day, True)
    if run_id is None:
        return None
    try:
        out = await fn() or {}
        status = "skipped" if "skipped" in out else "ok"
    except Exception as err:  # boundary: one person's failure never stops the others
        log.exception("%s failed for %s", name, user.display_name)
        out, status = {"error": type(err).__name__}, "error"
    await st.runner.runs.finish(run_id, status, out)
    return out


def hhmm(moment: datetime) -> str:
    return f"{clk.local(moment):%H:%M}"


def install(st) -> None:
    """Register what runs on the clock. Called by `main.build_daily`, which the worker calls too."""
    from yeti import brief, night

    st.sources = Sources(st)
    st.runner.register(
        "night_checkin", partial(night.night_checkin, st), for_day=tomorrow, at_key="at"
    )
    st.runner.register("evening_check", partial(night.evening_check, st), at_key="at")
    st.runner.register("morning", partial(brief.morning_brief, st))
    st.mornings.on_up = partial(brief.on_up, st)


async def load_timetable(st, now: datetime) -> int | None:
    """Download the GTFS zip and keep what the commute needs, for the next ten days. Live only: a
    fake timetable has nothing to load. Returns the stops kept, or None when it did not run."""
    import tempfile
    from pathlib import Path

    from yeti.connectors.tfi import fetch_zip, load_zip

    registry = await st.sources.registry()
    if registry.mode("tfi") not in (Mode.LIVE, Mode.LIVE_READ_ONLY):
        return None
    owner = await st.users.by_role("owner")
    if owner is None:
        return None
    legs = (await st.routines.get(owner, "morning"))["config"]["commute"]
    days = [clk.today(now) + timedelta(days=i) for i in range(10)]
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "gtfs.zip"
        await fetch_zip(st.settings.tfi_static_url, zip_path)
        loaded = load_zip(
            zip_path, [legs["board"], legs["change"], legs["alight"]],
            list(st.settings.tfi_stop_ids), days, legs["buses"],
        )  # fmt: skip
    await PgTimetable(st.pool).replace(loaded, now)
    return len(loaded.stops)
