"""The wardrobe: what YETI asks the Wardrobe Engine, and the chat tools for it.

It is Arnav's alone: every method checks that. The Engine keeps the catalogue, the photos, the wear
log and the verdicts and does the choosing; YETI keeps only when to suggest. What the Engine says is
read here and nowhere else, field by field, as `wardrobe-engine-api.md` gives them."""

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from yeti import clock as clk
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, Refused, ToolResult
from yeti.connectors.news import clean
from yeti.connectors.wardrobe import FILE
from yeti.connectors.web import typed_links
from yeti.day import events_of
from yeti.policy import Call

log = logging.getLogger("yeti.wardrobe")

NOT_YOURS = "The wardrobe is Arnav's own."
SETTINGS = "wardrobe"  # the row in the routine settings table; `/v1/routines` never lists it
TOGGLES = {"office_days": True, "before_events": True, "every_morning": False}
# App flows: "calendar events that call for one (a dinner, a wedding, an interview)"
EVENT_WORDS = re.compile(r"\b(dinner|wedding|interview)\b", re.I)
GROUPS = {"top": "tops", "bottom": "trousers", "layer": "layers", "shoes": "shoes"}
IN_APP = "Your outfit is in the app, on the Wardrobe screen."
NOTHING_NEW = "Nothing new left to suggest from what's in the wardrobe."
BRIEF_LINE = "Outfit: your outfit is on Today."  # a brief names no item
ASK_FOR_ONE = "Send me a link, or a photo in a Discord DM."
# Today's screen waits this long for the Engine, whose local models can take minutes.
TODAY_WAIT = 5.0
TRY_AGAIN = timedelta(minutes=10)  # after a suggestion that failed
STILL_TODAY = re.compile(r"\b(today|tonight|this (morning|afternoon|evening))\b", re.I)


def other_day(when: str | None) -> str:
    """His own words for a time, when they name a day that isn't today."""
    when = (when or "").strip()[:40]
    return "" if STILL_TODAY.search(when) else when


def capital(text: str) -> str:
    return text[0].upper() + text[1:]


class WardrobeItem(BaseModel):
    id: str
    name: str
    category: str
    subtype: str
    colour: str
    season: str
    formality: str
    group: str  # tops, trousers, shoes, layers or other: the screen's filters
    status: str  # active, pending, out, retired or merged
    source: str
    uncertain: list[str]
    possible_same_as: str | None
    cutout: str


class SetOutfit(BaseModel):
    suggestion_id: int
    rank: int
    name: str
    why: str
    items: list[WardrobeItem]
    collage: str | None  # a file name, fetched through `/v1/wardrobe/collages/{file}`
    worn: bool = False


class OutfitSet(BaseModel):
    set_id: int
    title: str
    outfits: list[SetOutfit]  # empty: `text` says why
    text: str  # the Engine's own words: the plain-text fallback
    demo: bool


class PastSet(BaseModel):
    set_id: int
    created_at: str
    request: str
    source: str
    previous_set_id: int | None
    outfits: list[SetOutfit]


class Opinion(BaseModel):
    requested_at: str
    verdict: str
    agree: bool
    reason: str = ""


class PastVerdict(BaseModel):
    id: int
    created_at: str
    url: str
    note: str
    product_name: str
    first_verdict: str
    second_opinions: list[Opinion]
    decision: str | None


class BuyCheck(BaseModel):
    """Only ever a chat card: `VerdictCard` in the TypeScript client."""

    id: int
    name: str
    verdict: str
    reason: str
    text: str
    demo: bool


def item_of(raw: dict) -> WardrobeItem:
    def said(key: str, limit: int = 60) -> str:
        return clean(raw.get(key) or "", limit)

    return WardrobeItem(
        id=said("id", 40),
        name=said("name") or said("subtype") or said("id"),
        category=said("category"),
        subtype=said("subtype"),
        colour=said("colour"),
        season=said("season"),
        formality=said("formality"),
        group=GROUPS.get(said("category").lower(), "other"),
        status=said("status", 20),
        source=said("source", 20),
        uncertain=[clean(f, 40) for f in raw.get("uncertain") or []],
        possible_same_as=said("possible_same_as", 40) or None,
        cutout=said("cutout", 20) or "ok",
    )


def collage_of(value: object) -> str | None:
    name = str(value or "").rsplit("/", 1)[-1]
    return name if FILE.fullmatch(name) else None


VERDICTS = {"BUY": "buy", "SKIP": "skip", "BUY_ONLY_IF": "buy with a condition"}


def verdict_of(value: object) -> str:
    said = clean(value or "", 20)
    return VERDICTS.get(said.upper(), said.lower())


def reason_of(raw: dict) -> str:
    condition = clean(raw.get("condition") or "", 200).rstrip(".")
    only = f"Only if {condition}. " if condition else ""
    return clean(only + str(raw.get("reason") or ""), 500)


def asked_of(value: object) -> str:
    """A past set's request is the Engine's resolved object: show its occasion and window."""
    value = value if isinstance(value, dict) else {}
    return clean(" · ".join(str(value[k]) for k in ("occasion", "window") if value.get(k)), 200)


def outfit_of(raw: dict, items: dict[str, WardrobeItem]) -> SetOutfit:
    return SetOutfit(
        suggestion_id=int(raw.get("suggestion_id") or raw["id"]),
        rank=int(raw.get("rank") or 1),
        name=clean(raw.get("name") or "", 80),
        why=clean(raw.get("why") or "", 200),
        items=[items[i] for i in raw.get("item_ids") or [] if i in items],
        collage=collage_of(raw.get("collage")),
        worn=bool(raw.get("chosen_at")),
    )


def opinion_of(raw: dict) -> Opinion:
    return Opinion(
        requested_at=clean(raw.get("requested_at") or "", 40),
        verdict=verdict_of(raw.get("verdict")),
        agree=bool(raw.get("agree")),
        reason=reason_of(raw),
    )


class Wardrobe:
    def __init__(self, st):
        self.st = st
        # Today's set, so opening Today twice doesn't make the Engine choose twice.
        # shortcut: in memory, so a restart makes one more set.
        self.made: dict[tuple, OutfitSet] = {}
        self.making: dict[tuple, asyncio.Task] = {}  # so two opens ask the Engine once
        self.failed: dict[tuple, datetime] = {}

    async def engine(self, user):
        if user.role != "owner" or user.id is None:
            raise Refused(NOT_YOURS)
        st = self.st
        engine = factory.wardrobe(
            await st.sources.registry(), st.credentials, getattr(st, "fake_wardrobe", None)
        )
        if engine is None:
            raise ConnectorError("The Wardrobe Engine isn't connected.")
        return engine

    # --- settings ------------------------------------------------------------------------

    async def settings(self, user) -> dict:
        row = await self.st.routines.store.get(user.id, SETTINGS)
        return {**TOGGLES, **(row["config"] if row else {})}

    async def set_settings(self, user, patch: dict) -> dict:
        await self.engine(user)
        new = {
            **await self.settings(user),
            **{k: bool(v) for k, v in patch.items() if k in TOGGLES},
        }
        await self.st.routines.store.put(user.id, SETTINGS, True, new)
        return new

    # --- items ---------------------------------------------------------------------------

    async def items(self, user) -> tuple[list[WardrobeItem], bool]:
        engine = await self.engine(user)
        return [item_of(i) for i in await engine.catalogue()], engine.fake

    async def _by_id(self, engine) -> dict[str, WardrobeItem]:
        rows = await engine.catalogue("active,out,pending,retired,merged")
        return {i.id: i for i in map(item_of, rows)}

    async def patch(self, user, item_id: str, body: dict) -> WardrobeItem:
        return item_of(await (await self.engine(user)).patch(item_id, body))

    async def resolve(self, user, item_id: str, body: dict) -> WardrobeItem:
        return item_of(await (await self.engine(user)).resolve(item_id, body))

    async def sync(self, user) -> str:
        got = await (await self.engine(user)).sync()
        return clean(got.get("text") or "Synced.", 500)

    async def photo(self, user, item_id: str, kind: str) -> tuple[bytes, str]:
        return await (await self.engine(user)).photo(item_id, kind)

    async def collage(self, user, file: str) -> tuple[bytes, str]:
        return await (await self.engine(user)).collage(file)

    # --- outfits -------------------------------------------------------------------------

    async def _day(self, user, day: date) -> tuple[str, str, str]:
        """(plan, the matched event's kind, its time). Only the kind of a matching event leaves
        this method: other titles can be anything, health included."""
        plan = await self.st.office.planned(user.id, day) or ""
        events, _ = await events_of(self.st, user, day)
        for e in events:
            if found := EVENT_WORDS.search(e.title):
                # one that began on an earlier day has no start time today
                time = (
                    "" if e.all_day or clk.today(e.start) != day else f"{clk.local(e.start):%H:%M}"
                )
                return plan, found[1].lower(), time
        return plan, "", ""

    async def _set(self, engine, got: dict, title: str) -> OutfitSet:
        items = await self._by_id(engine)
        return OutfitSet(
            set_id=int(got["set_id"]),
            title=title,
            outfits=[outfit_of(o, items) for o in got.get("outfits") or []],
            text=clean(got.get("text") or "", 800) or NOTHING_NEW,
            demo=engine.fake,
        )

    def _title(self, day: date, parts: list[str]) -> str:
        name = "Today" if day == clk.today(self.st.clock()) else f"{day:%A}"
        return name + (f" · {', then '.join(parts)}" if parts else "")

    async def outfit(
        self, user, day: date, *, source: str, occasion: str = "", when: str = ""
    ) -> OutfitSet:
        """A new set from the Engine, which fetches its own weather. `occasion` is Arnav's own
        words; without them, the kind of a matching event, or the office plan. `when` is his too
        ("tomorrow night") and replaces the date."""
        engine = await self.engine(user)
        when = when.strip()[:40]
        other = other_day(when)
        # another day: today's plan and diary say nothing about it
        plan, event, time = ("", "", "") if other else await self._day(user, day)
        plan = plan if plan == "office" else ""  # a day at home or off calls for nothing
        asked = occasion.strip()[:200]
        body = {"occasion": asked or event or plan or "everyday", "source": source}
        body |= {"when": when} if when else {"date": day.isoformat()}
        now = f"{clk.local(self.st.clock()):%Y-%m-%d %H:%M}"
        if time and not asked and not when and f"{day.isoformat()} {time}" >= now:
            body["start"] = time
        got = await engine.outfits(body)
        parts = [p for p in (plan, f"{event} at {time}" if event and time else event) if p]
        title = capital(other) if other else self._title(day, parts)
        return await self._set(engine, got, title)

    async def another(self, user, set_id: int) -> OutfitSet:
        engine = await self.engine(user)
        got = await engine.another(set_id)
        other = other_day((got.get("request") or {}).get("when"))
        title = capital(other) if other else self._title(clk.today(self.st.clock()), [])
        made = await self._set(engine, got, title)
        for key, old in self.made.items():  # Today keeps showing the set he moved to
            if old.set_id == set_id and made.outfits:  # an empty one replaces nothing
                made.title = old.title
                self.made[key] = made
        return made

    async def due(self, user, day: date) -> bool:
        """Does a toggle say today calls for an outfit unasked? Never raises: the brief and Today
        go out without one."""
        if user.role != "owner":
            return False
        try:
            await self.engine(user)
            on = await self.settings(user)
            plan, event, _ = await self._day(user, day)
            return bool(
                on["every_morning"]
                or (on["office_days"] and plan == "office")
                or (on["before_events"] and event)
            )
        except Exception:  # boundary
            log.warning("Could not tell whether an outfit is due", exc_info=True)
            return False

    async def suggestion(self, user, day: date) -> OutfitSet | None:
        """Today's outfit, when one is due. Never raises, and never waits long: a slow Engine
        finishes in the background and the next open shows its answer."""
        if not await self.due(user, day):
            return None
        try:
            plan, event, _ = await self._day(user, day)
            key = (user.id, day, plan, event)
            if key in self.made:
                return self.made[key]
            if (at := self.failed.get(key)) and self.st.clock() - at < TRY_AGAIN:
                return None
            if key not in self.making:
                self.making[key] = asyncio.create_task(self._make(user, day, key))
            return await asyncio.wait_for(asyncio.shield(self.making[key]), TODAY_WAIT)
        except TimeoutError:
            return None
        except Exception:  # boundary
            log.warning("No outfit suggestion", exc_info=True)
            return None

    async def _make(self, user, day: date, key: tuple) -> OutfitSet | None:
        try:
            made = await self.outfit(user, day, source="today")
            self.made = {k: v for k, v in self.made.items() if k[1] == day} | {key: made}
            return made
        except Exception:  # boundary: a background task must not lose its error
            log.warning("No outfit suggestion", exc_info=True)
            self.failed[key] = self.st.clock()
            return None
        finally:
            self.making.pop(key, None)

    async def latest_set(self, user) -> dict | None:
        """The newest set with an outfit in it: the last one he was shown, wherever that was."""
        sets = await (await self.engine(user)).outfit_sets(limit=10)
        return next((s for s in sets if s.get("suggestions")), None)

    async def wear(
        self, user, *, suggestion_id: int | None = None, item_ids: list[str] | None = None
    ) -> None:
        engine = await self.engine(user)
        if suggestion_id is not None:
            await engine.wear({"suggestion_id": suggestion_id})
            return
        known = {i.id for i in map(item_of, await engine.catalogue("active,out"))}
        if not item_ids or not set(item_ids) <= known:
            raise Refused("Those aren't in your wardrobe.")
        await engine.wear({"item_ids": item_ids})

    # --- history -------------------------------------------------------------------------

    async def outfit_history(self, user) -> list[PastSet]:
        engine = await self.engine(user)
        items = await self._by_id(engine)
        return [
            PastSet(
                set_id=int(s["id"]),
                created_at=clean(s.get("created_at") or "", 40),
                request=asked_of(s.get("request")),
                source=clean(s.get("source") or "", 20),
                previous_set_id=s.get("previous_set_id"),
                outfits=[outfit_of(o, items) for o in s.get("suggestions") or []],
            )
            for s in await engine.outfit_sets()
        ]

    async def verdict_history(self, user) -> list[PastVerdict]:
        return [
            PastVerdict(
                id=int(c["id"]),
                created_at=clean(c.get("created_at") or "", 40),
                url=clean(c.get("url") or "", 500),
                note=clean(c.get("note") or "", 200),
                product_name=clean(c.get("product_name") or "", 120),
                first_verdict=verdict_of(c.get("first_verdict")),
                second_opinions=[opinion_of(o) for o in c.get("second_opinions") or []],
                decision=c.get("decision"),
            )
            for c in await (await self.engine(user)).buy_checks()
        ]

    # --- buy or skip ---------------------------------------------------------------------

    async def buy_check(self, user, url: str = "", image_urls: tuple[str, ...] = ()) -> BuyCheck:
        engine = await self.engine(user)
        body: dict = {"url": url} if url else {}
        if image_urls:
            body["image_urls"] = list(image_urls)
        got = await engine.buy_check(body)
        if got.get("status") != "ok":
            raise Refused(clean(got.get("text") or "", 300) or ASK_FOR_ONE)
        first = got.get("first_pass") or {}
        product = (got.get("candidate") or {}).get("product") or {}
        return BuyCheck(
            id=int(got["id"]),
            name=clean(product.get("name") or "This item", 120),
            verdict=verdict_of(first.get("verdict")),
            reason=reason_of(first),
            text=clean(got.get("text") or "", 800),
            demo=engine.fake,
        )

    async def second_opinion(self, user, check_id: int) -> Opinion:
        """Sends his profile and the shop's photos to a cloud model. Called only from a button
        route, never from a tool."""
        return opinion_of(await (await self.engine(user)).second_opinion(check_id))

    async def decide(self, user, check_id: int, decision: Literal["bought", "skipped"]) -> None:
        await (await self.engine(user)).decision(check_id, {"decision": decision})


def register(
    agent: Agent,
    wardrobe: Wardrobe,
    user,
    through,
    now: Callable[[], datetime],
    *,
    channel: str,
    dm: bool,
    private: Callable[[], None],
    show: Callable[[dict], None],
    message: str,
    images: tuple[str, ...],
) -> None:
    """`private` moves the turn to `yeti-private` before anything runs, so the Engine is asked
    once. A Discord channel others read (`discord` without `dm`) is told no item and gets no buy
    check. Second opinion, Bought and Skipped are buttons: there is no tool for them."""
    quiet = channel == "discord" and not dm

    async def get(occasion: str, another: bool, when: str) -> ToolResult:
        if another and (last := await wardrobe.latest_set(user)):
            got = await wardrobe.another(user, int(last["id"]))
        else:
            source = "discord" if channel == "discord" else "chat"
            got = await wardrobe.outfit(
                user, clk.today(now()), source=source, occasion=occasion, when=when
            )
        if quiet:
            return ToolResult(IN_APP, got.demo, private=True)
        show({"kind": "outfit", **got.model_dump(mode="json")})
        if channel == "discord" or not got.outfits:
            said = got.text
        else:
            said = f"{got.title}. " + " ".join(
                f"{o.rank}: {', '.join(i.name for i in o.items)}." for o in got.outfits
            )
        return ToolResult(said, got.demo, private=True)

    async def wear(number: int, names: list[str]) -> ToolResult:
        have, fake = await wardrobe.items(user)
        if number:
            last = await wardrobe.latest_set(user)
            chosen = [s for s in (last or {}).get("suggestions", []) if s.get("rank") == number]
            if not chosen:
                raise Refused("I haven't suggested an outfit with that number.")
            await wardrobe.wear(user, suggestion_id=int(chosen[0]["id"]))
        else:
            by_name = {i.name.lower(): i.id for i in have}
            if not names or any(n.strip().lower() not in by_name for n in names):
                raise Refused("Name the items as they are in the wardrobe.")
            await wardrobe.wear(user, item_ids=[by_name[n.strip().lower()] for n in names])
        return ToolResult("Noted as worn today.", fake, private=True)

    async def judge(url: str) -> ToolResult:
        # only a link he sent himself: a page or a tool result can't choose what the Engine fetches
        url = url if url in typed_links(message) else ""
        if not url and not images:
            raise Refused(ASK_FOR_ONE)
        got = await wardrobe.buy_check(user, url, images)
        show({"kind": "verdict", **got.model_dump(mode="json")})
        return ToolResult(f"{got.name}. {got.verdict}: {got.reason}", got.demo, private=True)

    @agent.tool_plain(
        name="get_outfit",
        description=(
            "An outfit from the asker's own wardrobe. `occasion` is what they said it is for, in "
            'their words. `when` only if they named a day or time ("tomorrow night"). '
            "`another` true when they want something else than the last."
        ),
    )
    async def get_outfit(occasion: str = "", another: bool = False, when: str = "") -> str:
        private()
        call = Call(
            "wardrobe", "GetOutfit", {"occasion": occasion, "another": another, "when": when}
        )
        return await through(call, lambda: get(occasion, another, when))

    @agent.tool_plain(
        name="log_worn",
        description=(
            "Note what the asker wore today: `number` of an outfit you suggested, or `items` by "
            "name."
        ),
    )
    async def log_worn(number: int = 0, items: list[str] | None = None) -> str:
        private()
        call = Call("wardrobe", "LogWorn", {"number": number, "items": items or []})
        return await through(call, lambda: wear(number, items or []))

    if quiet:
        return

    @agent.tool_plain(
        name="buy_check",
        description=(
            "Should the asker buy this? Pass the shop `url` from their message; an attached photo "
            "is passed on by itself. Judged at home against what they own."
        ),
    )
    async def buy_check(url: str = "") -> str:
        private()
        return await through(Call("wardrobe", "BuyCheck", {"url": url}), lambda: judge(url))
