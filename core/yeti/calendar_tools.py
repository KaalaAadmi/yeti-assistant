"""The chat tool for the calendar: `calendar_events`. `chat.py` only calls `register`.

It is the asker's own calendar and it only reads. What the model is given is the title, the time
and the all-day flag, fenced like a headline, and never a description. A turn that read an invite
someone else sent counts as having read outside text, so what follows it cannot act without an
approval.
"""

from datetime import timedelta

from pydantic_ai import Agent

from yeti import clock as clk
from yeti.connectors.base import ConnectorError, ToolResult
from yeti.connectors.events import fence
from yeti.daily import Through
from yeti.office_tools import day_of
from yeti.policy import Call


async def events_on(daily, user, day) -> ToolResult:
    cal = await daily.calendar(user)
    if cal is None:
        return ToolResult("Your calendar isn't connected. Connect Google in Settings.", False)
    start = clk.at_local(day, clk.parse_time("00:00"))
    try:
        found = await cal.list_events(
            start, clk.at_local(day + timedelta(days=1), clk.parse_time("00:00"))
        )
    except ConnectorError as err:
        return ToolResult(str(err), False)
    if not found:
        return ToolResult(f"Nothing in your calendar on {day:%A %d %B}.", bool(cal.fake))
    return ToolResult(
        f"Your calendar on {day:%A %d %B}:\n{fence(found)}",
        bool(cal.fake),
        outside=any(e.outside for e in found),
    )


def register(agent: Agent, daily, user, through: Through, clock) -> None:
    @agent.tool_plain(
        name="calendar_events",
        description=(
            "The asker's own calendar events for a day, ticked calendars only. `when` is today, "
            "tomorrow or a date like 2026-03-30. Reads only."
        ),
    )
    async def calendar_events(when: str = "today") -> str:
        day = day_of(when, clk.today(clock()))
        return await through(
            Call("calendar", "GetEvents", {"when": when}), lambda: events_on(daily, user, day)
        )
