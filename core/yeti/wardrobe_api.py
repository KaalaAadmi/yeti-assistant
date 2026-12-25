"""`/v1/wardrobe`: Arnav's items, outfits, history and buy checks, all read from the Wardrobe
Engine. No photo goes in; pictures come out only through these routes, never cached. Anyone else
gets a 404 before a route is reached (`owner_only`)."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from yeti import clock as clk
from yeti.auth import Caller, current_user, discord_caller
from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.wardrobe import FAILED, Missing
from yeti.db import User
from yeti.wardrobe import Opinion, OutfitSet, PastSet, PastVerdict, WardrobeItem

Word = Annotated[str, Field(min_length=1, max_length=60)]


class Suggest(BaseModel):
    office_days: bool
    before_events: bool
    every_morning: bool


class SuggestPatch(BaseModel):
    office_days: bool | None = None
    before_events: bool | None = None
    every_morning: bool | None = None


class WardrobeOut(BaseModel):
    items: list[WardrobeItem]
    suggest: Suggest
    demo: bool


class Tags(BaseModel):
    """His corrections. They win over what the Engine's model read."""

    name: Word | None = None
    category: Word | None = None
    subtype: Word | None = None
    colour: Word | None = None
    season: Word | None = None
    formality: Word | None = None


class ClothingPatch(BaseModel):
    overrides: Tags | None = None
    status: Literal["active", "back", "out", "retired"] | None = None
    cutout: Literal["use_crop", "redo"] | None = None


class Resolve(BaseModel):
    action: Literal["accept", "same", "discard"]
    target: Annotated[str, Field(max_length=40)] | None = None


class Synced(BaseModel):
    text: str


class Ask(BaseModel):
    occasion: str = Field("", max_length=200)


class Worn(BaseModel):
    suggestion_id: int | None = None
    item_ids: list[str] | None = Field(None, min_length=1, max_length=12)

    @model_validator(mode="after")
    def one_of_them(self):
        if (self.suggestion_id is None) == (self.item_ids is None):
            raise ValueError("Give a suggestion_id or item_ids.")
        return self


class History(BaseModel):
    outfit_sets: list[PastSet]
    verdicts: list[PastVerdict]


class Decision(BaseModel):
    decision: Literal["bought", "skipped"]


class DiscordBuyCheck(BaseModel):
    id: int
    action: Literal["second_opinion", "bought", "skipped"]


class Said(BaseModel):
    text: str


log = logging.getLogger("yeti.wardrobe")


async def ask(call):
    try:
        return await call
    except Missing as err:
        raise HTTPException(404, str(err)) from err
    except Refused as err:
        raise HTTPException(400, str(err)) from err
    except ConnectorError as err:
        raise HTTPException(503, str(err)) from err
    except KeyError as err:  # a reply without a field we read: some shapes are undocumented (Q65)
        log.warning("wardrobe reply had no %s", err)
        raise HTTPException(503, FAILED) from err


def _image(found: tuple[bytes, str]) -> Response:
    return Response(
        found[0],
        media_type=found[1],
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def said_of(opinion: Opinion) -> str:
    agrees = "Agrees" if opinion.agree else "Disagrees"
    return f"Second opinion: {opinion.verdict}. {agrees}. {opinion.reason}".strip()


def make_router(app) -> APIRouter:
    router = APIRouter()
    st = app.state
    Owner = Annotated[User, Depends(current_user)]  # `owner_only` has already turned others away
    base = "/v1/wardrobe"

    @router.get(base)
    async def screen(user: Owner) -> WardrobeOut:
        items, demo = await ask(st.wardrobe.items(user))
        return WardrobeOut(items=items, suggest=await st.wardrobe.settings(user), demo=demo)

    @router.post(f"{base}/sync")
    async def sync(user: Owner) -> Synced:
        return Synced(text=await ask(st.wardrobe.sync(user)))

    @router.patch(f"{base}/items/{{item_id}}")
    async def patch(item_id: str, body: ClothingPatch, user: Owner) -> WardrobeItem:
        return await ask(st.wardrobe.patch(user, item_id, body.model_dump(exclude_none=True)))

    @router.post(f"{base}/items/{{item_id}}/resolve")
    async def resolve(item_id: str, body: Resolve, user: Owner) -> WardrobeItem:
        return await ask(st.wardrobe.resolve(user, item_id, body.model_dump(exclude_none=True)))

    @router.get(f"{base}/items/{{item_id}}/photo", response_class=Response)
    async def photo(
        item_id: str, user: Owner, kind: Literal["cutout", "crop"] = "cutout"
    ) -> Response:
        return _image(await ask(st.wardrobe.photo(user, item_id, kind)))

    @router.get(f"{base}/collages/{{file}}", response_class=Response)
    async def collage(file: str, user: Owner) -> Response:
        return _image(await ask(st.wardrobe.collage(user, file)))

    @router.post(f"{base}/outfits")
    async def outfit(body: Ask, user: Owner) -> OutfitSet:
        day = clk.today(st.clock())
        return await ask(st.wardrobe.outfit(user, day, source="screen", occasion=body.occasion))

    @router.post(f"{base}/outfits/{{set_id}}/another")
    async def another(set_id: int, user: Owner) -> OutfitSet:
        return await ask(st.wardrobe.another(user, set_id))

    @router.post(f"{base}/worn", status_code=204)
    async def worn(body: Worn, user: Owner) -> None:
        await ask(st.wardrobe.wear(user, suggestion_id=body.suggestion_id, item_ids=body.item_ids))

    @router.get(f"{base}/history")
    async def history(user: Owner) -> History:
        return History(
            outfit_sets=await ask(st.wardrobe.outfit_history(user)),
            verdicts=await ask(st.wardrobe.verdict_history(user)),
        )

    @router.post(f"{base}/buy-checks/{{check_id}}/second-opinion")
    async def second_opinion(check_id: int, user: Owner) -> Opinion:
        """His tap, and only his: it sends his profile and the shop's photos to a cloud model."""
        return await ask(st.wardrobe.second_opinion(user, check_id))

    @router.post(f"{base}/buy-checks/{{check_id}}/decision", status_code=204)
    async def decision(check_id: int, body: Decision, user: Owner) -> None:
        await ask(st.wardrobe.decide(user, check_id, body.decision))

    @router.patch(f"{base}/settings")
    async def settings(body: SuggestPatch, user: Owner) -> Suggest:
        return await ask(st.wardrobe.set_settings(user, body.model_dump(exclude_none=True)))

    @router.post("/v1/discord/buy-check")
    async def discord_buy_check(
        body: DiscordBuyCheck, caller: Annotated[Caller, Depends(discord_caller)]
    ) -> Said:
        """A button under a buy check in a DM. The bot lets only the person the DM is with press
        it; core lets only Arnav."""
        if caller.user.role != "owner":
            raise HTTPException(404, "Not Found")
        if body.action == "second_opinion":
            return Said(text=said_of(await ask(st.wardrobe.second_opinion(caller.user, body.id))))
        await ask(st.wardrobe.decide(caller.user, body.id, body.action))
        return Said(text="Noted: bought." if body.action == "bought" else "Noted: skipped.")

    return router
