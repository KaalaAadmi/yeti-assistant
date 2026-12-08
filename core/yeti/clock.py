"""One clock for routines, and the house's time zone.

A routine never reads the wall clock. It is given `now`, so a test can run "the morning" at any
moment and across both daylight-saving changes. `Clock` is the same shape `Reminders` already takes.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DUBLIN = ZoneInfo("Europe/Dublin")

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    return datetime.now(UTC)


class FixedClock:
    """A clock a test moves by hand."""

    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += timedelta(**kw)


def local(moment: datetime) -> datetime:
    """The moment on Dublin's wall clock, timezone-aware."""
    return moment.astimezone(DUBLIN)


def today(now: datetime) -> date:
    return local(now).date()


def at_local(day: date, at: time) -> datetime:
    """A Dublin wall time as a UTC moment. An ambiguous autumn time is the first one. A time the
    spring change skips lands an hour later, as in `reminders.utc`."""
    return datetime.combine(day, at).replace(tzinfo=DUBLIN).astimezone(UTC)


def parse_time(text: str) -> time:
    hours, minutes = text.split(":")
    return time(int(hours), int(minutes))


def week_of(day: date) -> tuple[date, date]:
    """Monday and the Sunday after it."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)
