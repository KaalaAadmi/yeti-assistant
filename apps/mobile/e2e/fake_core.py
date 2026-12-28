"""A stand-in for core, for the iOS Simulator and Maestro. FAKE DATA ONLY. No model, no database.

    cd core && uv run python ../apps/mobile/e2e/fake_core.py          (serves http://localhost:8000)

It answers the routes the phone's screens call, with one waiting front-door approval and a second
registered phone. It accepts any signature: this proves the screens, not core's check of the proof
(core's own tests do that). A chat reply streams slowly, with live status events over the socket, so a
flow can look at the status card while text arrives. A message containing "cutoff" ends cut off, one containing "fast" streams at once.
POST /__reset puts the seed back. /__reset?devices=0 keeps the registered phones, /__reset?approval=0 leaves nothing waiting.
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, Request, Response, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from yeti.connectors.fake_wardrobe import CATALOGUE, PENDING, png
from yeti.wardrobe import GROUPS

app = FastAPI()
# The web app (another origin, for screenshots) calls this too.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
USERS = [
    {"id": "1", "display_name": "Arnav Bhattacharya", "role": "owner"},
    {"id": "2", "display_name": "Marco", "role": "flatmate"},
    {"id": "3", "display_name": "Jess", "role": "guest"},
]
ME = {
    "id": "1", "display_name": "Arnav Bhattacharya", "role": "owner",
    "personality": "composed", "address": "sir", "discord_linked": True, "discord_name": "arnav#42", "via_tailscale": True,
}  # fmt: skip
state: dict = {}
sockets: list[WebSocket] = []


def seed(devices: bool = True, approval: bool = True) -> None:
    state["approval"] = None if not approval else {
        "id": "ap1", "summary": "Lock the front door", "category": "house", "area": "front door",
        "status": "pending", "requested_by": "2", "approver_id": None, "outcome": None, "result": None,
        "action": {
            "server": "home-assistant", "tool": "intent__HassTurnOn",
            "input": {"name": "front door"}, "device": "front door lock",
        },
        "expires_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
    }  # fmt: skip
    if devices:
        state["devices"] = [{"id": "dev-android", "platform": "android", "person": "Arnav", "yours": True, "status": "active"}]


seed()


@app.post("/__reset")
def reset(devices: int = 1, approval: int = 1):
    seed(bool(devices), bool(approval))
    return {"ok": True}


@app.get("/v1/dev/users")
def users():
    return USERS


@app.post("/v1/dev/sign-in", status_code=204)
def sign_in():
    return Response(status_code=204)


@app.get("/v1/me")
def me(request: Request):
    role = request.headers.get("x-dev-user", "owner")
    who = next((u for u in USERS if u["role"] == role), USERS[0])
    return {**ME, **who, "address": ME["address"] if who["role"] == "owner" else None}


@app.get("/v1/approvals")
def approvals():
    return [state["approval"]] if state["approval"] else []


@app.get("/v1/discord/link-requests")
def links():
    return []


@app.get("/v1/approvals/{approval_id}/device-challenge")
def challenge(approval_id: str, decision: str, device_id: str):
    return {"device_id": device_id, "nonce": uuid4().hex, "message": f"{approval_id}:{decision}", "expires_in": 120}


@app.post("/v1/approvals/{approval_id}/decision")
async def decision(approval_id: str, request: Request):
    body = await request.json()
    approved = body["decision"] == "approve"
    row = state["approval"] = {
        **state["approval"],
        "status": "approved" if approved else "rejected",
        "result": "The front door is locked." if approved else None,
    }
    return {"ran": approved, "approval": row}


@app.get("/v1/devices")
def devices(person: str | None = None):
    # core filters on the person's own phones; Arnav has the seeded Android phone, Marco an iPhone, Jess none
    if person in (None, "1"):
        return state["devices"]
    if person == "2":
        return [{"id": "dev-iphone", "platform": "ios", "person": "Marco", "yours": False, "status": "active"}]
    return []


@app.post("/v1/devices/approval-key")
async def register(request: Request):
    body = await request.json()
    row = {"id": f"dev-{uuid4().hex[:6]}", "platform": body["platform"], "person": "Arnav", "yours": True, "status": "active"}
    state["devices"].append(row)
    return row


@app.delete("/v1/devices/{device_id}", status_code=204)
def remove(device_id: str):
    state["devices"] = [d for d in state["devices"] if d["id"] != device_id]
    return Response(status_code=204)


@app.put("/v1/devices/{device_id}/push-token")
def set_push_token(device_id: str):
    return {"ok": True}


@app.delete("/v1/devices/{device_id}/push-token", status_code=204)
def drop_push_token(device_id: str):
    return Response(status_code=204)


@app.get("/v1/notices/settings")
def notice_settings():
    return [{"kind": "reminder", "channel": "phone"}, {"kind": "morning", "channel": "both"}]


# The wardrobe, from core's own made-up catalogue: generated pictures, never real photos.
def garment_of(row, **more):
    item_id, name, category, subtype, colour = row[:5]
    return {
        "id": item_id, "name": name, "category": category, "subtype": subtype, "colour": colour,
        "season": "all year", "formality": "casual", "group": GROUPS[category], "status": "active",
        "source": "album", "uncertain": [], "possible_same_as": None, "cutout": "ok", **more,
    }  # fmt: skip


COLOURS = {r[0]: r[-1] for r in CATALOGUE} | {r[0]: r[5] for r in PENDING}
GARMENTS = [garment_of(r) for r in CATALOGUE] + [
    garment_of(r, status="pending", possible_same_as=r[6], uncertain=["colour"]) for r in PENDING
]
OUTFIT = {
    "set_id": 1,
    "title": "Today · office, then dinner at 19:30",
    "outfits": [
        {"suggestion_id": 11, "rank": 1, "name": "Outfit 1",
         "why": "Rain about, so take the layer.",
         "items": [GARMENTS[n] for n in (0, 3, 6, 9)], "collage": "s1-1.png", "worn": False}
    ],
    "text": "1. Navy overshirt, Black knit, Dark chinos, White trainers",
    "demo": True,
}  # fmt: skip
VERDICT = {
    "id": 1, "name": "Green shell jacket", "verdict": "skip",
    "reason": "You already have a jacket like it.", "text": "Skip.", "demo": True,
}  # fmt: skip


@app.get("/v1/wardrobe")
def wardrobe():
    suggest = {"office_days": True, "before_events": True, "every_morning": False}
    return {"items": GARMENTS, "suggest": suggest, "demo": True}


@app.get("/v1/wardrobe/history")
def wardrobe_history():
    past = {
        "set_id": 1, "created_at": "2026-12-22T08:00:00Z", "request": "office", "source": "today",
        "previous_set_id": None, "outfits": [OUTFIT["outfits"][0] | {"worn": True}],
    }  # fmt: skip
    return {"outfit_sets": [past], "verdicts": []}


@app.post("/v1/wardrobe/outfits")
def wardrobe_outfit():
    return OUTFIT


@app.get("/v1/wardrobe/items/{item_id}/photo")
def garment(item_id: str):
    return Response(png(64, 64, [(12, 8, 52, 56, COLOURS[item_id])]), media_type="image/png")


@app.get("/v1/wardrobe/collages/{file}")
def collage(file: str):
    blocks = [
        (30 + (n % 2) * 130, 30 + (n // 2) * 160, 130 + (n % 2) * 130, 160 + (n // 2) * 160,
         COLOURS[i["id"]])
        for n, i in enumerate(OUTFIT["outfits"][0]["items"])
    ]  # fmt: skip
    return Response(png(290, 360, blocks), media_type="image/png")


ROUTINE_CARD = {
    "kind": "routine", "approval_id": "ap-r", "routine_id": "r-1", "mine": True, "approver": "Arnav",
    "summary": "“Wind down”, every day at 22:30: Floor Lamp off.",
    "definition": {
        "name": "Wind down", "trigger": {"type": "time", "at": "22:30", "offset_minutes": 0, "minutes_before": 0},
        "days": "every", "steps": [{"device": "Floor Lamp", "action": "off"}], "only_if_home": False,
    },
}  # fmt: skip


def card_for(message: str) -> dict | None:
    if "wear" in message:
        return {"kind": "outfit", **OUTFIT}
    if "buy" in message:
        return {"kind": "verdict", **VERDICT}
    if "every night" in message:
        soon = datetime.now(UTC) + timedelta(minutes=10)
        return {**ROUTINE_CARD, "expires_at": soon.isoformat()}
    return None


LUAS = {"mode": "luas", "route": "Red", "board": "08:30", "alight": "08:44", "live": True}
BUS = {"mode": "bus", "route": "39A", "board": "08:50", "alight": "09:02", "live": True}


@app.get("/v1/today")
def today():
    return {
        "leave_by": "08:24",
        "outfit": OUTFIT,
        "brief": {
            "text": "Good morning. You have 2 calendar events today.", "how": "template", "fake": True,
            "leave_by": "08:24", "ask": "", "legs": [LUAS, BUS], "running_late": None,
            "weather": {"at": "07:00", "temp": 9, "summary": "Partly cloudy", "low": 7, "high": 14,
                        "rain_mm": 0.4, "warning": "", "fake": True},
        },  # fmt: skip
        "office_week": {
            "week_start": "2026-10-12", "done": 2, "target": 3,
            "days": [{"day": f"2026-10-{12 + n}", "planned": "office" if n < 3 else "home",
                      "actual": "office" if n < 2 else None} for n in range(5)],
        },  # fmt: skip
        "reminders": ["Call dentist", "Pick up dry cleaning"],
        "shopping_open": 2,
    }


@app.put("/v1/office-days/{day}")
async def set_office_day(day: str, request: Request):
    body = await request.json()
    return {"day": day, "planned": body.get("planned"), "actual": body.get("actual")}


@app.get("/v1/home/rooms")
def rooms(request: Request):
    """Core's rooms_for already drops rooms this person may not enter. The fake does the same."""
    role = request.headers.get("x-dev-user", "owner")
    dev = lambda name, domain, state, area: {"name": name, "domain": domain, "state": state, "area": area}  # noqa: E731
    all_rooms = [
        {"id": "living-room", "ha_area_id": "living_room", "name": "Living Room", "private_to": None, "access": [],
         "devices": [dev("Floor Lamp", "light", "on", "Living Room"), dev("Desk Fan", "switch", "off", "Living Room"),
                     dev("Evening Warm", "scene", "scening", "Living Room")]},
        {"id": "kitchen", "ha_area_id": "kitchen", "name": "Kitchen", "private_to": None, "access": [],
         "devices": [dev("Ceiling Light", "light", "on", "Kitchen")]},
        {"id": "master-bed", "ha_area_id": "master_bed", "name": "Arnav's Bedroom", "private_to": ME["id"], "access": ["2"],
         "devices": [dev("Nightstand Lamp", "light", "off", "Arnav's Bedroom")]},
    ]  # fmt: skip
    return all_rooms if role == "owner" else [r for r in all_rooms if r["private_to"] is None]


@app.get("/v1/home/people")
def home_people():
    return [{"id": u["id"], "display_name": u["display_name"], "role": u["role"]} for u in USERS]


@app.post("/v1/home/actions")
async def home_action(request: Request):
    return {"text": "Done.", "fake": True, "waiting_approval": False}


def room_ref(room_id: str, private_to: str | None, access: list[str]) -> dict:
    return {"id": room_id, "ha_area_id": room_id, "name": "Kitchen", "private_to": private_to, "access": access}


@app.patch("/v1/home/rooms/{room_id}")
async def room_privacy(room_id: str, request: Request):
    return room_ref(room_id, (await request.json()).get("private_to"), [])


@app.put("/v1/home/rooms/{room_id}/access")
async def add_access(room_id: str, request: Request):
    return room_ref(room_id, ME["id"], [(await request.json()).get("user_id", "2")])


@app.delete("/v1/home/rooms/{room_id}/access/{person_id}")
def remove_access(room_id: str, person_id: str):
    return room_ref(room_id, ME["id"], [])


@app.get("/v1/lists")
def get_lists():
    return [
        {
            "id": "groceries",
            "name": "Groceries",
            "shared": True,
            "place": "Tesco Rialto",
            "items": [
                {"id": "item-1", "text": "Oat milk", "done": False},
                {"id": "item-2", "text": "Sourdough bread", "done": False},
                {"id": "item-3", "text": "Apples", "done": True},
            ],
        },
        {"id": "hardware", "name": "Hardware store", "shared": True, "items": [{"id": "item-4", "text": "AA batteries", "done": False}]},
    ]


@app.post("/v1/lists/{list_id}/items", status_code=201)
async def add_list_item(list_id: str, request: Request):
    return {"added": True}


@app.patch("/v1/lists/items/{item_id}")
async def patch_list_item(item_id: str, request: Request):
    body = await request.json()
    return {"done": body.get("done", True)}


@app.delete("/v1/lists/items/{item_id}")
def delete_list_item(item_id: str):
    return {"deleted": True, "waiting_approval": False}


@app.get("/v1/reminders")
def get_reminders():
    base = {"repeats": False, "place": None, "event": None, "for_house": False, "status": "scheduled",
            "mine": True, "created_by_you": True, "delivered_at": None}
    return [
        {**base, "id": "rem-1", "text": "Call mechanic for service", "due_at": "2026-10-15T15:00:00Z"},
        {**base, "id": "rem-2", "text": "Water the plants", "due_at": "2026-10-16T09:00:00Z", "repeats": True, "for_house": True},
        {**base, "id": "rem-3", "text": "Pick up the parcel", "due_at": None, "place": "Tesco Rialto", "event": "arrive"},
    ]


@app.post("/v1/reminders", status_code=201)
async def add_reminder(request: Request):
    body = await request.json()
    return {**get_reminders()[0], "id": f"rem-{uuid4().hex[:6]}", "text": body.get("text", "")}


@app.delete("/v1/reminders/{reminder_id}")
def delete_reminder(reminder_id: str):
    return get_reminders()[0]


@app.patch("/v1/reminders/{reminder_id}")
def act_on_reminder(reminder_id: str):
    return get_reminders()[0]


@app.get("/v1/timers")
def get_timers():
    return [{"id": "tm-1", "label": "Pasta timer", "seconds": 600, "due_at": (datetime.now(UTC) + timedelta(minutes=3)).isoformat()}]


@app.post("/v1/timers", status_code=201)
async def create_timer(request: Request):
    body = await request.json()
    due = datetime.now(UTC) + timedelta(seconds=body.get("seconds", 300))
    return {"id": f"tm-{uuid4().hex[:6]}", "label": body.get("label", "Timer"), "seconds": body.get("seconds", 300), "due_at": due.isoformat()}


@app.delete("/v1/timers/{timer_id}", status_code=204)
def delete_timer(timer_id: str):
    return Response(status_code=204)


def note(id_: str, title: str, body: str, scope: str, day: str) -> dict:
    stamp = f"{day}T09:00:00Z"
    return {"id": id_, "title": title, "body": body, "scope": scope, "mine": True, "can_delete": True, "created_at": stamp, "updated_at": stamp}


@app.get("/v1/notes")
def get_notes(request: Request):
    return [
        note("note-1", "Guest Wi-Fi Password", "Network: YETI-Home\nPass: 84920481", "shared", "2026-10-10"),
        note("note-2", "Secret Gift Ideas", "Arnav birthday wishlist...", "personal", "2026-10-11"),
    ]


@app.get("/v1/notes/{note_id}")
def get_note(note_id: str):
    return next((n for n in get_notes(None) if n["id"] == note_id), get_notes(None)[0])


@app.post("/v1/notes", status_code=201)
async def create_note(request: Request):
    body = await request.json()
    return note(f"note-{uuid4().hex[:6]}", body.get("title") or "", body.get("body", ""), body.get("scope", "personal"), "2026-10-12")


@app.patch("/v1/notes/{note_id}")
async def patch_note(note_id: str, request: Request):
    return {**get_note(note_id), **await request.json()}


@app.get("/v1/memories")
def get_memories(request: Request):
    return [
        {"id": "mem-1", "text": "Prefers oat milk in coffee", "data_class": "personal", "source": "Coffee order", "source_at": "2026-12-14"},
        {"id": "mem-2", "text": "Lock front door at 11 PM every night", "data_class": "personal", "source": None, "source_at": None},
        {"id": "mem-3", "text": "Has a physio appointment on Thursdays", "data_class": "private", "source": "Health chat", "source_at": "2026-12-10"},
    ]


@app.delete("/v1/memories/{memory_id}")
def delete_memory(memory_id: str):
    return {"forgotten": True}


@app.get("/v1/media/requests")
def media_requests():
    return {"requests": [
        {"id": 1, "title": "Arrival (2016)", "kind": "movie", "status": "available", "requested_by_name": "Arnav"},
        {"id": 2, "title": "Inception (2010)", "kind": "movie", "status": "approved", "requested_by_name": "Marco"},
        {"id": 3, "title": "Dune: Part Two", "kind": "movie", "status": "pending", "requested_by_name": "Marco"},
    ], "fake": True}


@app.get("/v1/media/downloads")
def media_downloads():
    return {"downloads": [{"title": "Inception (2010)", "progress": 82, "eta": "6m", "state": "downloading"}], "fake": True}


@app.get("/v1/media/space")
def media_space():
    gb = 1024**3
    return {"total_bytes": 4000 * gb, "used_bytes": 3550 * gb, "free_bytes": 450 * gb, "people": [], "delete_first": [], "fake": True}


@app.get("/v1/media/search")
def media_search(query: str = ""):
    return {"results": [{"title": f"Result for {query}", "kind": "movie", "ref": "tmdb:1"}]}


@app.post("/v1/media/requests", status_code=201)
async def create_media_request(request: Request):
    body = await request.json()
    row = {"id": 2, "title": body.get("ref", ""), "kind": body.get("kind", "movie"), "status": "requested", "requested_by_name": "Arnav"}
    return {"request": row, "fake": True}


@app.get("/v1/people")
def get_people():
    return [
        {**u, "email": None, "discord_linked": u["role"] != "guest", "discord_name": {"1": "arnav#42", "2": "marco.d"}.get(u["id"]), "grants": [], "version": "v1"}
        for u in USERS
    ]


@app.get("/v1/people/invites")
def get_invites():
    return [{"id": "i1", "display_name": "Priya's brother", "role": "guest", "grants": [], "expires_at": (datetime.now(UTC) + timedelta(hours=23)).isoformat()}]


@app.post("/v1/people/invites")
def add_invite():
    return {"approval_id": "n1"}


@app.post("/v1/people/invites/{invite_id}/link")
def invite_link(invite_id: str):
    from yeti.invites_api import qr_of

    url = "http://localhost:3000/join#demo-token"
    return {"url": url, "qr": qr_of(url)}


def rows():
    states = (("wardrobe", "fake"), ("home-assistant", "live"), ("tfi", "off (unreachable)"))
    return [{"name": n, "state": s, "host": "homelab", "connected": s == "live"} for n, s in states]


@app.get("/v1/services")
def get_services():
    found = [{"name": "Mealie", "box": "K8 Plus", "port": 9925}]
    return {"connectors": rows(), "found": found, "scan_available": True, "demo": True}


@app.get("/v1/system")
def get_system():
    checks = [{"name": n, "up": n != "Valkey"} for n in ("Database", "Valkey", "Model gateway")]
    backup = {"at": "2026-10-13T02:30:00Z", "ok": True, "step": None, "ok_at": "2026-10-13T02:30:00Z"}
    return {"checks": checks, "connectors": rows(), "backup": backup, "timetable": timetable()}


def timetable(checking=False):
    return {
        "mode": "live", "checking": checking, "result": "current", "dated": "2026-10-12",
        "version": None, "checked_at": "2026-10-13T02:30:00Z",
    }


@app.post("/v1/system/timetable/refresh")
def refresh_timetable():
    return timetable(checking=True)


@app.get("/v1/usage")
def get_usage():
    roles = [{"role": "yeti-fast", "turns": 41}, {"role": "yeti-private", "turns": 6}]
    return {
        "month": "2026-12", "turns": 47, "private_turns": 6, "roles": roles,
        "spend_usd": None, "budget_usd": None,
    }


@app.get("/v1/people/discord-blocks")
def discord_blocks():
    return [{"discord_id": "9", "discord_name": "sam#1234", "rejections": 3}]


@app.delete("/v1/people/discord-blocks/{discord_id}", status_code=204)
def clear_block(discord_id: str):
    return Response(status_code=204)


@app.delete("/v1/me/discord", status_code=204)
def unlink_me():
    return Response(status_code=204)


@app.patch("/v1/people/{person_id}")
async def patch_person(person_id: str, request: Request):
    return {"approval_id": "person-change"}


@app.get("/v1/history")
def get_history():
    entry = {"user_id": "1", "user_name": "Arnav", "channel": "phone", "data_class": None, "used_fake_data": False, "tool_calls": []}
    return [
        {**entry, "id": "cmd-1", "input_text": "Turn off living room lights", "reply_text": "Done", "status": "ok", "created_at": "2026-10-12T10:00:00Z"},
        {**entry, "id": "cmd-2", "input_text": "Lock the front door", "reply_text": "Waiting for approval", "status": "ok", "created_at": "2026-10-12T09:00:00Z"},
    ]


@app.get("/v1/proposals")
def get_proposals():
    return [
        {
            "id": "prop-1",
            "kind": "routine",
            "target_path": "routines/bedtime.yaml",
            "reason": "Adjust bedtime routine schedule by 30 minutes earlier",
            "status": "open",
            "created_at": "2026-10-12T09:00:00Z",
            "decided_at": None,
            "diff": "--- routine.yaml\n+++ routine.yaml\n- time: 23:00\n+ time: 22:30",
        }
    ]


@app.post("/v1/proposals/{proposal_id}/decision")
async def proposal_decision(proposal_id: str, request: Request):
    body = await request.json()
    status = "approved" if body.get("decision") == "approve" else "rejected"
    return {**get_proposals()[0], "id": proposal_id, "status": status, "decided_at": "2026-10-12T10:00:00Z"}


@app.get("/v1/health/connectors")
def connectors_health():
    return [
        {"name": "home-assistant", "state": "live", "host": "ha.local"},
        {"name": "sherpa", "state": "live (read-only)", "host": "sherpa.local"},
        {"name": "searxng", "state": "fake", "host": None},
        {"name": "met-eireann", "state": "off (unreachable)", "host": "met.ie"},
    ]


@app.get("/v1/routines")
def routines():
    return [
        {"name": "morning", "enabled": True, "config": {}},
        {"name": "bedtime", "enabled": True, "config": {}},
    ]


@app.patch("/v1/routines/{name}")
async def update_routine(name: str, request: Request):
    body = await request.json()
    return {"name": name, "enabled": body.get("enabled", True), "config": {}}


@app.get("/v1/connect/google")
def google():
    return {"configured": False, "connected": False, "needs_reconnect": False, "unreachable": False, "calendars": []}


@app.get("/v1/location/shares")
def shares():
    return {"shared_with": [], "could_share_with": []}


@app.post("/v1/events/ticket")
def ticket():
    return {"ticket": uuid4().hex}


@app.websocket("/v1/events")
async def events(ws: WebSocket):
    await ws.accept()
    sockets.append(ws)
    await ws.send_json({"type": "ready"})
    try:
        while True:
            await ws.receive_text()
    except Exception:
        pass
    finally:
        sockets.remove(ws)


async def tell(event: dict) -> None:
    for ws in list(sockets):
        try:
            await ws.send_json(event)
        except Exception:
            pass


def sse(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


@app.get("/v1/voice")
async def voice():
    return {"listen": True, "speak": False}


@app.post("/v1/voice/transcribe")
async def transcribe(request: Request):
    # says what arrived, so a run shows the phone really uploaded a recording
    body = await request.body()
    print(f"voice upload: {len(body)} bytes, {request.headers.get('content-type')}", flush=True)
    print(body[:200], flush=True)
    await asyncio.sleep(20)  # long enough to photograph "writing down what you said"
    return {"text": "turn off the living room lights", "duration_ms": 2000}


@app.post("/v1/chat")
async def chat(request: Request):
    body = await request.json()
    turn, cut = str(uuid4()), "cutoff" in body["message"].lower()
    conversation = body.get("conversation_id") or str(uuid4())
    reply = ("Here is the first part of a long answer, " if cut else "This is a slow reply, so the status card can be seen. ") + " ".join(
        f"Line {n} of the reply." for n in range(1, 25)
    )
    pace = 0.01 if "fast" in body["message"].lower() else 0.12  # "fast" in a message skips the wait
    if card_for(body["message"].lower()):
        reply, pace = "Here it is.", 0.01

    async def stream():
        status = {"type": "request.status", "turn_id": turn, "outcome": None}
        await tell({**status, "status": "thinking"})
        await asyncio.sleep(0.2 if pace < 0.1 else 1.5)
        await tell({**status, "status": "writing"})
        for word in reply.split(" "):
            yield sse("text", {"text": word + " "})
            await asyncio.sleep(pace)
        if card := card_for(body["message"].lower()):
            yield sse("card", card)
        await tell({**status, "status": "done", "outcome": "ok"})
        cited = [{"title": "Luas service updates", "url": "https://example.com/luas"}] if "web" in body["message"].lower() else []
        done = {"turn_id": turn, "conversation_id": conversation, "data_class": "public", "demo": True,
                "status": "ok", "cut_off": cut, "spoken": None, "sources": cited}  # fmt: skip
        yield sse("done", done)

    return StreamingResponse(stream(), media_type="text/event-stream")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
