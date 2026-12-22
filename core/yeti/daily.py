"""The chat tools for reminders, timers and lists. `chat.py` only calls `register`.

Every tool goes through the gate like the others. A reminder or a list is private to its person, so
on a shared channel (`quiet`) the tools count things and never read their words out.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime

from pydantic_ai import Agent

from yeti.auth import User
from yeti.closing import BODY
from yeti.connectors.base import Refused, ToolResult
from yeti.lists import Lists
from yeti.policy import Call
from yeti.reminders import HOUSE, Reminder, Reminders
from yeti.timers import TimerStore, new_timer

Through = Callable[[Call, Callable[[], Awaitable[ToolResult]]], Awaitable[str]]
IN_APP = "The details are in the app."


@dataclass(frozen=True)
class Daily:
    reminders: Reminders
    timers: TimerStore
    lists: Lists
    office: object = None  # `OfficeDays`, for the office-day tools
    routines: object = None  # `Routines`
    leave: object = None  # async `(user, day) -> str`: when to leave home for the office
    calendar: object = None  # async `(user) -> calendar or None`: the asker's own events


def when_of(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.strip())
    except ValueError:
        raise Refused("I couldn't read that time. Say it as a date and time.") from None


def _when(r: Reminder) -> str:
    if r.zone:
        return f"when you {r.zone_event} {r.zone}"
    return f"{r.due_at.astimezone(HOUSE):%a %d %b %H:%M}" if r.due_at else ""


def _line(r: Reminder) -> str:
    who = " (for the house)" if r.owner_id is None else ""
    waiting = " (waiting to be accepted)" if r.status == "pending_accept" else ""
    return f"{r.text}, {_when(r)}{who}{waiting}"


async def set_reminder(daily: Daily, user: User, text: str, args: dict, quiet: bool) -> ToolResult:
    list_id = None
    if args.get("list"):
        found = await daily.lists._find(user, args["list"])  # noqa: SLF001
        if found is None:
            raise Refused(f"I can't find a list called {args['list']}.")
        list_id = found.id
    r = await daily.reminders.create(
        user,
        text,
        at=when_of(args.get("when")),
        repeat=args.get("repeat"),
        zone=args.get("place"),
        event=args.get("event"),
        person=args.get("person"),
        list_id=list_id,
    )
    said = "a reminder" if quiet else f"“{r.text}”"
    if r.status == "pending_accept":
        return ToolResult(
            f"I've asked them to accept {said}. It won't go off until they do.", False
        )
    return ToolResult(f"Set {said}, {_when(r)}.", False)


async def read_reminders(daily: Daily, user: User, quiet: bool) -> ToolResult:
    mine = [
        r
        for r in await daily.reminders.for_user(user)
        if r.status in ("scheduled", "pending_accept")
    ]
    if not mine:
        return ToolResult("You have no reminders waiting.", False)
    if quiet:
        return ToolResult(f"You have {len(mine)} reminders. {IN_APP}", False)
    return ToolResult("; ".join(_line(r) for r in mine) + ".", False)


async def sized(result: Awaitable[ToolResult]) -> ToolResult:
    """A size read back ("jeans W32") keeps the turn on `yeti-private`, as one typed does."""
    got = await result
    return replace(got, private=got.private or bool(BODY.search(got.text)))


def register(
    agent: Agent, daily: Daily, user: User, through: Through, clock: Callable[[], datetime], *,
    quiet: bool, reminders: bool, lists: bool,
) -> None:  # fmt: skip
    if reminders:

        @agent.tool_plain(
            name="set_reminder",
            description=(
                "Set a reminder. For a time give `when` as an ISO date and time in Dublin time, "
                "for example 2026-03-01T09:00. Add `repeat` as an RRULE body for a repeat, for "
                "example FREQ=WEEKLY;BYDAY=SU. For a place give `place` (a zone such as Home) and "
                "`event` as arrive or leave, and no `when`. `list` makes it a shopping reminder: "
                "it only goes off when that list has open items. `person` is another person's name "
                "or `house`; for another person it waits until they accept. Leave it out for the "
                "asker."
            ),
        )
        async def reminder(
            text: str,
            when: str | None = None,
            repeat: str | None = None,
            place: str | None = None,
            event: str | None = None,
            person: str | None = None,
            list: str | None = None,  # noqa: A002
        ) -> str:
            args = dict(
                when=when, repeat=repeat, place=place, event=event, person=person, list=list
            )
            # The whole request, so an approval after a web read can replay it as it was said.
            full = {"kind": "place" if place else "time", "text": text, **args}
            call = Call("reminders", "SetReminder", {**full, "user_id": str(user.id)})
            return await through(call, lambda: set_reminder(daily, user, text, args, quiet))

        @agent.tool_plain(
            name="list_reminders", description="The asker's reminders that are waiting."
        )
        async def list_reminders() -> str:
            return await through(
                Call("reminders", "GetReminders"), lambda: sized(read_reminders(daily, user, quiet))
            )

        @agent.tool_plain(
            name="cancel_reminder", description="Cancel one reminder. `words` are in its text."
        )
        async def cancel_reminder(words: str) -> str:
            async def run() -> ToolResult:
                r = await daily.reminders.cancel(user, (await daily.reminders.find(user, words)).id)
                return ToolResult(
                    "Cancelled that reminder." if quiet else f"Cancelled “{r.text}”.", False
                )

            return await through(Call("reminders", "CancelReminder"), run)

        @agent.tool_plain(
            name="snooze_reminder",
            description="Snooze a reminder by words from its text. Ten minutes unless told.",
        )
        async def snooze_reminder(words: str, minutes: int | None = None) -> str:
            async def run() -> ToolResult:
                found = await daily.reminders.find(user, words)
                r = await daily.reminders.snooze(user, found.id, minutes)
                return ToolResult(f"Snoozed until {r.due_at.astimezone(HOUSE):%H:%M}.", False)

            return await through(Call("reminders", "SnoozeReminder"), run)

        @agent.tool_plain(
            name="start_timer", description="Start a countdown timer. `minutes` may be a fraction."
        )
        async def start_timer(minutes: float, label: str = "Timer") -> str:
            async def run() -> ToolResult:
                if user.id is None or not 0 < minutes <= 24 * 60:
                    raise Refused("A timer can run for up to a day.")
                t = new_timer(user.id, label, clock(), round(minutes * 60))
                await daily.timers.add(t)
                shown = f"{minutes:g} minute" + ("" if minutes == 1 else "s")
                return ToolResult(f"Timer set for {shown}.", False)

            return await through(Call("reminders", "StartTimer"), run)

        @agent.tool_plain(name="cancel_timer", description="Cancel the asker's timer by its label.")
        async def cancel_timer(label: str = "Timer") -> str:
            async def run() -> ToolResult:
                wanted = label.strip().lower()
                mine = [t for t in await daily.timers.of(user.id) if wanted in t.label.lower()]
                if len(mine) != 1:
                    raise Refused("I can't tell which timer you mean.")
                await daily.timers.cancel(user.id, mine[0].id)
                return ToolResult("Cancelled the timer.", False)

            return await through(Call("reminders", "CancelTimer"), run)

    if lists:
        _list_tools(agent, daily, user, through, quiet)


def _list_tools(agent: Agent, daily: Daily, user: User, through: Through, quiet: bool) -> None:
    ls = daily.lists

    @agent.tool_plain(
        name="add_item",
        description=(
            "Add one item to a list. `list` defaults to the house's Shopping list. A list that "
            "doesn't exist yet is made, shared with the house unless `personal` is true."
        ),
    )
    async def add_item(text: str, list: str | None = None, personal: bool = False) -> str:  # noqa: A002
        full = {"text": text, "list": list, "personal": personal, "user_id": str(user.id)}
        call = Call("lists", "AddItem", full)
        return await through(call, lambda: ls.add_item(user, text, list, personal))

    @agent.tool_plain(name="list_items", description="Read what is still open on a list.")
    async def list_items(list: str | None = None) -> str:  # noqa: A002
        call = Call("lists", "GetItems")
        return await through(call, lambda: sized(ls.read(user, list, quiet=quiet)))

    @agent.tool_plain(name="mark_done", description="Tick an item off a list. `words` are in it.")
    async def mark_done(words: str, list: str | None = None) -> str:  # noqa: A002
        return await through(Call("lists", "MarkDone"), lambda: ls.mark_done(user, words, list))

    @agent.tool_plain(
        name="remove_item",
        description="Remove an item from a list. On the house's list this needs an approval.",
    )
    async def remove_item(words: str, list: str | None = None) -> str:  # noqa: A002
        return await through(Call("lists", "RemoveItem"), lambda: ls.remove_item(user, words, list))

    @agent.tool_plain(
        name="delete_list",
        description="Delete a whole list. On the house's list this needs an approval.",
    )
    async def delete_list(list: str) -> str:  # noqa: A002
        return await through(Call("lists", "DeleteList"), lambda: ls.delete_list(user, list))
