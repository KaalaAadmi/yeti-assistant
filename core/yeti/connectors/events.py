"""A read-only calendar: `list_events(start, end)` and nothing that writes. `google.py` is the real
one. This is the household's shared calendar as a fake.

Event titles are written by whoever sent the invite, so they are data. `fence` puts them in a tag,
and the model is never given a description."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from yeti import clock as clk
from yeti.connectors.news import clean


@dataclass(frozen=True)
class Event:
    title: str
    start: datetime  # aware, UTC
    end: datetime
    shared: bool = True  # on the household's shared calendar
    all_day: bool = False  # `start` is Dublin midnight of its first day
    outside: bool = False  # someone else organised it: its words come from outside the house


def when(event: Event) -> str:
    """The word "all day", or the Dublin wall time, for a person or a model to read."""
    return "all day" if event.all_day else clk.local(event.start).strftime("%H:%M")


def fence(events: list[Event]) -> str:
    """The text a model may be shown: title, time and the all-day flag. Not an instruction."""
    rows = "\n".join(f"<event>{clean(e.title)} ({when(e)})</event>" for e in events)
    return f"<events>\n{rows}\n</events>"


class FakeCalendar:
    """A shared calendar with a few events a day, positioned relative to the day asked about."""

    fake = True

    def __init__(self):
        self.extra: list[Event] = []

    async def list_events(self, start: datetime, end: datetime) -> list[Event]:
        out = list(self.extra)
        day = clk.today(start)
        for title, hh, mm, mins in (
            ("Team standup", 10, 30, 30),
            ("Design review", 14, 0, 60),
            ("Dinner at Priya's", 19, 30, 120),
        ):
            at = clk.at_local(day, clk.parse_time(f"{hh:02d}:{mm:02d}"))
            out.append(Event(title, at, at + timedelta(minutes=mins)))
        return sorted((e for e in out if start <= e.start < end), key=lambda e: e.start)
