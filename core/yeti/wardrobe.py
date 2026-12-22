"""The wardrobe: what YETI asks the Wardrobe Engine, and the chat tools for it.

It is Arnav's alone: every method checks that. The Engine keeps the catalogue, photos and tags and
does the choosing; YETI keeps only what was worn and when to suggest. Only the fields in `FIELDS`
of anything the Engine says are passed on."""

import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel
from pydantic_ai import Agent

from yeti import clock as clk
from yeti.closing import BODY
from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, Refused, ToolResult
from yeti.connectors.fake_wardrobe import GROUPS, Tags
from yeti.connectors.news import clean
from yeti.day import events_of, weather_line_of
from yeti.policy import Call
from yeti.voice import DEMO

log = logging.getLogger("yeti.wardrobe")

NOT_YOURS = "The wardrobe is Arnav's own."
SETTINGS = "wardrobe"  # the row in the routine settings table; `/v1/routines` never lists it
TOGGLES = {"office_days": True, "before_events": True, "every_morning": False}
# App flows: "calendar events that call for one (a dinner, a wedding, an interview)"
EVENT_WORDS = re.compile(r"\b(dinner|wedding|interview)\b", re.I)
FIELDS = ("id", "name", "kind", "colour", "season", "formality")
RECENT_DAYS = 7
MAX_PHOTO = 8 * 1024 * 1024
MAGIC = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}
IN_APP = "Your outfit is in the app, on the Wardrobe screen."


class WardrobeItem(BaseModel):
    id: str
    name: str
    kind: str
    colour: str
    season: str
    formality: str
    group: str  # tops, trousers, shoes, layers or other: the screen's filters


class Outfit(BaseModel):
    title: str
    items: list[WardrobeItem]
    why: str
    demo: bool


def item_of(raw: dict) -> dict:
    row = {k: clean(raw.get(k), 40) for k in FIELDS}
    row["group"] = GROUPS.get(row["kind"].lower(), "other")
    return row


def media_type_of(photo: bytes) -> str:
    if len(photo) > MAX_PHOTO:
        raise Refused("That photo is too large. 8 MB at most.")
    for start, media_type in MAGIC.items():
        if photo.startswith(start):
            return media_type
    raise Refused("That isn't a JPEG or PNG photo.")


class OutfitLog(Protocol):
    async def add(self, owner: UUID, day: date, item_ids: list[str], suggested: bool) -> None: ...
    async def since(self, owner: UUID, day: date) -> list[tuple[date, list[str]]]: ...


class MemoryOutfits:
    def __init__(self):
        self.rows: list[tuple[UUID, date, list[str], bool]] = []

    async def add(self, owner, day, item_ids, suggested):
        self.rows.append((owner, day, list(item_ids), suggested))

    async def since(self, owner, day):
        return [(d, ids) for who, d, ids, _ in self.rows if who == owner and d >= day]


class PgOutfits:
    def __init__(self, pool):
        self.pool = pool

    async def add(self, owner, day, item_ids, suggested):
        await self.pool.execute(
            "INSERT INTO outfit_log (id, owner_id, worn_on, item_ids, suggested)"
            " VALUES ($1, $2, $3, $4, $5)",
            uuid4(), owner, day, item_ids, suggested,
        )  # fmt: skip

    async def since(self, owner, day):
        rows = await self.pool.fetch(
            "SELECT worn_on, item_ids FROM outfit_log WHERE owner_id = $1 AND worn_on >= $2",
            owner,
            day,
        )
        return [(r["worn_on"], list(r["item_ids"])) for r in rows]


class Wardrobe:
    def __init__(self, st, log_store: OutfitLog):
        self.st, self.log = st, log_store

    async def engine(self, user):
        if user.role != "owner" or user.id is None:
            raise Refused(NOT_YOURS)
        st = self.st

        async def look(prompt: str, photo: bytes, media_type: str) -> str:
            if st.chat.models is None:
                raise ConnectorError("No model is set up.")
            return await st.chat.models.look(prompt, photo, media_type)

        engine = factory.wardrobe(
            await st.sources.registry(), look, getattr(st, "fake_wardrobe", None)
        )
        if engine is None:
            raise ConnectorError("The Wardrobe Engine isn't connected.")
        return engine

    async def available(self, user) -> bool:
        try:
            await self.engine(user)
        except ConnectorError:
            return False
        return True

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

    # --- outfits -------------------------------------------------------------------------

    async def _day(self, user, day: date) -> tuple[str, str, str]:
        """(plan, the matched event's kind, its time). Only the kind of a matching event leaves
        this method: other titles can be anything, health included."""
        plan = await self.st.office.planned(user.id, day) or ""
        events, _ = await events_of(self.st, user, day)
        for e in events:
            if found := EVENT_WORDS.search(e.title):
                time = "" if e.all_day else f"{clk.local(e.start):%H:%M}"
                return plan, found[1].lower(), time
        return plan, "", ""

    async def outfit(self, user, day: date, *, option: int = 0, occasion: str = "") -> dict:
        engine = await self.engine(user)
        plan, event, time = await self._day(user, day)
        plan = plan if plan == "office" else ""  # a day at home or off calls for nothing
        asked = EVENT_WORDS.search(occasion)
        wear_for = asked[1].lower() if asked else event or plan
        recent = {
            i
            for _, ids in await self.log.since(user.id, day - timedelta(days=RECENT_DAYS))
            for i in ids
        }
        got = await engine.outfit(
            occasion=wear_for,
            weather=await weather_line_of(self.st, day),
            recent=recent,
            option=max(0, option),
        )
        items = {i["id"]: item_of(i) for i in await engine.items()}
        parts = [p for p in (plan, f"{event} at {time}" if event and time else event) if p]
        today = day == clk.today(self.st.clock())
        return {
            "title": f"{'Today' if today else f'{day:%A}'}"
            + (f" · {', then '.join(parts)}" if parts else ""),
            "items": [items[i] for i in got["items"] if i in items],
            "why": clean(got["why"], 200),
            "demo": engine.fake,
        }

    async def suggestion(self, user, day: date) -> dict | None:
        """The outfit YETI offers unasked, when a toggle says today calls for one. Never raises:
        a brief or the Today screen goes out without it."""
        if user.role != "owner":
            return None
        try:
            on = await self.settings(user)
            plan, event, _ = await self._day(user, day)
            due = (
                on["every_morning"]
                or (on["office_days"] and plan == "office")
                or (on["before_events"] and bool(event))
            )
            return await self.outfit(user, day) if due else None
        except Exception:  # boundary
            log.warning("No outfit suggestion", exc_info=True)
            return None

    async def wore(self, user, item_ids: list[str], day: date, *, suggested: bool = True) -> None:
        engine = await self.engine(user)
        known = {i["id"] for i in await engine.items()}
        if not item_ids or not set(item_ids) <= known:
            raise Refused("Those aren't in your wardrobe.")
        await engine.worn(item_ids)
        await self.log.add(user.id, day, item_ids, suggested)

    # --- items ---------------------------------------------------------------------------

    async def items(self, user) -> tuple[list[dict], bool]:
        engine = await self.engine(user)
        return [item_of(i) for i in await engine.items()], engine.fake

    async def photo(self, user, item_id: str) -> tuple[bytes, str] | None:
        return await (await self.engine(user)).photo(item_id)

    async def tags(self, user, photo: bytes) -> Tags:
        """What the Engine reads off a photo. Writes nothing."""
        engine = await self.engine(user)
        return await engine.tag(photo, media_type_of(photo))

    async def add(self, user, photo: bytes, tags: Tags) -> dict:
        engine = await self.engine(user)
        return item_of(await engine.add(photo, media_type_of(photo), tags))

    async def retag(self, user, item_id: str, tags: Tags) -> dict | None:
        row = await (await self.engine(user)).retag(item_id, tags)
        return item_of(row) if row else None

    async def verdict(self, user, photo: bytes) -> dict:
        engine = await self.engine(user)
        return await engine.verdict(photo, media_type_of(photo))

    async def verdicts(self, user) -> list[dict]:
        said = await (await self.engine(user)).verdicts()
        return [{"buy": bool(v["buy"]), "why": clean(v["why"], 200)} for v in said]


def line(outfit: dict) -> str:
    """One line for the brief. A reason that mentions a body or a size is left out: the brief is
    kept as a turn that a follow-up can replay to a cloud model."""
    names = ", ".join(i["name"] for i in outfit["items"])
    if BODY.search(names):
        return "Outfit: it's on the Wardrobe screen."
    why = "" if BODY.search(outfit["why"]) else f" {outfit['why']}"
    demo = f" {DEMO}" if outfit.get("demo") else ""
    return f"Outfit: {names}.{why}{demo}"


def register(
    agent: Agent,
    wardrobe: Wardrobe,
    user,
    through,
    now: Callable[[], datetime],
    *,
    quiet: bool,
    show: Callable[[dict], None],
) -> None:
    """`quiet`: a Discord channel others read, so no item is named there."""

    async def get(occasion: str, option: int) -> ToolResult:
        got = await wardrobe.outfit(user, clk.today(now()), option=option, occasion=occasion)
        if quiet:
            return ToolResult(IN_APP, got["demo"])
        show({"kind": "outfit", **got})
        names = ", ".join(i["name"] for i in got["items"])
        said = f"{got['title']}: {names}. {got['why']}"
        return ToolResult(said, got["demo"], private=bool(BODY.search(said)))

    async def wear(names: list[str]) -> ToolResult:
        have, fake = await wardrobe.items(user)
        by_name = {i["name"].lower(): i["id"] for i in have}
        missing = [n for n in names if n.strip().lower() not in by_name]
        if missing or not names:
            raise Refused("Name the items as they are in the wardrobe.")
        ids = [by_name[n.strip().lower()] for n in names]
        await wardrobe.wore(user, ids, clk.today(now()), suggested=False)
        return ToolResult("Noted as worn today.", fake)

    @agent.tool_plain(
        name="get_outfit",
        description=(
            "An outfit from the asker's own wardrobe for today. `occasion` is dinner, wedding or "
            "interview when they name one. `option` 1, 2, 3 asks for another choice."
        ),
    )
    async def get_outfit(occasion: str = "", option: int = 0) -> str:
        call = Call("wardrobe", "GetOutfit", {"occasion": occasion, "option": option})
        return await through(call, lambda: get(occasion, option))

    @agent.tool_plain(
        name="log_worn", description="Note that the asker wore these wardrobe items today."
    )
    async def log_worn(items: list[str]) -> str:
        return await through(Call("wardrobe", "LogWorn", {"items": items}), lambda: wear(items))
