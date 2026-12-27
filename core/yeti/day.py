"""What the day routines share: where their data comes from, how a notice goes out, and a claim that
makes one thing happen once a day.

`st` is the app state (core) or the worker's namespace. Everything is read from it at call time, so
core and the worker run the same code over the same stores.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from functools import partial
from uuid import uuid4

from yeti import clock as clk
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError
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

    async def calendar(self, user):
        """Where Google is live (at home) a person's own calendar, or None if they have not
        connected it. Everywhere else only a development run has one, a fake: a real household
        never sees invented events."""
        google = getattr(self.st, "google", None)
        if google and google.configured():
            if user and (await google.status(user.id))["connected"]:
                return google.calendar(user.id)
            return None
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


async def events_of(st, user, day: date) -> tuple[list, bool]:
    """The person's events for a Dublin day, and whether they are fake. Google being down or
    needing a reconnect leaves the list empty: a day routine never fails over a calendar."""
    cal = await st.sources.calendar(user)
    if cal is None:
        return [], False
    start = clk.at_local(day, clk.parse_time("00:00"))
    try:
        found = await cal.list_events(
            start, clk.at_local(day + timedelta(days=1), clk.parse_time("00:00"))
        )
    except ConnectorError as err:
        log.info("The calendar was unavailable: %s", err)
        return [], False
    return found, bool(getattr(cal, "fake", False))


# Routine notices that can reach a phone, by the kind the person's Notices settings and the push
# lines use. The rest (leave in 10, rewake, evening check) stay web and Discord only.
PUSH_KINDS = {
    "brief": "brief",
    "night_checkin": "night_before",
    "running_late": "running_late",
}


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
        # The same choices as the web toast, as Discord buttons. `says` tells the answer's meaning.
        asked = (
            {"says": kind, "day": day.isoformat(), "options": list(buttons)} if buttons else None
        )
        if (push_kind := PUSH_KINDS.get(kind)) and st.outbox.access:
            await st.outbox.notify(
                user.id, push_kind, uuid4(), dm, buttons=asked, ttl=dm_ttl,
                action_data={"day": day.isoformat()}, queue_unlinked=True,
            )  # fmt: skip
        else:
            await st.outbox.dm(user.id, dm, dm_ttl, asked)


async def calendar_lost(st, user_id) -> None:
    """Google took the sign-in back. Tell the person once, never with a token in the words."""
    user = await st.users.by_id(user_id)
    if user is None:
        return
    text = "Google Calendar needs reconnecting. Open Settings and connect it again."
    await notify(st, user, "calendar_lost", text=text, day=clk.today(st.clock()), dm=text)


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


def said_time(moment: datetime) -> str:
    """A time inside a sentence a person reads: a notice may arrive on a phone elsewhere."""
    return f"{hhmm(moment)} Dublin"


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


async def catch_up_timetable(st, pause: float = 300) -> None:
    """With no timetable, or one over 8 days old, fetch one, once: a new box would otherwise
    estimate until Monday 04:00. A new box has no owner either, so it looks again until it can."""
    while True:
        try:
            at = await PgTimetable(st.pool).loaded_at()
            if at and st.clock() - at <= timedelta(days=8):
                return
            if await timetable_legs(st):
                break
        except Exception:  # boundary: nothing was downloaded yet, so it looks again
            log.exception("Could not tell whether to load the timetable")
        await asyncio.sleep(pause)
    try:
        log.info("Timetable loaded: %s stops kept", await load_timetable(st, st.clock()))
    except Exception:  # boundary: the worker carries on, and the Monday job tries again
        log.exception("Timetable load failed")


async def timetable_legs(st) -> dict | None:
    """The stops a timetable is cut down to. None: there is nothing to load (not live, no owner)."""
    registry = await st.sources.registry()
    if registry.mode("tfi") not in (Mode.LIVE, Mode.LIVE_READ_ONLY):
        return None
    owner = await st.users.by_role("owner")
    if owner is None:
        return None
    return (await st.routines.get(owner, "morning"))["config"]["commute"]


async def load_timetable(st, now: datetime) -> int | None:
    """Download the GTFS zip and keep what the commute needs, for the next ten days. Live only: a
    fake timetable has nothing to load. Returns the stops kept, or None when it did not run."""
    import tempfile
    from pathlib import Path

    from yeti.connectors.tfi import fetch_zip, load_zip

    legs = await timetable_legs(st)
    if legs is None:
        return None
    days = [clk.today(now) + timedelta(days=i) for i in range(10)]
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "gtfs.zip"
        await fetch_zip(st.settings.tfi_static_url, zip_path)
        loaded = await asyncio.to_thread(  # minutes of parsing: the loop keeps going
            load_zip,
            zip_path, [legs["board"], legs["change"], legs["alight"]],
            list(st.settings.tfi_stop_ids), days, legs["buses"],
        )  # fmt: skip
    await PgTimetable(st.pool).replace(loaded, now)
    return len(loaded.stops)
