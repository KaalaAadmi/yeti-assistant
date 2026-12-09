"""The chat tools for office days: `plan_day` and `office_week`. `chat.py` only calls `register`.

They are the asker's own. A name that is not the asker's is refused with the policy's own words, so
Marco asking about Arnav's office days gets "You don't have access to that."
"""

from datetime import date, timedelta

from pydantic_ai import Agent

from yeti import clock as clk
from yeti import policy
from yeti.auth import User
from yeti.connectors.base import Refused, ToolResult
from yeti.daily import Through
from yeti.office_days import KINDS, Bad
from yeti.policy import Call


def own_only(user: User, person: str | None) -> None:
    if person and person.strip().lower() not in (user.display_name.lower(), user.called.lower()):
        raise Refused(policy.NOT_ALLOWED)


def day_of(text: str | None, today: date) -> date:
    words = (text or "today").strip().lower()
    if words in ("today", "tonight"):
        return today
    if words == "tomorrow":
        return today + timedelta(days=1)
    try:
        return date.fromisoformat(words)
    except ValueError:
        raise Refused(
            "I couldn't read that date. Say today, tomorrow or a date like 2026-03-30."
        ) from None


async def plan_day(office, user: User, when: date, kind: str, person: str | None) -> ToolResult:
    own_only(user, person)
    try:
        await office.plan(user.id, when, kind)
    except Bad as err:
        raise Refused(str(err)) from err
    return ToolResult(
        f"Noted: {when:%A %d %B} is {'an office day' if kind == 'office' else kind}.", False
    )


async def office_week(office, routines, user: User, when: date, person: str | None) -> ToolResult:
    own_only(user, person)
    target = (await routines.get(user, "morning"))["config"]["weekly_target"]
    week = await office.week(user.id, when, target)
    ahead = sum(1 for d in week["days"] if d["planned"] == "office" and d["actual"] != "office")
    return ToolResult(
        f"{week['done']} of {week['target']} office days done this week, {ahead} more planned.",
        False,
    )


def register(agent: Agent, daily, user: User, through: Through, clock) -> None:
    office, routines = daily.office, daily.routines

    @agent.tool_plain(
        name="plan_day",
        description=(
            "Say whether a day is an office day, a home day or a day off, for the asker only. "
            "`when` is today, tomorrow or a date like 2026-03-30. `kind` is office, home or off."
        ),
    )
    async def plan(kind: str, when: str = "tomorrow", person: str | None = None) -> str:
        if kind not in KINDS:
            return "A day is office, home or off."
        today = clk.today(clock())
        # `today` is kept so "tomorrow" means the same day when an approval replays it later.
        call = Call(
            "office",
            "PlanDay",
            {
                "kind": kind,
                "person": person or "",
                "when": when,
                "today": today.isoformat(),
                "user_id": str(user.id),
            },
        )
        return await through(
            call, lambda: plan_day(office, user, day_of(when, today), kind, person)
        )

    if daily.leave:

        @agent.tool_plain(
            name="leave_by",
            description=(
                "When the asker should leave home to reach the office on time. `when` is today, "
                "tomorrow or a date like 2026-03-30."
            ),
        )
        async def leave(when: str = "today") -> str:
            day = day_of(when, clk.today(clock()))

            async def run() -> ToolResult:
                return ToolResult(await daily.leave(user, day), False)

            return await through(Call("office", "GetLeaveBy", {}), run)

    @agent.tool_plain(
        name="office_week",
        description="How many office days the asker has done this week, and how many are planned.",
    )
    async def week(person: str | None = None) -> str:
        call = Call("office", "GetOfficeWeek", {"person": person or ""})
        today = clk.today(clock())
        return await through(call, lambda: office_week(office, routines, user, today, person))
