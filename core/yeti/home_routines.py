"""Home routines: lights, switches and scenes on a trigger, saved only with the right person's
device and run as their owner, under the same privacy and role checks as a tap on the Home screen.
Nothing else can be a step, so no routine can reach a lock, a garage or an alarm."""

import json
import logging
import math
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from yeti import clock as clk
from yeti import policy
from yeti.approvals import APPROVAL_MINUTES
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, ToolResult
from yeti.connectors.home_assistant import COLOURS, LIGHT_RANGES
from yeti.connectors.registry import build_registry
from yeti.home import HomeService

log = logging.getLogger("yeti.home_routines")

LATE = timedelta(minutes=2)  # later than this, an occurrence is recorded as skipped
AREA = "house_routines"
WAIT_MINUTES = 24 * 60  # someone else must sign: nothing changes until the routine runs (Q55)
NOT_YOURS = "You can't set that routine."
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Trigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["time", "sun", "zone", "wake", "leave_by", "calendar"]
    at: str | None = Field(None, pattern=HHMM)  # time
    event: Literal["sunrise", "sunset", "arrive", "leave"] | None = None  # sun, zone
    zone: str | None = Field(None, min_length=1, max_length=60)  # zone
    offset_minutes: StrictInt = Field(0, ge=-180, le=180)  # sun
    minutes_before: StrictInt = Field(0, ge=0, le=180)  # leave_by, calendar
    title: str | None = Field(None, min_length=1, max_length=80)  # calendar: words in the title

    @model_validator(mode="after")
    def complete(self):
        if self.type == "time" and not self.at:
            raise ValueError("A time trigger needs a time.")
        if self.type == "sun" and self.event not in ("sunrise", "sunset"):
            raise ValueError("A sun trigger is at sunrise or sunset.")
        if self.type == "zone" and (self.event not in ("arrive", "leave") or not self.zone):
            raise ValueError("A zone trigger needs a zone, and arrive or leave.")
        return self


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device: str = Field(min_length=1, max_length=80)
    action: Literal["on", "off", "set"]
    brightness: StrictInt | None = Field(None, ge=1, le=100)
    color: str | None = None
    temperature: StrictInt | None = Field(
        None, ge=LIGHT_RANGES["temperature"][0], le=LIGHT_RANGES["temperature"][1]
    )
    at: str | None = Field(None, pattern=HHMM)  # a later time on the same run
    over_minutes: StrictInt | None = Field(None, ge=1, le=60)  # fade to the brightness

    @model_validator(mode="after")
    def sensible(self):
        look = (self.brightness, self.color, self.temperature)
        if self.action == "set" and all(v is None for v in look):
            raise ValueError("Say what to set the light to.")
        if self.action != "set" and any(v is not None for v in look):
            raise ValueError("Only 'set' takes brightness, colour or temperature.")
        if self.color is not None and (self.color not in COLOURS or self.temperature is not None):
            raise ValueError("One colour from the list, or a white temperature.")
        if self.over_minutes is not None and self.brightness is None:
            raise ValueError("A fade needs a brightness to reach.")
        return self


class RoutineDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    trigger: Trigger
    days: Literal["every"] | list[StrictInt] = "every"  # 0 is Monday
    steps: list[Step] = Field(min_length=1, max_length=10)
    only_if_home: bool = False

    @model_validator(mode="after")
    def real_days(self):
        if self.days != "every" and (not self.days or not set(self.days) <= set(range(7))):
            raise ValueError("Days are 0 (Monday) to 6.")
        return self


@dataclass(frozen=True)
class Routine:
    id: UUID
    user_id: UUID
    definition: dict
    scope: str
    approver_id: UUID
    enabled: bool
    since: datetime
    category: str = "own"


@dataclass(frozen=True)
class Run:
    routine_id: UUID
    key: str
    step: int
    due_at: datetime
    fade: dict | None = None


def describe(d: RoutineDef) -> str:
    """The whole routine in words. It is what the approver reads, so nothing is left out."""
    t = d.trigger
    match t.type:
        case "time":
            when = f"at {t.at} Dublin"
        case "sun":
            offset = f" {t.offset_minutes:+d} min" if t.offset_minutes else ""
            when = f"at {t.event}{offset}"
        case "zone":
            when = f"when you {t.event} {t.zone}"
        case "wake":
            when = "when you're up"
        case "leave_by":
            when = f"{t.minutes_before} min before leave-by"
        case _:
            about = f" with “{t.title}” in it" if t.title else ""
            when = f"{t.minutes_before} min before a calendar event{about}"
    days = "every day" if d.days == "every" else ", ".join(DAY_NAMES[i] for i in sorted(d.days))
    steps = []
    for s in d.steps:
        if s.action == "set":
            look = [
                f"{s.brightness}%" if s.brightness is not None else None,
                s.color,
                f"{s.temperature} K" if s.temperature is not None else None,
            ]
            what = f"{s.device} to {', '.join(v for v in look if v)}"
            if s.over_minutes:
                what += f" over {s.over_minutes} min"
        else:
            what = f"{s.device} {s.action}"
        steps.append(what + (f" at {s.at} Dublin" if s.at else ""))
    only = ". Only if you're home" if d.only_if_home else ""
    return f"“{d.name}”, {days} {when}: {'; '.join(steps)}{only}."


def sun_time(day: date, event: str, lat: float, lon: float) -> datetime:
    """Sunrise or sunset to within a couple of minutes (the standard sunrise equation)."""
    j = (day - date(2000, 1, 1)).days + 0.0008 - lon / 360
    m = math.radians((357.5291 + 0.98560028 * j) % 360)
    c = 1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m)
    ecl = math.radians((math.degrees(m) + c + 180 + 102.9372) % 360)
    transit = j + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * ecl)
    decl = math.asin(math.sin(ecl) * math.sin(math.radians(23.44)))
    phi = math.radians(lat)
    cos_w = (math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(decl)) / (
        math.cos(phi) * math.cos(decl)
    )
    half = math.degrees(math.acos(max(-1.0, min(1.0, cos_w)))) / 360
    days = transit + (half if event == "sunset" else -half)
    return datetime(2000, 1, 1, 12, tzinfo=UTC) + timedelta(days=days)


class HomeRoutines:
    def __init__(self, st, store):
        self.st, self.store = st, store

    # --- the house, as it is now ---------------------------------------------------------

    async def _home(self):
        st = self.st
        registry = getattr(st, "registry", None) or await build_registry(
            st.settings, st.credentials
        )
        home = factory.home_assistant(
            registry,
            st.credentials,
            st.settings.fake_tool_delay_ms,
            room_store=st.rooms,
            house=getattr(st, "fake_house", None),
        )
        if home is None:
            raise ConnectorError("Home Assistant isn't connected.")
        return home

    async def check(self, user, d: RoutineDef):
        """Who must approve this routine for this person, as things are now. Raises Refused if a
        step names anything they may not control. Returns (scope, approver, category, devices)."""
        if not policy.may_use(user.role, "routines"):
            raise Refused(NOT_YOURS)
        home = await self._home()
        entities = await home.live_context()
        rooms = {r.ha_area_id: r for r in await self.st.rooms.list_rooms()}
        devices, people = [], set()
        for step in d.steps:
            found = [e for e in entities if e.name.lower() == step.device.lower()]
            if len(found) != 1 or found[0].domain not in ("light", "switch", "scene"):
                raise Refused(f"A routine can't use “{step.device}”.")
            e = found[0]
            if not await home.may_control(user, e):
                raise Refused("You don't have access to that.")
            if step.action == "set" and e.domain != "light":
                raise Refused("Only lights can be set.")
            if e.domain == "scene" and step.action != "on":
                raise Refused("A scene can only be run.")
            devices.append(e)
            room = rooms.get(e.area) if e.domain != "scene" else None
            people.add(room.private_to if room else None)
        owner = await self.st.users.by_role("owner")
        if people == {user.id}:
            return "own", user, "own", devices
        others = people - {None, user.id}
        if others:
            if len(people) > 1:
                raise Refused("Someone's private room needs its own routine.")
            approver = await self.st.users.by_id(others.pop())
            if approver is None:
                raise Refused(NOT_YOURS)
            category = "arnav" if approver.role == "owner" else "own"
            return "house", approver, category, devices
        if owner is None:
            raise Refused("There is nobody who can approve that.")
        return "house", owner, "shared_house", devices

    # --- saving --------------------------------------------------------------------------

    async def mine(self, user, routine_id: UUID) -> Routine | None:
        r = await self.store.get(routine_id)
        return r if r and r.user_id == user.id else None

    async def waiting(self, user) -> list:
        """This person's proposals that nobody has signed yet."""
        return await self.st.access.asked_by(user.id, "routines", self.st.approvals.now())

    async def known(self, user, routine_id: UUID) -> bool:
        """Theirs to change: saved, or asked for and still waiting."""
        return bool(await self.mine(user, routine_id)) or any(
            a.action["input"]["routine_id"] == str(routine_id) for a in await self.waiting(user)
        )

    async def waiting_id(self, user, name: str) -> UUID | None:
        for a in await self.waiting(user):
            if a.action["input"]["definition"]["name"].lower() == name:
                return UUID(a.action["input"]["routine_id"])
        return None

    async def propose(
        self,
        user,
        d: RoutineDef,
        routine_id: UUID | None = None,
        turn_id: UUID | None = None,
        warning: str = "",
    ):
        """Ask for the approval that saves it. Nothing is saved here. An earlier unsigned ask for
        the same routine is withdrawn, so an old version can't be signed after a new one."""
        scope, approver, category, _ = await self.check(user, d)
        rid = routine_id or uuid4()
        change = await self.store.get(rid) is not None
        need = NeedsApproval(
            f"{'Change to a routine' if change else 'Routine'} for {user.called}: "
            f"{describe(d)}{warning}",
            {
                "server": "routines",
                "tool": "save_routine",
                "input": {
                    "user_id": str(user.id),
                    "routine_id": str(rid),
                    "change": change,
                    "category": category,
                    "definition": d.model_dump(),
                    "scope": scope,
                    "approver_id": str(approver.id),
                },
            },
        )
        area = AREA if category == "shared_house" else None
        approval = await self.st.approvals.request(
            user,
            approver,
            category,
            turn_id,
            need,
            area=area,
            minutes=APPROVAL_MINUTES if approver.id == user.id else WAIT_MINUTES,
        )
        # Listed after the new one exists, so two saves at once can't both stay signable.
        for old in await self.waiting(user):
            if old.id != approval.id and old.action["input"]["routine_id"] == str(rid):
                await self.st.approvals.withdraw(user, old)
        return approval, approver.id == user.id  # does the asker sign it now?

    async def save_approved(self, given: dict) -> ToolResult:
        user = await self.st.users.by_id(UUID(given["user_id"]))
        if user is None:
            raise Refused(NOT_YOURS)
        d = RoutineDef.model_validate(given["definition"])
        scope, approver, category, _ = await self.check(user, d)
        asked = (given["scope"], given["approver_id"], given["category"])
        if (scope, str(approver.id), category) != asked:
            raise Refused("The room has changed since this was asked. Save it again.")
        rid = UUID(given["routine_id"])
        before = await self.store.get(rid)
        if before and before.user_id != user.id:
            raise Refused(NOT_YOURS)
        if given["change"] and before is None:
            raise Refused("That routine has been deleted.")
        now = self.st.clock()
        await self.store.drop(rid, now)
        await self.store.save(
            Routine(
                rid,
                user.id,
                d.model_dump(),
                scope,
                approver.id,
                before.enabled if before else True,
                now,
                category,
            )
        )
        return ToolResult(f"Saved the routine “{d.name}”.", False)

    async def set_enabled(self, r: Routine, enabled: bool) -> Routine:
        now = self.st.clock()
        if not enabled:
            await self.store.drop(r.id, now)
        changed = replace(r, enabled=enabled, since=now if enabled else r.since)
        await self.store.save(changed)
        return changed

    async def delete(self, r: Routine) -> None:
        await self.store.delete(r.id)

    # --- running -------------------------------------------------------------------------

    async def tick(self, now: datetime) -> None:
        for r in await self.store.enabled():
            try:
                await self._start(r, now)
            except Exception:  # boundary: one routine never stops the others
                log.exception("Routine %s could not start", r.id)
        for run in await self.store.due(now):
            try:
                await self._advance(run, now)
            except Exception:
                log.exception("Routine %s could not run", run.routine_id)

    async def _occurrences(self, r: Routine, user, d: RoutineDef, now: datetime):
        """(key, start) for every time this routine should have started by now."""
        t, st = d.trigger, self.st
        days = (clk.today(now) - timedelta(days=1), clk.today(now))
        found = []
        match t.type:
            case "time":
                at = clk.parse_time(t.at)
                found = [(s.isoformat(), s) for s in (clk.at_local(x, at) for x in days)]
            case "sun":
                lat, lon = st.settings.home_lat, st.settings.home_lon
                offset = timedelta(minutes=t.offset_minutes)
                starts = (sun_time(x, t.event, lat, lon) + offset for x in days)
                found = [(s.isoformat(), s) for s in starts]
            case "zone":
                since = max(r.since, now - timedelta(days=1))
                found = [
                    (f"{e['zone']}:{e['event']}:{e['at'].isoformat()}", e["at"])
                    for e in await st.location.store.events(user.id, since)
                    if e["event"] == t.event and e["zone"].lower() == t.zone.lower()
                ]
            case "wake":
                wake = await st.wake.state(user.id, now)
                if wake.state == "up" and wake.up_at:
                    found = [(str(clk.today(wake.up_at)), wake.up_at)]
            case "leave_by":
                raw = await st.wake.held.get(f"leave_by:{user.id}:{clk.today(now)}")
                if raw:
                    start = datetime.fromisoformat(raw) - timedelta(minutes=t.minutes_before)
                    found = [(str(clk.today(now)), start)]
            case "calendar":
                from yeti.day import events_of

                for x in (clk.today(now), clk.today(now) + timedelta(days=1)):
                    events, _ = await events_of(st, user, x)
                    found += [
                        (
                            f"{e.title}:{e.start.isoformat()}",
                            e.start - timedelta(minutes=t.minutes_before),
                        )
                        for e in events
                        if not e.all_day and (t.title or "").lower() in e.title.lower()
                    ]
        return [
            (key, start)
            for key, start in found
            if r.since <= start <= now
            and (d.days == "every" or clk.local(start).weekday() in d.days)
        ]

    async def _start(self, r: Routine, now: datetime) -> None:
        user = await self.st.users.by_id(r.user_id)
        if user is None or not policy.may_use(user.role, "routines"):
            return
        d = RoutineDef.model_validate(r.definition)
        for key, start in await self._occurrences(r, user, d, now):
            day = clk.today(start)
            runs = []
            for i, step in enumerate(d.steps):
                due = start
                if step.at:
                    due = clk.at_local(day, clk.parse_time(step.at))
                    if due <= start:
                        due = clk.at_local(day + timedelta(days=1), clk.parse_time(step.at))
                runs.append(Run(r.id, key, i, due))
            skip = None
            if now - start > LATE:
                at = f"{clk.local(start):%H:%M} Dublin"
                skip = (
                    f"Skipped: YETI wasn't running at {at}."
                    if d.trigger.type in ("time", "sun")
                    else f"Skipped: its time ({at}) had already passed."
                )
            elif d.only_if_home and not await self._at_home(user, now):
                skip = "Skipped: you weren't home."
            if await self.store.claim(runs, done_at=now if skip else None) and skip:
                await self._record(user, d.name, skip)

    async def _at_home(self, user, now) -> bool:
        from yeti.leave import at_home

        return await at_home(self.st, user, now)

    async def run_now(self, r: Routine) -> bool:
        """The steps with no later time, at once. Raises Refused if one could not run. True if the
        house is the fake one."""
        now = self.st.clock()
        d = RoutineDef.model_validate(r.definition)
        key = f"now:{now.isoformat()}"
        runs = [Run(r.id, key, i, now) for i, s in enumerate(d.steps) if not s.at]
        if not runs:
            raise Refused("Every step has its own time, so there is nothing to run now.")
        await self.store.claim(runs)
        failed = []
        for run in await self.store.due(now):
            if run.routine_id == r.id:
                failed.append(await self._advance(run, now))
        if reason := next((f for f in failed if f), None):
            raise Refused(reason)
        return getattr(await self._home(), "fake", False)

    async def _begin(self, user, name: str) -> tuple[UUID, UUID]:
        """A `routine` turn, so History shows what ran and what was skipped."""
        turn = uuid4()
        cid = await self.st.chat_store.new_conversation(user, "routine")
        await self.st.chat_store.begin_turn(turn, cid, user, "routine", f"routine: {name}")
        return turn, cid

    async def _finish(self, turn: UUID, text: str, failed: bool = False, fake: bool = False):
        from yeti.chat import Outcome

        done = Outcome(
            reply=f"{text} (demo data)" if fake else text,
            status="error" if failed else "ok",
            data_class="personal",
            used_fake_data=fake,
        )
        await self.st.chat_store.finish_turn(turn, done)
        await self.st.chat_store.set_live_status(turn, "failed" if failed else "done")

    async def _record(self, user, name: str, text: str, failed: bool = False) -> UUID:
        turn, _ = await self._begin(user, name)
        await self._finish(turn, text, failed)
        return turn

    async def _advance(self, run: Run, now: datetime) -> str | None:
        """One step that is due. A plain step is taken first, so it happens at most once; a fade
        stays open and is moved on each tick. Returns why it failed, if it did."""
        r = await self.store.get(run.routine_id)
        user = await self.st.users.by_id(r.user_id) if r else None
        if not r or not user or not policy.may_use(user.role, "routines"):
            await self.store.done(run, now)
            return
        d = RoutineDef.model_validate(r.definition)
        step = d.steps[run.step]
        over = timedelta(minutes=step.over_minutes or 0)
        if run.fade is None:
            if now - run.due_at > LATE:
                if await self.store.done(run, now):
                    await self._record(user, d.name, f"Skipped a late step: {step.device}.")
                return
            if not step.over_minutes and not await self.store.done(run, now):
                return
        elif now - run.due_at > over + LATE:
            await self.store.done(run, now)
            return

        try:
            scope, approver, category, devices = await self.check(user, d)
            if (scope, approver.id, category) != (r.scope, r.approver_id, r.category):
                raise Refused("The room has changed since this routine was saved.")
        except (Refused, ConnectorError) as err:
            await self.store.done(run, now)
            turn = await self._record(user, d.name, f"Didn't run: {err}", failed=True)
            call = policy.Call("routines", "run", {"routine_id": str(r.id), "step": run.step})
            result = "denied" if isinstance(err, Refused) else "error"
            await self.st.access.log_call(turn, call, policy.Risk.WRITE, result, str(err), 0, None)
            return str(err)

        e = devices[run.step]
        look = {
            k: v
            for k in ("brightness", "color", "temperature")
            if (v := getattr(step, k)) is not None
        }
        action = {"on": "turn_on", "off": "turn_off", "set": "light_set"}[step.action]
        said = describe(d.model_copy(update={"steps": [step]}))
        if not step.over_minutes:
            turn, _ = await self._begin(user, d.name)
            reason, fake = await self._call(user, turn, action, e.name, look)
            text = f"Didn't run: {reason} ({said})" if reason else said
            await self._finish(turn, text, bool(reason), fake)
            return reason

        fade = run.fade
        if fade is None:
            start = (e.brightness or 1) if e.state == "on" else 1
            fade = {"from": start, "last": None}
        elif e.state != "on" or (e.brightness is not None and abs(e.brightness - fade["last"]) > 1):
            await self.store.done(run, now)  # someone changed it: theirs stands
            return
        part = min(1.0, max(0.0, (now - run.due_at) / over))
        level = max(1, round(fade["from"] + (step.brightness - fade["from"]) * part))
        if level != fade["last"]:
            first = fade["last"] is None
            if first:
                turn, _ = await self._begin(user, d.name)
                change = {**look, "brightness": level}
            else:
                turn, change = UUID(fade["turn"]), {"brightness": level}
            reason, fake = await self._call(user, turn, action, e.name, change)
            if first or reason:  # the turn says how it went, never that it ran when it didn't
                text = f"Didn't run: {reason} ({said})" if reason else said
                await self._finish(turn, text, bool(reason), fake)
            if reason:
                await self.store.done(run, now)
                return reason
            fade = {**fade, "last": level, "turn": str(turn)}
            await self.store.keep(run, fade)
        if part >= 1:
            await self.store.done(run, now)

    async def _call(
        self, user, turn: UUID, action: str, name: str, look: dict
    ) -> tuple[str | None, bool]:
        """One action through Home Assistant, never pre-approved, and logged. Returns why it
        failed, if it did, and whether the house is fake."""
        home = await self._home()
        service = HomeService(home, self.st.rooms)
        tool, arguments = service.tool_for(action, name, **look)
        call = policy.Call("home-assistant", tool, arguments)
        fake = getattr(home, "fake", False)
        try:
            done = await service.execute_action(user, action, name, **look)
            result, text, fake = "ok", done.text, done.fake
        except (Refused, NeedsApproval) as err:
            result, text = "denied", str(err)
        except ConnectorError as err:
            result, text = "error", str(err)
        await self.st.access.log_call(turn, call, policy.risk_of(call), result, text[:500], 0, None)
        return (None if result == "ok" else text), fake


class MemoryHomeRoutines:
    """`PgHomeRoutines` in memory, for tests."""

    def __init__(self):
        self.routines: dict[UUID, Routine] = {}
        self.runs: dict[tuple, dict] = {}

    async def save(self, r):
        self.routines[r.id] = r

    async def get(self, routine_id):
        return self.routines.get(routine_id)

    async def of(self, user_id):
        return [r for r in self.routines.values() if r.user_id == user_id]

    async def enabled(self):
        return [r for r in self.routines.values() if r.enabled]

    async def delete_of(self, user_id):
        for r in await self.of(user_id):
            await self.delete(r.id)

    async def delete(self, routine_id):
        self.routines.pop(routine_id, None)
        self.runs = {k: v for k, v in self.runs.items() if k[0] != routine_id}

    async def claim(self, runs, done_at=None):
        if not runs or (runs[0].routine_id, runs[0].key, runs[0].step) in self.runs:
            return False
        for run in runs:
            self.runs[(run.routine_id, run.key, run.step)] = {"run": run, "done_at": done_at}
        return True

    async def due(self, now):
        open_ = (v["run"] for v in self.runs.values() if v["done_at"] is None)
        return sorted((x for x in open_ if x.due_at <= now), key=lambda x: (x.due_at, x.step))

    async def done(self, run, now):
        row = self.runs.get((run.routine_id, run.key, run.step))
        if row is None or row["done_at"] is not None:
            return False
        row["done_at"] = now
        return True

    async def keep(self, run, fade):
        row = self.runs[(run.routine_id, run.key, run.step)]
        row["run"] = replace(run, fade=fade)

    async def drop(self, routine_id, now):
        for key, row in self.runs.items():
            if key[0] == routine_id and row["done_at"] is None:
                row["done_at"] = now


ROUTINE_COLUMNS = "id, user_id, definition, scope, approver_id, enabled, since, category"


def _routine(row) -> Routine:
    return Routine(
        row["id"],
        row["user_id"],
        json.loads(row["definition"]),
        row["scope"],
        row["approver_id"],
        row["enabled"],
        row["since"],
        row["category"],
    )


class PgHomeRoutines:
    def __init__(self, pool):
        self._pool = pool

    async def save(self, r):
        await self._pool.execute(
            f"INSERT INTO home_routines ({ROUTINE_COLUMNS})"
            " VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7, $8)"
            " ON CONFLICT (id) DO UPDATE SET definition = excluded.definition,"
            " scope = excluded.scope, approver_id = excluded.approver_id,"
            " enabled = excluded.enabled, since = excluded.since, category = excluded.category",
            r.id, r.user_id, json.dumps(r.definition), r.scope, r.approver_id, r.enabled, r.since,
            r.category,
        )  # fmt: skip

    async def get(self, routine_id):
        row = await self._pool.fetchrow(
            f"SELECT {ROUTINE_COLUMNS} FROM home_routines WHERE id = $1", routine_id
        )
        return _routine(row) if row else None

    async def of(self, user_id):
        rows = await self._pool.fetch(
            f"SELECT {ROUTINE_COLUMNS} FROM home_routines WHERE user_id = $1 ORDER BY since",
            user_id,
        )
        return [_routine(r) for r in rows]

    async def enabled(self):
        rows = await self._pool.fetch(f"SELECT {ROUTINE_COLUMNS} FROM home_routines WHERE enabled")
        return [_routine(r) for r in rows]

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM home_routines WHERE user_id = $1", user_id)

    async def delete(self, routine_id):
        await self._pool.execute("DELETE FROM home_routines WHERE id = $1", routine_id)

    async def claim(self, runs, done_at=None):
        async with self._pool.acquire() as conn, conn.transaction():
            for i, run in enumerate(runs):
                done = await conn.execute(
                    "INSERT INTO home_routine_runs (routine_id, key, step, due_at, done_at)"
                    " VALUES ($1, $2, $3, $4, $5) ON CONFLICT DO NOTHING",
                    run.routine_id, run.key, run.step, run.due_at, done_at,
                )  # fmt: skip
                if i == 0 and not done.endswith(" 1"):
                    return False  # this occurrence is taken: the first step decides for all
        return bool(runs)

    async def due(self, now):
        rows = await self._pool.fetch(
            "SELECT routine_id, key, step, due_at, fade FROM home_routine_runs"
            " WHERE done_at IS NULL AND due_at <= $1 ORDER BY due_at, step",
            now,
        )
        return [
            Run(
                r["routine_id"],
                r["key"],
                r["step"],
                r["due_at"],
                json.loads(r["fade"]) if r["fade"] else None,
            )
            for r in rows
        ]

    async def done(self, run, now):
        done = await self._pool.execute(
            "UPDATE home_routine_runs SET done_at = $4"
            " WHERE routine_id = $1 AND key = $2 AND step = $3 AND done_at IS NULL",
            run.routine_id, run.key, run.step, now,
        )  # fmt: skip
        return done.endswith(" 1")

    async def keep(self, run, fade):
        await self._pool.execute(
            "UPDATE home_routine_runs SET fade = $4::jsonb"
            " WHERE routine_id = $1 AND key = $2 AND step = $3",
            run.routine_id, run.key, run.step, json.dumps(fade),
        )  # fmt: skip

    async def drop(self, routine_id, now):
        await self._pool.execute(
            "UPDATE home_routine_runs SET done_at = $2 WHERE routine_id = $1 AND done_at IS NULL",
            routine_id,
            now,
        )
