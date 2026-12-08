"""A read-only calendar: `list_events(start, end)` and nothing that writes. Google comes in
session 2. This is the household's shared calendar as a fake."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from yeti import clock as clk


@dataclass(frozen=True)
class Event:
    title: str
    start: datetime  # aware, UTC
    end: datetime
    shared: bool = True  # on the household's shared calendar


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
