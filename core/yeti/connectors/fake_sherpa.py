"""A fake Sherpa that keeps to `docs/sherpa-api.md`: the same paths, shapes, status codes and error
words. It is a small ASGI app, so the connector talks real HTTP to it (httpx2's
`ASGITransport`) and a contract mistake shows up as a failing test, not as a mock that agrees with
itself. State is in memory: one fake per app, so a request survives until "my requests"."""

import time
from collections.abc import Callable
from datetime import UTC, datetime

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from yeti.connectors.sherpa import KINDS

MEMORY_SECONDS = 30 * 60
OWNER_DISCORD_ID = 111  # with no `for`, Sherpa files a request as Arnav's
FORGOTTEN = "Search first, then request one of the results (or pass the same query again)."
STATUSES = ("requested", "downloading", "available", "failed", "deleted")

# (kind, ref, title, year, overview). Two films called Dune make an ambiguous title.
CATALOGUE = [
    ("movie", "movie:27205", "Inception", 2010, "A thief enters dreams to plant an idea."),
    ("movie", "movie:438631", "Dune", 2021, "A duke's son takes on the desert planet Arrakis."),
    ("movie", "movie:841", "Dune", 1984, "David Lynch's version of the same story."),
    ("movie", "movie:603", "The Matrix", 1999, "A hacker learns what the world really is."),
    ("movie", "movie:329865", "Arrival", 2016, "A linguist is asked to talk to visitors."),
    ("series", "series:95396", "Severance", 2022, "Office workers split their memories in two."),
    ("series", "series:94605", "Arcane", 2021, "Two sisters on opposite sides of a city's war."),
    ("anime", "anime:154587", "Frieren", 2023, "An elf mage looks back after the hero's death."),
    ("music", "music:ok-computer", "OK Computer", 1997, "Radiohead's third album."),
    ("book", "book:dune", "Dune", 1965, "Frank Herbert's desert planet novel."),
    ("book", "book:hail-mary", "Project Hail Mary", 2021, "A teacher wakes alone on a ship."),
    ("comic", "comic:saga", "Saga", 2012, "Two soldiers from enemy worlds run away together."),
    ("manga", "manga:berserk", "Berserk", 1989, "A mercenary's long fight with fate."),
]
APP = {
    "movie": "seerr",
    "series": "seerr",
    "anime": "seerr",
    "music": "lidarr",
    "book": "readarr",
    "comic": "kapowarr",
    "manga": "kapowarr",
}
GB = 1_000_000_000


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _bad(message: str) -> JSONResponse:
    return JSONResponse({"error": f"bad request: {message}"}, 400)


class FakeSherpa:
    def __init__(self, token: str, clock: Callable[[], float] = time.time):
        self.token = token
        self.clock = clock
        self.rows: list[dict] = []
        self._seen: dict[str, tuple[float, dict]] = {}  # ref -> (when, result)
        self.asgi = Starlette(
            routes=[
                Route("/health", self._health),
                Route("/v1/search", self._search),
                Route("/v1/request", self._request, methods=["POST"]),
                Route("/v1/requests", self._requests),
                Route("/v1/downloads", self._downloads),
                Route("/v1/space", self._space),
            ]
        )
        self._seed()

    # --- seed ---------------------------------------------------------------------------------

    def _seed(self) -> None:
        self._add("movie:27205", status="available", who=(222, "Priya", None), size=8 * GB)
        self._add("series:94605", status="downloading", who=(333, "Marco", None), size=20 * GB)
        self._add(
            "series:95396", status="available", who=(OWNER_DISCORD_ID, "Arnav", None), size=40 * GB
        )

    def _add(self, ref: str, *, status: str, who: tuple, size: int = 0) -> dict:
        kind, _, title, year, overview = next(c for c in CATALOGUE if c[1] == ref)
        discord_id, name, yeti_user_id = who
        row = {
            "id": len(self.rows) + 1,
            "kind": kind,
            "title": title,
            "year": year,
            "app": APP[kind],
            "app_ref": ref,
            "details": {"subtitle": "", "image": f"https://image.example/{ref}.jpg"},
            "requested_by": discord_id,
            "requested_by_name": name,
            "yeti_user_id": yeti_user_id,
            "source": "yeti" if yeti_user_id else "discord",
            "status": status,
            "size_bytes": size if status == "available" else 0,
            "requested_at": _now(),
            "available_at": _now() if status == "available" else None,
            "announced_at": None,
            "deleted_at": None,
            "last_checked_at": None,
            "already_tracked": False,
        }
        self.rows.append(row)
        return row

    def make_available(self, request_id: int, size: int = 2 * GB) -> None:
        """For tests: the download finished."""
        row = next(r for r in self.rows if r["id"] == request_id)
        row.update(status="available", available_at=_now(), size_bytes=size)

    # --- the contract -------------------------------------------------------------------------

    def _unauthorised(self, request: Request) -> JSONResponse | None:
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return JSONResponse({"error": "unauthorised"}, 401)
        return None

    async def _health(self, request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    def _tracked(self, ref: str) -> dict | None:
        return next(
            (r for r in self.rows if r["app_ref"] == ref and r["status"] != "deleted"), None
        )

    def _find(self, kind: str, text: str) -> list[dict]:
        found = []
        for k, ref, title, year, overview in CATALOGUE:
            if k == kind and text.lower() in title.lower():
                found.append(
                    {
                        "kind": k,
                        "ref": ref,
                        "title": title,
                        "year": year,
                        "subtitle": "",
                        "overview": overview,
                        "image": f"https://image.example/{ref}.jpg",
                        "in_library": self._tracked(ref) is not None,
                        "display": f"{title} ({year})",
                    }
                )
        return found

    async def _search(self, request: Request) -> JSONResponse:
        if bad := self._unauthorised(request):
            return bad
        kind, text = request.query_params.get("kind", ""), request.query_params.get("q", "").strip()
        if kind not in KINDS:
            return _bad("kind must be one of " + ", ".join(KINDS))
        if not text:
            return _bad("q is required")
        results = self._find(kind, text)
        for r in results:
            self._seen[r["ref"]] = (self.clock(), r)
        return JSONResponse({"results": results})

    def _remembered(self, ref: str) -> dict | None:
        seen = self._seen.get(ref)
        return seen[1] if seen and self.clock() - seen[0] <= MEMORY_SECONDS else None

    async def _request(self, request: Request) -> JSONResponse:
        if bad := self._unauthorised(request):
            return bad
        try:
            body = await request.json()
        except ValueError:
            return _bad("body must be JSON")
        if not isinstance(body, dict):
            return _bad("body must be an object")
        kind, ref = body.get("kind"), body.get("ref")
        if kind not in KINDS:
            return _bad("kind must be one of " + ", ".join(KINDS))
        if not isinstance(ref, str) or not ref:
            return _bad("ref is required")
        if kind == "book" and body.get("format") not in ("ebook", "audiobook"):
            return _bad("format must be ebook or audiobook")
        if kind != "book" and body.get("format") is not None:
            return _bad("format is only for books")
        who = body.get("for")
        if who is None:
            discord_id, name, yeti_user_id = OWNER_DISCORD_ID, "Arnav", None
        else:
            if not isinstance(who, dict) or not who.get("name"):
                return _bad("for.name is required")
            if not (who.get("yeti_user_id") or who.get("discord_id")):
                return _bad("for needs yeti_user_id or discord_id")
            if who.get("discord_id") is not None and not isinstance(who["discord_id"], int):
                return _bad("for.discord_id must be a number")
            discord_id, name = who.get("discord_id"), str(who["name"])
            yeti_user_id = str(who["yeti_user_id"]) if who.get("yeti_user_id") else None

        item = self._remembered(ref)
        if item is None and (query := body.get("query")):
            item = next((r for r in self._find(kind, str(query)) if r["ref"] == ref), None)
        if item is None:
            return JSONResponse({"error": FORGOTTEN}, 422)
        if first := self._tracked(ref):  # ponytail: a repeat is always a 422 (Q37)
            return JSONResponse(
                {
                    "error": f"{item['display']} was already requested by "
                    f"{first['requested_by_name']}."
                },
                422,
            )
        row = self._add(ref, status="requested", who=(discord_id, name, yeti_user_id))
        row["source"] = "yeti"
        return JSONResponse({"request": row}, 201)

    async def _requests(self, request: Request) -> JSONResponse:
        if bad := self._unauthorised(request):
            return bad
        q = request.query_params
        rows = list(reversed(self.rows))
        if q.get("yeti_user_id"):
            rows = [r for r in rows if r["yeti_user_id"] == q["yeti_user_id"]]
        elif q.get("discord_id"):
            if not q["discord_id"].isdigit():
                return _bad("discord_id must be a number")
            rows = [r for r in rows if r["requested_by"] == int(q["discord_id"])]
        limit = int(q["limit"]) if q.get("limit", "").isdigit() else 25
        return JSONResponse({"requests": rows[:limit]})

    async def _downloads(self, request: Request) -> JSONResponse:
        if bad := self._unauthorised(request):
            return bad
        going = [
            {
                "app": r["app"],
                "title": r["title"],
                "progress": 42,
                "eta": "00:12:30",
                "state": "downloading",
            }
            for r in self.rows
            if r["status"] == "downloading"
        ]
        return JSONResponse({"downloads": going})

    async def _space(self, request: Request) -> JSONResponse:
        if bad := self._unauthorised(request):
            return bad
        mine = [r for r in self.rows if r["status"] == "available"]
        people: dict[tuple, dict] = {}
        for r in mine:
            p = people.setdefault(
                (r["requested_by"], r["requested_by_name"]),
                {
                    "requested_by": r["requested_by"],
                    "requested_by_name": r["requested_by_name"],
                    "items": 0,
                    "bytes": 0,
                },
            )
            p["items"] += 1
            p["bytes"] += r["size_bytes"]
        used = sum(r["size_bytes"] for r in mine)
        # Other people's items first, then Arnav's. Oldest first, then largest.
        order = sorted(
            mine,
            key=lambda r: (
                r["requested_by"] == OWNER_DISCORD_ID,
                r["requested_at"],
                -r["size_bytes"],
            ),
        )
        return JSONResponse(
            {
                "total_bytes": 1000 * GB,
                "used_bytes": used,
                "free_bytes": 1000 * GB - used,
                "people": list(people.values()),
                "delete_first": [
                    {**r, "is_owner": r["requested_by"] == OWNER_DISCORD_ID} for r in order
                ],
            }
        )
