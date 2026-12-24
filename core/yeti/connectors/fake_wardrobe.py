"""A fake Wardrobe Engine that serves exactly the routes in `docs/wardrobe-engine-api.md`, so the
connector talks real HTTP to it (as with the fake Sherpa). Made-up clothes and generated pictures,
never real photos. State is in memory: one per app.

Each answer holds only fields that file lists ("Exact shapes")."""

import json
import struct
import zlib
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

CLEAR = (0, 0, 0, 0)

# id, name, category, subtype, colour, season, formality, picture colour
CATALOGUE = (
    ("L-001", "Navy overshirt", "layer", "overshirt", "navy", "spring/autumn", "smart casual", (31, 42, 86)),  # noqa: E501
    ("L-002", "Olive bomber", "layer", "jacket", "olive", "winter", "casual", (85, 95, 50)),
    ("L-003", "Rain jacket", "layer", "jacket", "green", "all year", "casual", (40, 100, 80)),
    ("T-001", "Black knit", "top", "jumper", "black", "winter", "smart casual", (25, 25, 28)),
    ("T-002", "Grey tee", "top", "t-shirt", "grey", "all year", "casual", (140, 140, 145)),
    ("T-003", "White oxford", "top", "shirt", "white", "all year", "business", (232, 232, 228)),
    ("B-001", "Dark chinos", "bottom", "trousers", "navy", "all year", "smart casual", (45, 48, 66)),  # noqa: E501
    ("B-002", "Charcoal trousers", "bottom", "trousers", "charcoal", "all year", "business", (62, 62, 68)),  # noqa: E501
    ("B-003", "Blue jeans", "bottom", "jeans", "blue", "all year", "casual", (70, 100, 150)),
    ("S-001", "White trainers", "shoes", "trainers", "white", "all year", "casual", (240, 240, 238)),  # noqa: E501
    ("S-002", "Suede boots", "shoes", "boots", "brown", "winter", "smart casual", (120, 86, 60)),
    ("S-003", "Black loafers", "shoes", "loafers", "black", "all year", "business", (20, 20, 22)),
)  # fmt: skip
# new from Immich, not yet accepted: (..., picture colour, the item it may be the same as)
PENDING = (
    ("T-004", "Rust tee", "top", "t-shirt", "rust", (170, 80, 40), None),
    ("L-004", "Green shell", "layer", "jacket", "green", (44, 104, 84), "L-003"),
)


def png(width: int, height: int, blocks: list[tuple[int, int, int, int, tuple]]) -> bytes:
    """An RGBA picture: transparent, with solid `(left, top, right, bottom, rgb)` blocks."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    rows = bytearray()
    for y in range(height):
        row = bytearray(bytes(CLEAR) * width)
        for left, top, right, bottom, rgb in blocks:
            if top <= y < bottom:
                row[left * 4 : right * 4] = bytes((*rgb, 255)) * (right - left)
        rows += b"\x00" + row
    head = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(bytes(rows)))
        + chunk(b"IEND", b"")
    )


def _item(item_id, name, category, subtype, colour, season, formality, **extra) -> dict:
    return {
        "id": item_id, "name": name, "category": category, "subtype": subtype, "colour": colour,
        "season": season, "formality": formality, "status": "active", "source": "album",
        "asset_id": f"asset-{item_id}", "confidence": 0.9, "uncertain": [],
        "possible_same_as": None, "merged_into": None, "cutout": "ok", **extra,
    }  # fmt: skip


def _error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status)


class OutfitRequest(BaseModel):
    """The Engine's body, from "The outfit request" in its API file. Extras are ignored."""

    occasion: str
    location: str = "Dublin"
    when: str | None = None
    date: str | None = None
    start: str | None = None
    end: str | None = None
    collages: int | None = None
    source: Literal["chat", "today", "brief", "screen", "discord"] = "chat"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class FakeWardrobe:
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.colours: dict[str, tuple] = {}
        for *row, rgb in CATALOGUE:
            self.items[row[0]] = _item(*row)
            self.colours[row[0]] = rgb
        for item_id, name, category, subtype, colour, rgb, same in PENDING:
            self.items[item_id] = _item(
                item_id, name, category, subtype, colour, "all year", "casual",
                status="pending", possible_same_as=same, uncertain=["colour"],
            )  # fmt: skip
            self.colours[item_id] = rgb
        self.cutting: set[str] = set()  # cut-outs the Engine makes after it has replied
        self.sets: list[dict] = []  # oldest first
        self.bare: set[int] = set()  # ranks that get no collage, as when the Engine's one failed
        self.wears: list[dict] = []
        self.checks: list[dict] = []
        self.log: list[tuple[str, str, dict | None]] = []  # (method, path, body) of every call
        routes = [
            ("GET", "/health", self._health),
            ("POST", "/sync", self._sync),
            ("GET", "/catalogue", self._catalogue),
            ("GET", "/items/{id}", self._item),
            ("PATCH", "/items/{id}", self._patch),
            ("POST", "/items/{id}/resolve", self._resolve),
            ("GET", "/items/{id}/photo", self._photo),
            ("GET", "/gaps", self._gaps),
            ("POST", "/outfits", self._outfits),
            ("POST", "/outfits/{set_id}/another", self._another),
            ("GET", "/outfit-sets", self._outfit_sets),
            ("POST", "/wears", self._wear),
            ("POST", "/buy-check", self._buy_check),
            ("POST", "/buy-check/{id}/second-opinion", self._second),
            ("POST", "/buy-check/{id}/decision", self._decision),
            ("GET", "/buy-checks", self._buy_checks),
            ("GET", "/files/collages/{file}", self._collage),
        ]
        self.asgi = Starlette(
            routes=[Route(path, self._logged(run), methods=[m]) for m, path, run in routes]
        )

    def _logged(self, run):
        async def handler(request: Request):
            raw = await request.body()
            body = json.loads(raw) if raw else None
            self.log.append((request.method, request.url.path, body))
            return run(request, body or {})

        return handler

    # --- items ---------------------------------------------------------------------------------

    def _health(self, request, body):
        return JSONResponse({"ok": True})

    def _sync(self, request, body):
        pending = [i for i, row in self.items.items() if row["status"] == "pending"]
        return JSONResponse(
            {"status": "ok", "photos": len(self.items), "added": [], "updated": [], "retired": [],
             "pending": pending, "fit_unknown": [], "gaps": [], "errors": [], "changed": False,
             "text": "Synced. Nothing new."}
        )  # fmt: skip

    def _catalogue(self, request, body):
        wanted = request.query_params.get("status", "active,out,pending").split(",")
        items = [i for i in self.items.values() if i["status"] in wanted]
        response = JSONResponse({"count": len(items), "items": items})
        for item_id in self.cutting:
            self.items[item_id]["cutout"] = "ok"
        self.cutting.clear()
        return response

    def _item(self, request, body):
        item = self.items.get(request.path_params["id"])
        return JSONResponse(item) if item else _error("unknown item", 404)

    def _patch(self, request, body):
        item = self.items.get(request.path_params["id"])
        if not item:
            return _error("unknown item", 404)
        item.update(body.get("overrides") or {})
        if status := body.get("status"):
            item["status"] = "active" if status == "back" else status
        if cutout := body.get("cutout"):
            if cutout == "redo":
                self.cutting.add(item["id"])
                cutout = "none"
            item["cutout"] = cutout
        return JSONResponse(item)

    def _resolve(self, request, body):
        item = self.items.get(request.path_params["id"])
        if not item:
            return _error("unknown item", 404)
        if item["status"] != "pending":
            return _error("not pending", 400)
        action = body.get("action")
        if action == "accept":
            item["status"] = "active"
        elif action == "discard":
            item["status"] = "retired"
        elif action == "same":
            target = body.get("target") or item["possible_same_as"]
            if target not in self.items:
                return _error("unknown item", 404)
            item.update(status="merged", merged_into=target)
        else:
            return _error("bad action", 400)
        return JSONResponse(item)

    def _photo(self, request, body):
        item_id = request.path_params["id"]
        if item_id not in self.items:
            return _error("unknown item", 404)
        rgb = self.colours[item_id]
        if request.query_params.get("kind") == "crop" or self.items[item_id]["cutout"] != "ok":
            block = (0, 0, 64, 64, rgb)  # the crop: no transparency (a PNG stands in for a JPEG)
        else:
            block = (12, 8, 52, 56, rgb)
        return Response(png(64, 64, [block]), media_type="image/png")

    def _gaps(self, request, body):
        return JSONResponse({"gaps": [], "text": "No gaps."})

    # --- outfits -------------------------------------------------------------------------------

    def _combos(self):
        by = {p: [i for i, r in self.items.items() if i[0] == p and r["status"] == "active"]
              for p in "LTBS"}  # fmt: skip
        if not (by["T"] and by["B"] and by["S"]):
            return
        n = max(len(v) for v in by.values())
        for shift in range(n):
            for k in range(n):
                yield [by[p][(k + i * shift) % len(by[p])] for i, p in enumerate("LTBS") if by[p]]

    def _make_set(self, asked: dict, source: str, previous: int | None, shown: set):
        fresh = []
        for combo in self._combos():
            if frozenset(combo) not in shown:
                fresh.append(combo)
                shown.add(frozenset(combo))
            if len(fresh) == 2:
                break
        set_id = len(self.sets) + 1
        outfits = [self._outfit(set_id, rank, combo) for rank, combo in enumerate(fresh, 1)]
        self.sets.append(
            {"id": set_id, "created_at": _now(), "request": asked, "source": source,
             "previous_set_id": previous, "suggestions": outfits, "chosen": {}}
        )  # fmt: skip
        names = "; ".join(
            f"{o['rank']}. " + ", ".join(self.items[i]["name"] for i in o["item_ids"])
            for o in outfits
        )
        text = names or "Nothing new left to suggest from what's in the wardrobe."
        return JSONResponse(
            {"set_id": set_id, "outfits": outfits, "text": text,
             "collages": [o["collage"] for o in outfits if o["collage"]],
             "request": {k: asked[k] for k in ("occasion", "location", "when", "date",
                                                "start", "end")},
             "weather": {"source": "forecast"}, "rejected": [], "dropped": []}
        )  # fmt: skip

    def _outfit(self, set_id: int, rank: int, combo: list[str]) -> dict:
        def one(prefix: str) -> str | None:
            return next((i for i in combo if i[0] == prefix), None)

        return {
            "suggestion_id": set_id * 10 + rank, "rank": rank, "name": f"Outfit {rank}",
            "top": one("T"), "layers": [i for i in combo if i[0] == "L"], "bottom": one("B"),
            "shoes": one("S"), "accessories": [], "styling": "", "needs": [],
            "why": "Easy to add or drop a layer.", "conditions": "",
            "items": {i: f"{i} {self.items[i]['name']}" for i in combo}, "item_ids": combo,
            "collage": None if rank in self.bare
            else f"http://wardrobe-engine:8000/files/collages/s{set_id}-{rank}.png",
        }  # fmt: skip

    def _outfits(self, request, body):
        try:
            got = OutfitRequest(**body)
        except ValidationError as err:
            return JSONResponse({"detail": err.errors(include_context=False)}, 422)
        day = got.date or datetime.now(UTC).date().isoformat()
        hours = f"{got.start or '09:00'}-{got.end or '23:00'}"
        asked = got.model_dump(include={"occasion", "location", "when", "date", "start", "end"})
        asked |= {"window": f"{got.when or day}, {hours}", "season": "winter"}
        worn = {frozenset(w["item_ids"]) for w in self.wears}
        return self._make_set(asked, got.source, None, worn)

    def _another(self, request, body):
        by_id = {str(s["id"]): s for s in self.sets}
        last = by_id.get(request.path_params["set_id"])
        if not last:
            return _error("unknown set", 404)
        shown, at = set(), last
        while at:
            shown |= {frozenset(o["item_ids"]) for o in at["suggestions"]}
            at = by_id.get(str(at["previous_set_id"]))
        return self._make_set(last["request"], last["source"], last["id"], shown)

    def _outfit_sets(self, request, body):
        limit = int(request.query_params.get("limit", 20))
        out = []
        for s in reversed(self.sets):
            suggestions = [
                {k: o[k] for k in ("rank", "name", "item_ids")}
                | {
                    "id": o["suggestion_id"],
                    "has_collage": o["collage"] is not None,
                    "chosen_at": s["chosen"].get(o["suggestion_id"]),
                }
                for o in s["suggestions"]
            ]
            listed = {k: s[k] for k in ("id", "created_at", "request", "source", "previous_set_id")}
            out.append(listed | {"suggestions": suggestions})
        return JSONResponse({"sets": out[:limit]})

    def _wear(self, request, body):
        item_ids = body.get("item_ids")
        if suggestion := body.get("suggestion_id"):
            found = [
                (s, o)
                for s in self.sets
                for o in s["suggestions"]
                if o["suggestion_id"] == suggestion
            ]
            if not found:
                return _error("unknown suggestion", 404)
            made, outfit = found[0]
            made["chosen"][suggestion] = _now()
            item_ids = outfit["item_ids"]
        if not item_ids or any(i not in self.items for i in item_ids):
            return _error("unknown item", 404)
        worn_on = body.get("date") or datetime.now(UTC).date().isoformat()
        row = {"id": len(self.wears) + 1, "worn_on": worn_on, "item_ids": item_ids}
        self.wears.append(row)
        return JSONResponse(row)

    def _collage(self, request, body):
        stem = request.path_params["file"].removesuffix(".png")
        outfit = next(
            (
                o
                for s in self.sets
                for o in s["suggestions"]
                if (o["collage"] or "").endswith(f"/{stem}.png")
            ),
            None,
        )
        if not outfit:
            return _error("unknown file", 404)
        blocks = [
            (20 + (n % 2) * 80, 20 + (n // 2) * 90, 80 + (n % 2) * 80, 90 + (n // 2) * 90,
             self.colours[i])
            for n, i in enumerate(outfit["item_ids"])
        ]  # fmt: skip
        return Response(png(180, 200, blocks), media_type="image/png")

    # --- buy or skip ---------------------------------------------------------------------------

    def _buy_check(self, request, body):
        if not (body.get("url") or body.get("image_urls") or body.get("images_b64")):
            return JSONResponse({"status": "need_images", "text": "Send a link or a photo."})
        check_id = len(self.checks) + 1
        first = {
            "verdict": "SKIP", "condition": "", "reason": "You already have a jacket like it.",
            "colourway": {"pick": "green",
                          "ranked": [{"colour": "green", "works": True, "note": ""}]},
            "decided_by": [{"check": "redundancy", "finding": "close to the rain jacket"}],
            "pairs": [{"items": ["B-001", "T-002"], "occasion": "casual"}],
            "redundant_with": ["L-003"], "fills_gap": None, "beats_it": None, "buy_instead": None,
            "unassessed_colours": [],
        }  # fmt: skip
        name = "Green shell jacket"
        self.checks.append(
            {"id": check_id, "created_at": _now(), "url": body.get("url"), "note": body.get("note"),
             "product_name": name, "first_verdict": first["verdict"],
             "second_opinions": [], "decision": None, "item_id": None}
        )  # fmt: skip
        candidate = {
            "source": "link" if body.get("url") else "photo", "colourways": ["green"],
            "fetch_status": "ok", "my_note": body.get("note"),
            "product": {"name": name, "brand": "Example", "offers": [], "material": "nylon"},
        }  # fmt: skip
        return JSONResponse(
            {"status": "ok", "id": check_id, "candidate": candidate, "notes": [],
             "first_pass": first, "pairs_check": {"valid_pairs": [], "dropped": [], "notes": []},
             "review": None, "second_opinion": "available", "text": f"Skip: {first['reason']}"}
        )  # fmt: skip

    def _check(self, request):
        return next((c for c in self.checks if str(c["id"]) == request.path_params["id"]), None)

    def _second(self, request, body):
        check = self._check(request)
        if not check:
            return _error("unknown check", 404)
        if not check["second_opinions"] or request.query_params.get("again") == "true":
            check["second_opinions"].append(
                {"requested_at": _now(), "verdict": "BUY", "agree": False}
            )
        latest = check["second_opinions"][-1]
        review = {
            "agree": latest["agree"], "verdict": latest["verdict"], "condition": "",
            "colourway": "", "reason": "It is warmer than the one you have.", "corrections": [],
        }  # fmt: skip
        return JSONResponse(
            {"id": check["id"], "requested_at": latest["requested_at"], "review": review,
             "text": "Buy: it is warmer than the one you have."}
        )  # fmt: skip

    def _decision(self, request, body):
        check = self._check(request)
        if not check:
            return _error("unknown check", 404)
        if body.get("decision") not in ("bought", "skipped"):
            return _error("bad decision", 400)
        check["decision"] = body["decision"]
        if body["decision"] != "bought":
            return JSONResponse({"decision": "skipped"})
        item_id = f"P-{check['id']:03}"
        self.items[item_id] = _item(
            item_id, check["product_name"], "layer", "jacket", body.get("colour") or "green",
            "all year", "casual", source="purchase", cutout="none",
        )  # fmt: skip
        self.colours[item_id] = (44, 104, 84)
        self.cutting.add(item_id)
        check["item_id"] = item_id
        return JSONResponse({"decision": "bought", "item": self.items[item_id]})

    def _buy_checks(self, request, body):
        limit = int(request.query_params.get("limit", 20))
        return JSONResponse({"checks": list(reversed(self.checks))[:limit]})
