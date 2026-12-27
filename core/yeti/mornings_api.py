"""The mornings routes: routine settings, office days, and the development-only routine runner.

Every route reads or writes the signed-in person's own rows. There is no way to name another
person, so there is nothing to refuse.
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from yeti import clock as clk
from yeti.auth import Caller, User, _service_token_ok, current_user, discord_caller
from yeti.leave import held_card
from yeti.office_days import Bad
from yeti.routines import DEFAULTS, Invalid
from yeti.schemas import Acked, Failed
from yeti.wardrobe import OutfitSet


class RoutineOut(BaseModel):
    name: str
    enabled: bool
    config: dict[str, Any]


class RoutinePatch(BaseModel):
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class OfficeDayIn(BaseModel):
    planned: str | None = None
    actual: str | None = None


class DiscordOfficeDayIn(BaseModel):
    says: str  # the routine kind the question came from
    day: str
    value: str


class OfficeDayOut(BaseModel):
    day: str
    planned: str | None
    actual: str | None


class OfficeWeek(BaseModel):
    week_start: str
    days: list[OfficeDayOut]
    done: int
    target: int


class WeatherCard(BaseModel):
    at: str  # the hour `temp` and `summary` are for
    temp: int
    summary: str
    low: int
    high: int
    rain_mm: float
    warning: str
    fake: bool


class Leg(BaseModel):
    mode: Literal["luas", "bus"]
    route: str
    board: str  # HH:MM, Dublin
    alight: str
    live: bool


class Choice(BaseModel):
    label: str
    value: Literal["office", "home"]  # send it as today's `planned`


class RunningLate(BaseModel):
    text: str
    arrive: str
    next: Leg | None  # the next bus that works
    choices: list[Choice]


class BriefOut(BaseModel):
    """The stored brief, with the latest legs and running-late state. `text` is null when the
    brief has not been written yet but there is already something to show."""

    text: str | None = None
    how: str | None = None
    fake: bool = False
    leave_by: str = ""
    ask: str = ""
    weather: WeatherCard | None = None
    legs: list[Leg] = []
    running_late: RunningLate | None = None


class TodayOut(BaseModel):
    brief: BriefOut | None
    leave_by: str | None
    office_week: OfficeWeek
    reminders: list[str]
    shopping_open: int
    outfit: OutfitSet | None = None  # the owner's; for anyone else the key is not there at all


class DevRun(BaseModel):
    at: str | None = None  # an ISO moment, "2026-03-29T08:00:00+01:00"
    day: date | None = None


def member(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role == "guest" or user.id is None:
        raise HTTPException(403, "Guests have no routines")
    return user


def make_router(app) -> APIRouter:
    r = APIRouter()
    st = app.state
    dev = r if st.settings.is_dev else APIRouter()  # never included in production

    @r.get("/v1/routines")
    async def routines(user: Annotated[User, Depends(member)]) -> list[RoutineOut]:
        return [RoutineOut(**row) for row in await st.routines.mine(user)]

    @r.patch("/v1/routines/{name}")
    async def change_routine(
        name: str, body: RoutinePatch, user: Annotated[User, Depends(member)]
    ) -> RoutineOut:
        if name not in DEFAULTS:
            raise HTTPException(404, "No such routine")
        try:
            row = await st.routines.change(user, name, enabled=body.enabled, config=body.config)
        except Invalid as err:
            raise HTTPException(422, str(err)) from err
        return RoutineOut(**row)

    def parse_day(text: str) -> date:
        try:
            return date.fromisoformat(text)
        except ValueError as err:
            raise HTTPException(422, "A date looks like 2026-03-29") from err

    @r.get("/v1/office-days")
    async def office_week(
        user: Annotated[User, Depends(member)],
        week: Annotated[str | None, Query(description="any date in the week")] = None,
    ) -> OfficeWeek:
        day = parse_day(week) if week else clk.today(st.clock())
        target = (await st.routines.get(user, "morning"))["config"]["weekly_target"]
        return await st.office.week(user.id, day, target)

    async def set_office_day(user: User, day: str, planned: str | None, actual: str | None) -> dict:
        when = parse_day(day)
        if planned is None and actual is None:
            raise HTTPException(422, "Send planned, actual or both")
        try:
            row = None
            if planned is not None:
                row = await st.office.plan(user.id, when, planned)
            if actual is not None:
                row = await st.office.record(user.id, when, actual)
        except Bad as err:
            raise HTTPException(422, str(err)) from err
        return {"day": when.isoformat(), "planned": row["planned"], "actual": row["actual"]}

    @r.put("/v1/office-days/{day}")
    async def put_office_day(
        day: str, body: OfficeDayIn, user: Annotated[User, Depends(member)]
    ) -> OfficeDayOut:
        return await set_office_day(user, day, body.planned, body.actual)

    @r.post("/v1/discord/office-day")
    async def discord_office_day(
        body: DiscordOfficeDayIn, caller: Annotated[Caller, Depends(discord_caller)]
    ) -> OfficeDayOut:
        """A button pressed under a DM, as the person who pressed. Like the web toast: the 19:00
        question records what happened (`actual`), the others plan the day. Members only."""
        user = member(caller.user)
        evening = body.says == "evening_check"
        return await set_office_day(
            user, body.day, None if evening else body.value, body.value if evening else None
        )

    async def today_of(user: User) -> TodayOut:
        now = st.clock()
        day = clk.today(now)
        cfg = (await st.routines.get(user, "morning"))["config"]
        stored = await st.runner.runs.output(user.id, "morning", day) or {}
        # a commute only while today is an office day and the person is not there yet
        going = (
            await st.office.planned(user.id, day) == "office"
            and ((await st.office.store.get(user.id, day)) or {}).get("actual") != "office"
        )
        held_legs, late = await held_card(st, user.id, day) if going else (None, None)
        legs = (held_legs["legs"] if held_legs else stored.get("legs") or []) if going else []
        # the tick's times may be fake with no brief written yet to say so
        fake = held_legs["fake"] if held_legs else bool(stored.get("fake"))
        shown_brief = BriefOut(**{**stored, "fake": fake, "legs": legs, "running_late": late})
        held = await st.wake.held.get(f"leave_by:{user.id}:{day}")
        mine = [x for x in await st.reminders.for_user(user) if x.status == "scheduled"]
        shopping = await st.lists._find(user, None)  # noqa: SLF001
        return TodayOut(
            brief=shown_brief if stored.get("text") or legs or late else None,
            leave_by=None
            if not going
            else clk.local(datetime.fromisoformat(held)).strftime("%H:%M")
            if held
            else stored.get("leave_by") or None,
            office_week=await st.office.week(user.id, day, cfg["weekly_target"]),
            reminders=[x.text for x in mine if x.due_at and clk.today(x.due_at) == day][:10],
            shopping_open=len(await st.lists.open_texts(shopping.id)) if shopping else 0,
            outfit=await st.wardrobe.suggestion(user, day)
            if getattr(st, "wardrobe", None)
            else None,
        )

    def shown(user: User, out: TodayOut) -> TodayOut | JSONResponse:
        if user.role == "owner":
            return out
        return JSONResponse(out.model_dump(mode="json", exclude={"outfit"}))

    @r.get("/v1/today", response_model=TodayOut)
    async def today(user: Annotated[User, Depends(member)]):
        """Reading never makes the brief: it only returns the one stored for today."""
        return shown(user, await today_of(user))

    @r.post("/v1/today/brief", response_model=TodayOut)
    async def make_brief(user: Annotated[User, Depends(member)]):
        """ "Brief me": make today's brief once. A second call returns the stored one."""
        await st.runner.run("morning", user, st.clock(), force=False)
        return shown(user, await today_of(user))

    class OutboxRow(BaseModel):
        id: str
        kind: str  # discord_dm (to one person) or discord_reply (under a message in a channel)
        discord_id: str | None  # who, for a DM; None for a reply
        body: str
        channel_id: str | None = None
        reply_to_id: str | None = None
        buttons: dict | None = None  # {says, day, options: [{label, value}]}

    @r.get("/v1/discord/outbox")
    async def outbox(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> list[OutboxRow]:
        """Direct messages for the Discord bot, each claimed for it. A long poll: it waits up to 25
        seconds and returns as soon as one is ready (an empty list means none came). A message not
        acked within 2 minutes is handed out again. The bot's service token only."""
        if not _service_token_ok(request, authorization):
            raise HTTPException(401, "Sign in first")
        rows = await st.outbox.poll(st.settings.discord_owner_id)
        return [OutboxRow(**row) for row in rows]

    @r.post("/v1/discord/outbox/{outbox_id}/fail")
    async def outbox_fail(
        outbox_id: str, request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> Failed:
        """Discord refused the DM (closed DMs). The message is marked failed and the person gets it
        as a web notice and a push log line instead."""
        if not _service_token_ok(request, authorization):
            raise HTTPException(401, "Sign in first")
        try:
            row_id = UUID(outbox_id)
        except ValueError as err:
            raise HTTPException(422, "Not a message id") from err
        row = await st.outbox.fail(row_id)
        if (
            row and row["kind"] == "discord_dm" and row["user_id"]
        ):  # a reply or an account has no one to toast
            await st.live.emit(
                [row["user_id"]],
                {"type": "routine.notice", "kind": "dm_failed", "text": row["body"], "buttons": []},
            )
            await st.delivery.notifier.push(row["user_id"], "dm_failed", str(row_id))
        return {"failed": row is not None}

    @r.post("/v1/discord/outbox/{outbox_id}/ack")
    async def outbox_ack(
        outbox_id: str, request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> Acked:
        if not _service_token_ok(request, authorization):
            raise HTTPException(401, "Sign in first")
        try:
            row_id = UUID(outbox_id)
        except ValueError as err:
            raise HTTPException(422, "Not a message id") from err
        return {"sent": await st.outbox.ack(row_id)}

    @dev.post("/v1/dev/routines/{name}/run")
    async def dev_run(
        name: str,
        request: Request,
        body: DevRun | None = None,
        x_dev_user: Annotated[str | None, Header()] = None,
    ) -> dict:
        """Development only: run a routine now, for the signed-in person, as if it were `at`. It
        is the same function the worker calls. It does not exist in production."""
        if not st.settings.dev_login_enabled:
            raise HTTPException(404, "Not found")
        user = await current_user(request, x_dev_user)
        body = body or DevRun()
        now = clk.system_clock()
        if body.at:
            try:
                now = datetime.fromisoformat(body.at)
            except ValueError as err:
                raise HTTPException(422, "at must be an ISO time with an offset") from err
            if now.tzinfo is None:
                raise HTTPException(422, "at must be an ISO time with an offset")
        if name not in st.runner.names:
            raise HTTPException(404, "No such routine")
        return await st.runner.run(name, user, now, body.day)

    return r
