"""The evening routines: the night-before question, and the 19:00 "was it an office day?" check.

Both are handlers for the runner, which claims `(person, routine, day)` first, so each is sent once.
The question goes to the web app as a `routine.notice` with buttons, to Discord as a direct message
(the answer goes through chat, where `plan_day` is a tool) and to push as a log line.
"""

from datetime import date, datetime, timedelta

from yeti import clock as clk
from yeti.auth import User
from yeti.day import HOME, OFF, OFFICE, events_of, notify, said_time
from yeti.office_days import is_bank_holiday, is_weekend
from yeti.voice import DEMO

AHEAD_DAYS = 14  # how far ahead bank holidays are written as days off


async def write_bank_holidays(st, user: User, today: date) -> None:
    """A bank holiday is `off`, planned and actual, unless the person already said otherwise."""
    for i in range(AHEAD_DAYS + 1):
        day = today + timedelta(days=i)
        if not is_bank_holiday(day) or is_weekend(day):
            continue
        row = await st.office.store.get(user.id, day) or {}
        if not row.get("planned"):
            await st.office.plan(user.id, day, "off")
        if not row.get("actual"):
            await st.office.record(user.id, day, "off")


async def night_checkin(st, user: User, cfg: dict, now: datetime, day: date) -> dict:
    """`day` is tomorrow. No answer by `give_up` leaves it unplanned: nothing is written, and the
    morning brief asks."""
    await write_bank_holidays(st, user, clk.today(now))
    if not await st.office.needs_answer(user.id, day):
        return {"skipped": "tomorrow is planned, off, a weekend or a bank holiday"}
    morning = (await st.routines.get(user, "morning"))["config"]
    week = await st.office.week(user.id, day, morning["weekly_target"])
    events, fake = await events_of(st, user, day)
    parts = [f"{week['done']} of {week['target']} office days done this week."]
    if events:
        first = next((e for e in events if not e.all_day), events[0])
        slot = "all day" if first.all_day else f"at {said_time(first.start)}"
        parts.append(f"Tomorrow has {first.title} {slot}.")
    parts.append(f"Office or home tomorrow, {user.called}?")
    text = " ".join(parts) + (f" {DEMO}" if fake else "")
    await notify(
        st, user, "night_checkin", text=text, day=day, buttons=[OFFICE, HOME],
        dm=f"{text} Reply office or home.",
    )  # fmt: skip
    return {"asked": day.isoformat(), "fake": fake}


async def evening_check(st, user: User, cfg: dict, now: datetime, day: date) -> dict:
    """At 19:00. In the Home zone or on the home Wi-Fi it was a home day. Otherwise ask."""
    row = await st.office.store.get(user.id, day) or {}
    if row.get("actual"):
        return {"skipped": "already known"}
    if is_weekend(day) or is_bank_holiday(day):
        return {"skipped": "not a working day"}
    seen = await st.location.store.latest(user.id)
    at_home = bool(seen and seen["zone"].lower() == "home" and seen["event"] == "arrive")
    if at_home or await st.mornings.on_home_wifi(user.id):
        await st.office.record(user.id, day, "home")
        return {"recorded": "home"}
    await notify(
        st, user, "evening_check", text=f"Office today, {user.called}?", day=day,
        buttons=[OFFICE, HOME, OFF], dm=f"Office today, {user.called}? Reply office, home or off.",
    )  # fmt: skip
    return {"asked": day.isoformat()}
