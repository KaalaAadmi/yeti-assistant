"""Leave-by and the morning nudges that depend on it. Run every two minutes by the worker.

On an office day it recomputes leave-by. Inside the window (90 minutes before leave-by until the
target arrival) it may send, each once a day: a reminder ten minutes before leave-by and at it, a
nudge to wake if the person is not up, and a "running late" question. Each is claimed with the same
unique `(routine, day)` row the runner uses, so two workers or a restart send it once. The live
transport feed is read only inside the window.
"""

import json
from datetime import date, datetime, timedelta
from uuid import UUID

from yeti import clock as clk
from yeti.auth import User
from yeti.commute import arrive_if_leaving
from yeti.commute import plan as make_plan
from yeti.day import events_of, hhmm, notify, once, said_time
from yeti.voice import DEMO

WINDOW = timedelta(minutes=90)
STALE = timedelta(minutes=10)  # a leave reminder sent by DM is dropped unsent after this long
HELD_SECONDS = 20 * 3600
LATE_SECONDS = 600  # the tick runs every two minutes, so a card nobody renews expires
BUTTONS_LATE = [{"label": "Go in", "value": "office"}, {"label": "Work from home", "value": "home"}]


def leg_of(mode: str, r) -> dict:
    return {"mode": mode, "route": r.route, "board": hhmm(r.board), "alight": hhmm(r.alight),
            "live": r.live}  # fmt: skip


def legs_of(plan) -> list[dict]:
    return [leg_of(m, r) for m, r in (("luas", plan.luas), ("bus", plan.bus)) if r]


async def held_card(st, user_id: UUID, day: date) -> tuple[dict | None, dict | None]:
    """The tick's latest legs ({legs, fake}) and running-late state, for Today. A late state the
    person has
    answered is left out."""
    legs = await st.wake.held.get(f"legs:{user_id}:{day}")
    late = await st.wake.held.get(f"late:{user_id}:{day}")
    if await st.wake.held.get(f"late_ok:{user_id}:{day}"):
        late = None
    return (json.loads(legs) if legs else None, json.loads(late) if late else None)


async def answered_late(st, user_id: UUID, day: date) -> None:
    """The person chose while the running-late card was up: it does not come back today."""
    if await st.wake.held.get(f"late:{user_id}:{day}"):
        await st.wake.held.set(f"late_ok:{user_id}:{day}", "1", HELD_SECONDS)


async def rides(st, cfg: dict, day: date, *, live: bool):
    """Luas rides, bus rides and whether any are fake. Empty when the timetable is unavailable."""
    tfi = await st.sources.tfi(day)
    if tfi is None:
        return [], [], False
    luas, bus, _ = await tfi.rides(day, cfg["commute"], live=live)
    return luas, bus, tfi.fake


async def plan_for(st, cfg: dict, day: date, now: datetime):
    """Leave-by for a day: from the timetable, and from the live feed once it is the morning of the
    trip. Returns the plan, the rides and whether any of it is fake."""
    target = clk.at_local(day, clk.parse_time(cfg["target_arrival"]))
    luas, bus, fake = await rides(st, cfg, day, live=False)
    plan = make_plan(target, bus, luas, cfg["commute"], cfg["buffer_minutes"])
    if plan.leave_by - WINDOW <= now <= target:
        luas, bus, fake = await rides(st, cfg, day, live=True)
        plan = make_plan(target, bus, luas, cfg["commute"], cfg["buffer_minutes"])
    return plan, luas, bus, fake


async def leave_answer(st, user: User, day: date) -> str:
    """The chat answer to "when should I leave?". Says how far to trust it."""
    cfg = (await st.routines.get(user, "morning"))["config"]
    plan, _, _, fake = await plan_for(st, cfg, day, st.clock())
    text = f"Leave by {said_time(plan.leave_by)} on {day:%A %d %B}."
    return " ".join(x for x in (text, plan.label, DEMO if fake else "") if x)


async def at_home(st, user: User, now: datetime) -> bool:
    """Leaving from home today. The Home zone decides first, the home Wi-Fi second. A phone that
    has never reported either counts as home, so it never silences a reminder."""
    seen = await st.location.store.latest(user.id)
    if seen:
        return seen["zone"].lower() == "home" and seen["event"] == "arrive"
    wifi = await st.mornings.wifi_known(user.id)
    return wifi is None or wifi


def ready_at(state, now: datetime, get_ready_minutes: int) -> datetime:
    """When the person could be out of the door. Up: the wake time plus the get-ready minutes. Not
    up yet: now plus the get-ready minutes (an hour from now if still in bed)."""
    base = state.up_at if state.state == "up" and state.up_at else now
    return max(base + timedelta(minutes=get_ready_minutes), now)


async def leave_tick(st, user: User, now: datetime) -> dict:
    day = clk.today(now)
    cfg = (await st.routines.get(user, "morning"))["config"]
    if await st.office.planned(user.id, day) != "office":
        return {"skipped": "not an office day"}
    if ((await st.office.store.get(user.id, day)) or {}).get("actual") == "office":
        return {"skipped": "already there"}
    target = clk.at_local(day, clk.parse_time(cfg["target_arrival"]))
    plan, luas, bus, fake = await plan_for(st, cfg, day, now)
    await st.wake.held.set(f"leave_by:{user.id}:{day}", plan.leave_by.isoformat(), HELD_SECONDS)
    await st.wake.held.set(
        f"legs:{user.id}:{day}", json.dumps({"legs": legs_of(plan), "fake": fake}), HELD_SECONDS
    )
    out = {"leave_by": plan.leave_by.isoformat(), "sent": []}
    late_key = f"late:{user.id}:{day}"
    if not (plan.leave_by - WINDOW <= now <= target and await at_home(st, user, now)):
        await st.wake.held.set(late_key, "", LATE_SECONDS)
        return out
    tail = (f" {plan.label}" if plan.label else "") + (f" {DEMO}" if fake else "")

    async def send(name: str, text: str, buttons=(), *, dm_ttl: timedelta | None = None) -> None:
        async def go():
            full = text + tail
            await notify(
                st, user, name, text=full, day=day, buttons=buttons,
                dm=full if dm_ttl else None, dm_ttl=dm_ttl,
            )  # fmt: skip
            return {"sent": name}

        if await once(st, user, name, day, go) is not None:
            out["sent"].append(name)

    leave = plan.leave_by
    if leave - timedelta(minutes=10) <= now < leave:
        await send("leave_in_10", f"Leave in 10 minutes, at {said_time(leave)}.", dm_ttl=STALE)
    if leave <= now < leave + timedelta(minutes=5):
        await send("leave_now", f"Time to leave, {user.called}.", dm_ttl=STALE)
    state = await st.mornings.state_of(user.id, now)
    if (
        state.state != "up"
        and leave - timedelta(minutes=cfg["rewake_before_leave_by_minutes"]) <= now < leave
    ):
        await st.mornings.rewake_due(user, now)
        await send("rewake", f"You are not up yet, {user.called}. Leave-by is {said_time(leave)}.")
    ready = ready_at(state, now, cfg["get_ready_minutes"])
    got = arrive_if_leaving(ready, bus, luas, cfg["commute"])
    arrive = got.arrive if got else ready + timedelta(minutes=cfg["commute"]["typical_minutes"])
    state_of_late = None
    if arrive and arrive > target:
        events = [e for e in (await events_of(st, user, day))[0] if not e.all_day]
        ask = (
            f"Go in and join the {said_time(events[0].start)} from the bus, or work from home?"
            if events
            else "You will be late in. Go in anyway, or work from home?"
        )
        state_of_late = {
            "text": ask, "arrive": hhmm(arrive), "choices": BUTTONS_LATE,
            "next": leg_of("bus", got.bus) if got and got.bus else None,
        }  # fmt: skip
    # one write, after it is known: a read or a tap in between still finds the card
    held = json.dumps(state_of_late) if state_of_late else ""
    await st.wake.held.set(late_key, held, LATE_SECONDS)
    if state_of_late:
        await send("running_late", ask, BUTTONS_LATE, dm_ttl=STALE)
    return out
