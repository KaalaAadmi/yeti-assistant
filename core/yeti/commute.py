"""The leave-by time. Pure: it is given the rides and returns a plan, and does no I/O.

Worked backwards from the time you want to be at the office. The latest bus that gets you there is
found first. The latest Luas that reaches the change stop in time for that bus (with the walk
between) follows. Leave-by is that Luas's departure, less the walk to the Luas and the buffer. A
late Luas that no longer reaches the change stop in time drops out, so the plan moves to the train
before it.
An earlier bus is never tried: any Luas that connects to it connects to the later bus too.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Ride:
    trip: str
    route: str
    board: datetime  # leaves the first stop, aware
    alight: datetime  # reaches the last stop
    live: bool = False  # the times include a live update


@dataclass(frozen=True)
class Plan:
    leave_by: datetime
    luas: Ride | None
    bus: Ride | None
    arrive: datetime | None  # reaches the office
    source: str  # "live", "timetable" or "estimated"
    note: str = ""

    @property
    def label(self) -> str:
        """What the answer adds to say how far to trust it."""
        return {"timetable": "(timetable, not live)", "estimated": "(estimated)"}.get(
            self.source, ""
        )


def minutes(n: int) -> timedelta:
    return timedelta(minutes=n)


def plan(target: datetime, buses: list[Ride], luas: list[Ride], legs: dict, buffer: int) -> Plan:
    """The latest departure that still reaches the office by `target`. `legs` is the commute config
    (walk_home_to_luas, walk_luas_to_bus, walk_bus_to_office, typical_minutes)."""
    to_luas, to_bus, to_office = (
        minutes(legs["walk_home_to_luas"]),
        minutes(legs["walk_luas_to_bus"]),
        minutes(legs["walk_bus_to_office"]),
    )
    usable = sorted(
        (b for b in buses if b.alight + to_office <= target), key=lambda b: b.board, reverse=True
    )
    for bus in usable:
        link = [t for t in luas if t.alight + to_bus <= bus.board]
        if not link:
            continue
        train = max(link, key=lambda t: t.board)
        note = "" if train.live or not bus.live else "The Luas times are from the timetable."
        return Plan(
            leave_by=train.board - to_luas - minutes(buffer),
            luas=train,
            bus=bus,
            arrive=bus.alight + to_office,
            source="live" if bus.live or train.live else "timetable",
            note=note,
        )
    typical = minutes(legs["typical_minutes"])
    return Plan(target - typical - minutes(buffer), None, None, target, "estimated")


def arrive_if_leaving(
    leave: datetime, buses: list[Ride], luas: list[Ride], legs: dict
) -> Plan | None:
    """If you walk out at `leave`, when do you get to the office? None: nothing connects today."""
    to_luas, to_bus, to_office = (
        minutes(legs["walk_home_to_luas"]),
        minutes(legs["walk_luas_to_bus"]),
        minutes(legs["walk_bus_to_office"]),
    )
    for train in sorted((t for t in luas if t.board >= leave + to_luas), key=lambda t: t.board):
        ahead = [b for b in buses if b.board >= train.alight + to_bus]
        if ahead:
            bus = min(ahead, key=lambda b: b.alight)
            source = "live" if bus.live or train.live else "timetable"
            return Plan(leave, train, bus, bus.alight + to_office, source)
    return None
