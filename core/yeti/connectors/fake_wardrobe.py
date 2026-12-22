"""A stand-in Wardrobe Engine: a few made-up items with plain-colour pictures, never real photos.

The real Engine tags and picks with its own model routes and keeps the photos in Immich. Its API
contract isn't written yet, so there is no live adapter. This fake keeps the same shape: it tags a
photo through the `look` it is given (core's local-role guard) and picks from the request alone, so
core and the worker, each with their own fake, suggest the same outfit."""

import struct
import zlib
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, Field, ValidationError

from yeti.connectors.base import ConnectorError
from yeti.prompts import default_prompts, first_json

# (prompt, photo, media type) -> the model's answer
Look = Callable[[str, bytes, str], Awaitable[str]]

NEEDS_LOCAL = "I can't tag photos here: that needs a model that runs at home, and none is set up."


class Tags(BaseModel):
    """What a model may say about a photo. Bounded: words in a picture are not to be trusted."""

    kind: str = Field(min_length=1, max_length=30)
    colour: str = Field(min_length=1, max_length=30)
    season: str = Field("all year", max_length=30)
    formality: str = Field("casual", max_length=30)


def png(rgb: tuple[int, int, int], side: int = 48) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    rows = b"".join(b"\x00" + bytes(rgb) * side for _ in range(side))
    head = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


# id, name, kind, colour, season, formality, picture colour
CATALOGUE = (
    ("w1", "Navy overshirt", "overshirt", "navy", "spring/autumn", "smart casual", (31, 42, 86)),
    ("w2", "Olive bomber", "jacket", "olive", "winter", "casual", (85, 95, 50)),
    ("w3", "Black knit", "jumper", "black", "winter", "smart casual", (25, 25, 28)),
    ("w4", "Grey tee", "t-shirt", "grey", "all year", "casual", (140, 140, 145)),
    ("w5", "White oxford", "shirt", "white", "all year", "business", (232, 232, 228)),
    ("w6", "Dark chinos", "trousers", "navy", "all year", "smart casual", (45, 48, 66)),
    ("w7", "Charcoal trousers", "trousers", "charcoal", "all year", "business", (62, 62, 68)),
    ("w8", "Blue jeans", "jeans", "blue", "all year", "casual", (70, 100, 150)),
    ("w9", "White trainers", "shoes", "white", "all year", "casual", (240, 240, 238)),
    ("w10", "Suede boots", "shoes", "brown", "winter", "smart casual", (120, 86, 60)),
    ("w11", "Black loafers", "shoes", "black", "all year", "business", (20, 20, 22)),
    ("w12", "Rain jacket", "jacket", "green", "all year", "casual", (40, 100, 80)),
)

GROUPS = {
    "t-shirt": "tops", "shirt": "tops", "jumper": "tops", "hoodie": "tops",
    "jacket": "layers", "coat": "layers", "overshirt": "layers",
    "trousers": "trousers", "jeans": "trousers", "shorts": "trousers",
    "shoes": "shoes",
}  # fmt: skip


class FakeWardrobe:
    fake = True

    def __init__(self, look: Look):
        self.look = look
        self.rows = {
            i: {"id": i, "name": n, "kind": k, "colour": c, "season": s, "formality": f}
            for i, n, k, c, s, f, _ in CATALOGUE
        }
        self.photos = {row[0]: (png(row[6]), "image/png") for row in CATALOGUE}
        self.said: list[dict] = []  # verdicts, newest first

    async def items(self) -> list[dict]:
        return list(self.rows.values())

    async def photo(self, item_id: str) -> tuple[bytes, str] | None:
        return self.photos.get(item_id)

    async def outfit(
        self, *, occasion: str, weather: str, recent: set[str], option: int = 0
    ) -> dict:
        smart = occasion not in ("", "home")
        picked = []
        for group in ("layers", "tops", "trousers", "shoes"):
            choices = [i for i in self.rows.values() if GROUPS.get(i["kind"].lower()) == group]
            choices.sort(
                key=lambda i: (i["id"] in recent, smart and i["formality"].lower() == "casual")
            )  # stable: the catalogue's order otherwise
            if choices:
                picked.append(choices[option % len(choices)]["id"])
        wet = any(w in weather.lower() for w in ("rain", "drizzle", "shower"))
        why = "Rain about, so take the layer." if wet else "Easy to add or drop a layer."
        if smart:
            why += f" It works for {occasion}."
        return {"items": picked, "why": why}

    async def tag(self, photo: bytes, media_type: str) -> Tags:
        prompt = default_prompts().render("vision", {"task_type": "wardrobe"})
        try:
            said = first_json(await self.look(prompt, photo, media_type))
        except Exception as err:  # no local model, or it failed: never try another
            raise ConnectorError(NEEDS_LOCAL) from err
        if isinstance(said, dict) and said.get("error"):
            raise ConnectorError("One item on its own, please.")
        try:
            return Tags.model_validate(said)
        except ValidationError as err:
            raise ConnectorError("I couldn't read that photo. Try another.") from err

    async def add(self, photo: bytes, media_type: str, tags: Tags) -> dict:
        item_id = f"w{len(self.rows) + 1}"
        name = f"{tags.colour} {tags.kind}".capitalize()
        self.rows[item_id] = {"id": item_id, "name": name, **tags.model_dump()}
        self.photos[item_id] = (photo, media_type)
        return self.rows[item_id]

    async def retag(self, item_id: str, tags: Tags) -> dict | None:
        if item_id not in self.rows:
            return None
        row = self.rows[item_id]
        renamed = (row["kind"].lower(), row["colour"].lower()) != (
            tags.kind.lower(),
            tags.colour.lower(),
        )
        row.update(tags.model_dump())
        if renamed:
            row["name"] = f"{tags.colour} {tags.kind}".capitalize()
        return row

    async def worn(self, item_ids: list[str]) -> None:
        return None  # the real Engine keeps its own note; core's log is what YETI reads back

    async def verdict(self, photo: bytes, media_type: str) -> dict:
        seen = await self.tag(photo, media_type)
        same = sum(
            i["colour"].lower() == seen.colour.lower() and i["kind"].lower() == seen.kind.lower()
            for i in self.rows.values()
        )
        buy = same == 0
        why = (
            f"You have nothing like a {seen.colour} {seen.kind}."
            if buy
            else f"You already have {same} {seen.colour} {seen.kind}."
        )
        said = {"buy": buy, "why": why}
        self.said.insert(0, said)
        return said

    async def verdicts(self) -> list[dict]:
        return self.said[:5]
