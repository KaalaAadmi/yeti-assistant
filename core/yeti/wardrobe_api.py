"""`/v1/wardrobe`: Arnav's items, outfit, verdicts and when to suggest. Photos go up as base64 and
come down only through the owner-only photo route, never cached."""

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from yeti import clock as clk
from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.fake_wardrobe import Tags
from yeti.db import User
from yeti.mornings_api import member
from yeti.wardrobe import MAX_PHOTO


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


class Verdict(BaseModel):
    buy: bool
    why: str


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
    outfit: Outfit
    verdicts: list[Verdict]
    suggest: Suggest
    demo: bool


class Photo(BaseModel):
    photo: str = Field(max_length=MAX_PHOTO * 4 // 3 + 8)  # base64 of a JPEG or PNG


class NewItem(Photo):
    tags: Tags


class Worn(BaseModel):
    item_ids: list[str] = Field(min_length=1, max_length=12)


def _bytes(photo: str) -> bytes:
    try:
        return base64.b64decode(photo, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "That isn't a JPEG or PNG photo.") from None


def make_router(app) -> APIRouter:
    router = APIRouter(prefix="/v1/wardrobe")
    st = app.state

    def owner(user: Annotated[User, Depends(member)]) -> User:
        if user.role != "owner":
            raise HTTPException(403, "The wardrobe is Arnav's own.")
        return user

    Owner = Annotated[User, Depends(owner)]

    async def ask(call):
        try:
            return await call
        except Refused as err:
            raise HTTPException(400, str(err)) from err
        except ConnectorError as err:
            raise HTTPException(503, str(err)) from err

    @router.get("")
    async def screen(user: Owner, option: int = 0) -> WardrobeOut:
        items, demo = await ask(st.wardrobe.items(user))
        return WardrobeOut(
            items=items,
            outfit=await ask(st.wardrobe.outfit(user, clk.today(st.clock()), option=option)),
            verdicts=await ask(st.wardrobe.verdicts(user)),
            suggest=await st.wardrobe.settings(user),
            demo=demo,
        )

    @router.get("/items/{item_id}/photo")
    async def photo(item_id: str, user: Owner) -> Response:
        found = await ask(st.wardrobe.photo(user, item_id))
        if found is None:
            raise HTTPException(404, "No such item")
        return Response(
            found[0],
            media_type=found[1],
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )

    @router.post("/tags")
    async def tags(body: Photo, user: Owner) -> Tags:
        return await ask(st.wardrobe.tags(user, _bytes(body.photo)))

    @router.post("/items", status_code=201)
    async def add(body: NewItem, user: Owner) -> WardrobeItem:
        return await ask(st.wardrobe.add(user, _bytes(body.photo), body.tags))

    @router.patch("/items/{item_id}")
    async def retag(item_id: str, body: Tags, user: Owner) -> WardrobeItem:
        row = await ask(st.wardrobe.retag(user, item_id, body))
        if row is None:
            raise HTTPException(404, "No such item")
        return row

    @router.post("/worn", status_code=204)
    async def worn(body: Worn, user: Owner) -> None:
        await ask(st.wardrobe.wore(user, body.item_ids, clk.today(st.clock())))

    @router.post("/verdicts", status_code=201)
    async def verdict(body: Photo, user: Owner) -> Verdict:
        return await ask(st.wardrobe.verdict(user, _bytes(body.photo)))

    @router.patch("/settings")
    async def settings(body: SuggestPatch, user: Owner) -> Suggest:
        return await ask(st.wardrobe.set_settings(user, body.model_dump(exclude_none=True)))

    return router
