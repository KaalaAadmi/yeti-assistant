"""The morning brief: gathered facts, a template, and an optional model rewrite that is checked.

The model does the voice, never the facts. `BriefData` holds every fact. `template` turns it into
the plain text. If a model is up, it rewrites the template from the same data, and `faithful`
refuses the rewrite if it names a time or an event that is not in the data. The template is the
fallback for a model that is down, refused or made something up.

The brief is made once a day for each person (the `morning` run for that day), when they get up or
ask. It goes to the web app, the Today screen and a Discord direct message, never a channel.
"""

import asyncio
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from uuid import uuid4

from yeti import clock as clk
from yeti.auth import User
from yeti.connectors.base import ConnectorError
from yeti.connectors.news import fence
from yeti.day import events_of, hhmm, notify
from yeti.leave import at_home, legs_of, plan_for
from yeti.prompts import default_prompts
from yeti.voice import DEMO
from yeti.wardrobe import BRIEF_LINE

log = logging.getLogger("yeti.brief")

TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
MARKED = re.compile(r"\[\[(.+?)\]\]")
WHOLE_DAY = "all day"
ASK_DAY = "Are you in the office today, or at home?"


@dataclass
class BriefData:
    day: str
    weather: str = ""
    warning: str = ""
    events: list[dict] = field(default_factory=list)  # {title, time, outside}
    plan: str = ""  # office, home, off or ""
    away: bool = False  # an office day, but not leaving from home: no leave-by
    leave_by: str = ""
    leave_label: str = ""
    week: dict | None = None  # {done, target}
    reminders: list[str] = field(default_factory=list)
    headlines: list[dict] = field(default_factory=list)  # {title, source}
    ask: str = ""
    fake: bool = False
    # for Today's cards only: never in `facts_text`, so the model gets no extra times
    card: dict | None = None
    legs: list[dict] = field(default_factory=list)


def words(symbol: str) -> str:
    """Met Éireann's "LightRain" as "Light rain"."""
    return re.sub(r"(?<!^)(?=[A-Z])", " ", symbol).capitalize()


def weather_line(o) -> str:
    rain = "rain expected" if o.rain_mm >= 1 else "mostly dry"
    return f"{o.summary.lower()}, {o.low:.0f} to {o.high:.0f} degrees, {rain}"


def warning_line(o) -> str:
    top = max(o.warnings, key=lambda w: ("Yellow", "Orange", "Red").index(w.level), default=None)
    return f"{top.level} {top.kind} warning" if top else ""


def slot(e: dict) -> str:
    return "all day" if e["time"] == WHOLE_DAY else f"at {e['time']} Dublin"


def template(d: BriefData, name: str) -> str:
    """The brief as plain text. Always correct, and used when the model's version is not."""
    parts = [f"Good morning, {name}."]
    if d.weather:
        parts.append(f"Today is {d.weather}." + (f" There is a {d.warning}." if d.warning else ""))
    if d.events:
        parts.append("Calendar: " + "; ".join(f"{e['title']} {slot(e)}" for e in d.events) + ".")
    else:
        parts.append("Nothing in the calendar.")
    if d.plan == "office" and d.away:
        parts.append("Office today. Not leaving from home, so no leave-by today.")
    elif d.plan == "office" and d.leave_by:
        count = f" That is office day {d.week['done'] + 1} of {d.week['target']}." if d.week else ""
        label = f" {d.leave_label}" if d.leave_label else ""
        parts.append(f"Office today, leave by {d.leave_by} Dublin.{label}{count}")
    elif d.plan in ("home", "off"):
        parts.append("Working from home today." if d.plan == "home" else "A day off today.")
    if d.reminders:
        parts.append("Reminders: " + "; ".join(d.reminders) + ".")
    if d.headlines:
        parts.append("Headlines: " + "; ".join(h["title"] for h in d.headlines[:3]) + ".")
    if d.ask:
        parts.append(d.ask)
    if d.fake:
        parts.append(DEMO)
    return " ".join(parts)


def allowed_texts(d: BriefData) -> tuple[set[str], set[str]]:
    """The times and the names a rewrite may use."""
    times = {e["time"] for e in d.events} | ({d.leave_by} if d.leave_by else set())
    times |= set(TIME.findall(" ".join(h["title"] for h in d.headlines)))
    names = {e["title"] for e in d.events} | set(d.reminders)
    return times, names


def faithful(text: str, d: BriefData) -> bool:
    """A rewrite may only use the times, event titles and reminders the data holds. Every title is
    marked `[[like this]]` for the check and the marks are removed before the person sees it."""
    times, names = allowed_texts(d)
    said = MARKED.sub("", text)
    if any(t not in times for t in TIME.findall(said)):
        return False
    # the calendar's and the leave-by times keep their "Dublin"
    own = {e["time"] for e in d.events} | {d.leave_by}
    if any(m[0] in own and not said[m.end() :].startswith(" Dublin") for m in TIME.finditer(said)):
        return False
    if any(m not in names for m in MARKED.findall(text)):
        return False
    # every event the data holds must still be there: dropping the 10:30 stand-up is also a lie
    return all(f"[[{e['title']}]]" in text for e in d.events) and (DEMO in text or not d.fake)


def facts_text(d: BriefData) -> str:
    """What the model is shown. The event titles are marked, the headlines are fenced."""
    rows = [f"day: {d.day}"]
    if d.weather:
        rows.append(f"weather: {d.weather}" + (f"; warning: {d.warning}" if d.warning else ""))
    if d.events:  # invite titles come from outside: fenced like headlines, titles still marked
        rows += ["<events>", *(f"event: [[{e['title']}]] {slot(e)}" for e in d.events), "</events>"]
    else:
        rows.append("no events")
    if d.plan:
        rows.append(f"plan today: {d.plan}")
    if d.away:
        rows.append("not leaving from home, so no leave-by today: say exactly that")
    if d.leave_by:
        rows.append(f"leave by: {d.leave_by} Dublin {d.leave_label}".strip())
    if d.week:
        rows.append(f"office days done this week: {d.week['done']} of {d.week['target']}")
    rows += [f"reminder: [[{r}]]" for r in d.reminders]
    if d.ask:
        rows.append(f"ask the person: {d.ask}")
    if d.fake:
        rows.append(f"end with {DEMO}")
    if d.headlines:
        from yeti.connectors.news import Headline

        rows.append(fence([Headline(h["title"], h["source"]) for h in d.headlines]))
    return "\n".join(rows)


async def phrase(st, user: User, d: BriefData) -> tuple[str, str]:
    """(text, how): the model's version if it passes the check, else the template."""
    plain = template(d, user.called)
    models = getattr(st.chat, "models", None)
    if models is None:
        return plain, "template"
    try:
        prompt = default_prompts().render(
            "morning-brief",
            {"personality": f"Address them as {user.called}.", "facts": facts_text(d)},
        )
        reply, _ = await models.ask(prompt)
    except Exception:  # boundary: the brief must still arrive when the model is down
        log.exception("Brief rewrite failed")
        return plain, "template"
    if faithful(reply, d):
        return MARKED.sub(r"\1", reply).strip(), "model"
    log.info("Brief rewrite refused: it named something that is not in the data")
    return plain, "template"


async def gather(st, user: User, now: datetime, day: date, cfg: dict) -> BriefData:
    """Everything the brief needs, fetched together. A source that fails leaves its part out."""
    d = BriefData(day.isoformat())
    start = clk.at_local(day, clk.parse_time("00:00"))
    sources = st.sources

    async def weather():
        w = await sources.weather()
        if w:
            o = await w.outlook(start, start + timedelta(days=1))
            d.weather, d.warning, d.fake = weather_line(o), warning_line(o), d.fake or o.fake
            hour = now.replace(minute=0, second=0, microsecond=0)
            # two windows: the one ending this hour would vote for the last hour's sky
            current = await w.outlook(hour, hour)
            ahead = await w.outlook(hour + timedelta(minutes=1), hour + timedelta(hours=1))
            d.card = {
                "at": hhmm(hour), "temp": round(current.low), "summary": words(ahead.summary),
                "low": round(o.low), "high": round(o.high), "rain_mm": o.rain_mm,
                "warning": d.warning, "fake": o.fake,
            }  # fmt: skip

    async def events():
        found, fake = await events_of(st, user, day)
        d.events = [
            {
                "title": e.title,
                "time": WHOLE_DAY if e.all_day else hhmm(e.start),
                "outside": e.outside,
            }
            for e in found
        ]
        d.fake = d.fake or fake

    async def news():
        n = await sources.news() if cfg["news"] else None
        if n:
            d.headlines = [asdict(h) for h in await n.top(cfg["news_categories"])]
            d.fake = d.fake or n.fake

    async def remind():
        mine = [r for r in await st.reminders.for_user(user) if r.status == "scheduled"]
        d.reminders = [
            r.text for r in mine if r.due_at and clk.today(r.due_at) == day and r.owner_id
        ][:5]

    async def office():
        d.plan = await st.office.planned(user.id, day) or ""
        if d.plan == "office":
            d.week = await st.office.week(user.id, day, cfg["weekly_target"])
            if not await at_home(st, user, now):
                d.away = True
                return
            plan, _, _, fake = await plan_for(st, cfg, day, now)
            d.leave_by, d.leave_label, d.fake = hhmm(plan.leave_by), plan.label, d.fake or fake
            d.legs = legs_of(plan)
        elif not d.plan and not (day.weekday() >= 5):
            d.ask = ASK_DAY

    for result in await asyncio.gather(
        weather(), events(), news(), remind(), office(), return_exceptions=True
    ):
        if isinstance(result, ConnectorError):
            log.info("A brief source was unavailable: %s", result)
        elif isinstance(result, Exception):
            log.error("A brief source failed", exc_info=result)
    return d


async def morning_brief(st, user: User, cfg: dict, now: datetime, day: date) -> dict:
    """The runner's handler: once a day. Stores the brief in the run's output, so reading it never
    runs it again, and sends it."""
    d = await gather(st, user, now, day, cfg)
    text, how = await phrase(st, user, d)
    wardrobe = getattr(st, "wardrobe", None)
    if wardrobe and await wardrobe.due(user, day):
        text = f"{text}\n{BRIEF_LINE}"  # after phrasing: no model sees it, and no item is named
    await store_turn(st, user, text, d)
    await notify(st, user, "brief", text=text, day=day, dm=text)
    return {
        "text": text, "how": how, "fake": d.fake, "leave_by": d.leave_by, "ask": d.ask,
        "weather": d.card, "legs": d.legs,
    }  # fmt: skip


async def store_turn(st, user: User, text: str, d: BriefData) -> None:
    """The brief is a turn the person can follow up on. Headlines and invites someone else sent
    are outside text, so a brief that carried them is marked as having read the web."""
    from yeti.chat import Outcome

    store = st.chat_store
    cid = await store.new_conversation(user, "routine")
    turn = uuid4()
    await store.begin_turn(turn, cid, user, "routine", "morning brief")
    await store.finish_turn(
        turn,
        Outcome(reply=text, status="ok", data_class="personal", used_fake_data=d.fake,
                read_web=bool(d.headlines) or any(e["outside"] for e in d.events)),
    )  # fmt: skip
    await store.set_live_status(turn, "done")  # no one watched it run; Chat must not wait on it


async def on_up(st, user: User, now: datetime) -> None:
    """The person got up. Make the brief, if they have it on and have not had one today."""
    got = await st.routines.get(user, "morning")
    if got["enabled"]:
        await st.runner.run("morning", user, now)


async def today_brief(st, user: User, now: datetime, *, make: bool = False) -> dict | None:
    """Today's stored brief. `make`: run it first if it has not run today ("brief me")."""
    day = clk.today(now)
    if make:
        await st.runner.run("morning", user, now, day, force=False)
    return await st.runner.runs.output(user.id, "morning", day)
