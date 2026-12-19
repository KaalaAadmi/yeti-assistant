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
from fastapi.responses import StreamingResponse

app = FastAPI()
USERS = [
    {"id": "1", "display_name": "Arnav Bhattacharya", "role": "owner"},
    {"id": "2", "display_name": "Marco", "role": "flatmate"},
    {"id": "3", "display_name": "Jess", "role": "guest"},
]
ME = {
    "id": "1", "display_name": "Arnav Bhattacharya", "role": "owner",
    "personality": "composed", "address": "sir", "discord_linked": True,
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
def devices():
    return state["devices"]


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


@app.put("/v1/devices/{device_id}/push-token", status_code=204)
@app.delete("/v1/devices/{device_id}/push-token", status_code=204)
def push_token(device_id: str):
    return Response(status_code=204)


@app.get("/v1/notices/settings")
def notice_settings():
    return [{"kind": "reminder", "channel": "phone"}, {"kind": "morning", "channel": "both"}]


@app.get("/v1/today")
def today():
    return {
        "leave_by": "08:24",
        "brief": {
            "text": "Good morning. You have 2 calendar events today. Met Éireann reports partly cloudy conditions in Dublin.",
            "leave_by": "08:24",
            "legs": ["Walk to bus stop", "Route 39A to city centre"],
            "weather": "14° · Partly cloudy",
            "weather_sub": "High 16° · Low 9°",
            "running_late": False,
        },
        "office_week": {
            "week_start": "2026-10-12",
            "done": 2,
            "target": 3,
            "days": [
                {"day": "2026-10-12", "planned": "office", "actual": "office"},
                {"day": "2026-10-13", "planned": "office", "actual": "office"},
                {"day": "2026-10-14", "planned": "office", "actual": None},
                {"day": "2026-10-15", "planned": "home", "actual": None},
                {"day": "2026-10-16", "planned": "home", "actual": None},
            ],
        },
        "reminders": ["Call dentist", "Pick up dry cleaning"],
        "shopping_open": 2,
    }


@app.put("/v1/office-days/{day}")
def set_office_day(day: str, request: Request):
    return {"success": True, "day": day}


@app.get("/v1/home/rooms")
def rooms(request: Request):
    role = request.headers.get("x-dev-user", "owner")
    all_rooms = [
        {
            "id": "living-room",
            "name": "Living Room",
            "is_private": False,
            "devices": [
                {"id": "lamp-1", "name": "Floor Lamp", "domain": "light", "state": "on", "brightness": 80},
                {"id": "switch-1", "name": "Desk Fan", "domain": "switch", "state": "off"},
                {"id": "scene-1", "name": "Evening Warm", "domain": "scene", "state": "scening"},
            ],
        },
        {
            "id": "kitchen",
            "name": "Kitchen",
            "is_private": False,
            "devices": [
                {"id": "k-light", "name": "Ceiling Light", "domain": "light", "state": "on", "brightness": 100},
            ],
        },
        {
            "id": "master-bed",
            "name": "Arnav's Bedroom",
            "is_private": True,
            "owner_id": "1",
            "devices": [
                {"id": "bed-light", "name": "Nightstand Lamp", "domain": "light", "state": "off"},
            ],
        },
    ]
    if role != "owner":
        return [r for r in all_rooms if not r.get("is_private")]
    return all_rooms


@app.post("/v1/home/actions")
async def home_action(request: Request):
    return {"success": True}


@app.get("/v1/lists")
def get_lists():
    return [
        {
            "id": "groceries",
            "name": "Groceries",
            "items": [
                {"id": "item-1", "text": "Oat milk", "done": False},
                {"id": "item-2", "text": "Sourdough bread", "done": False},
                {"id": "item-3", "text": "Apples", "done": True},
            ],
        },
        {"id": "hardware", "name": "Hardware store", "items": [{"id": "item-4", "text": "AA batteries", "done": False}]},
    ]


@app.post("/v1/lists/{list_id}/items")
async def add_list_item(list_id: str, request: Request):
    body = await request.json()
    return {"id": f"item-{uuid4().hex[:6]}", "text": body.get("text", ""), "done": False}


@app.patch("/v1/lists/items/{item_id}")
async def patch_list_item(item_id: str, request: Request):
    body = await request.json()
    return {"id": item_id, "done": body.get("done", True)}


@app.delete("/v1/lists/items/{item_id}", status_code=204)
def delete_list_item(item_id: str):
    return Response(status_code=204)


@app.get("/v1/reminders")
def get_reminders():
    return [
        {"id": "rem-1", "text": "Call mechanic for service", "due_at": "2026-10-15T15:00:00Z", "status": "pending"},
        {"id": "rem-2", "text": "Water the plants", "due_at": "2026-10-16T09:00:00Z", "status": "pending"},
    ]


@app.post("/v1/reminders")
async def add_reminder(request: Request):
    body = await request.json()
    return {"id": f"rem-{uuid4().hex[:6]}", "text": body.get("text", ""), "status": "pending"}


@app.delete("/v1/reminders/{reminder_id}", status_code=204)
def delete_reminder(reminder_id: str):
    return Response(status_code=204)


@app.get("/v1/timers")
def get_timers():
    return [
        {"id": "tm-1", "label": "Pasta timer", "seconds_left": 180, "total_seconds": 600, "running": True},
    ]


@app.post("/v1/timers")
async def create_timer(request: Request):
    body = await request.json()
    return {"id": f"tm-{uuid4().hex[:6]}", "label": body.get("label", "Timer"), "seconds_left": body.get("seconds", 300), "total_seconds": body.get("seconds", 300), "running": True}


@app.delete("/v1/timers/{timer_id}", status_code=204)
def delete_timer(timer_id: str):
    return Response(status_code=204)


@app.get("/v1/notes")
def get_notes(request: Request):
    return [
        {"id": "note-1", "title": "Guest Wi-Fi Password", "body": "Network: YETI-Home\nPass: 84920481", "scope": "shared", "is_shared": True, "updated_at": "2026-10-10"},
        {"id": "note-2", "title": "Secret Gift Ideas", "body": "Arnav birthday wishlist...", "scope": "personal", "is_shared": False, "updated_at": "2026-10-11"},
    ]


@app.post("/v1/notes")
async def create_note(request: Request):
    body = await request.json()
    return {"id": f"note-{uuid4().hex[:6]}", "title": body.get("title", ""), "body": body.get("body", ""), "scope": body.get("scope", "personal"), "updated_at": datetime.now(UTC).isoformat()}


@app.get("/v1/notes/{note_id}")
def get_note(note_id: str):
    return {"id": note_id, "title": "Guest Wi-Fi Password", "body": "Network: YETI-Home\nPass: 84920481", "scope": "shared", "is_shared": True, "updated_at": "2026-10-10"}


@app.put("/v1/notes/{note_id}")
async def update_note(note_id: str, request: Request):
    body = await request.json()
    return {"id": note_id, **body, "updated_at": datetime.now(UTC).isoformat()}


@app.delete("/v1/notes/{note_id}", status_code=204)
def delete_note(note_id: str):
    return Response(status_code=204)


@app.get("/v1/memories")
def get_memories(request: Request):
    return [
        {"id": "mem-1", "text": "Prefers oat milk in coffee", "category": "preference", "created_at": "2026-09-01"},
        {"id": "mem-2", "text": "Lock front door at 11 PM every night", "category": "home", "created_at": "2026-09-10"},
    ]


@app.post("/v1/memories")
async def add_memory(request: Request):
    body = await request.json()
    return {"id": f"mem-{uuid4().hex[:6]}", "text": body.get("text", ""), "category": body.get("category", "preference"), "created_at": datetime.now(UTC).isoformat()}


@app.delete("/v1/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: str):
    return Response(status_code=204)


@app.get("/v1/media/requests")
def media_requests():
    return [{"id": "req-1", "title": "Dune: Part Two", "status": "approved", "year": 2024, "type": "movie"}]


@app.get("/v1/media/downloads")
def media_downloads():
    return [{"id": "dl-1", "title": "Inception (2010)", "progress": 82, "status": "downloading", "speed": "12.4 MB/s"}]


@app.get("/v1/media/space")
def media_space():
    return {"free_gb": 450, "total_gb": 4000, "delete_first": []}


@app.get("/v1/media/search")
def media_search(query: str = ""):
    return [{"id": "res-1", "title": f"Result for {query}", "year": 2024, "type": "movie"}]


@app.post("/v1/media/requests")
async def create_media_request(request: Request):
    body = await request.json()
    return {"id": f"req-{uuid4().hex[:6]}", "title": body.get("title", ""), "status": "pending"}


@app.get("/v1/people")
def get_people():
    return USERS


@app.get("/v1/people/{person_id}")
def get_person(person_id: str):
    who = next((u for u in USERS if u["id"] == person_id), USERS[0])
    return {**who, "personality": "composed", "address": "sir" if who["role"] == "owner" else None, "discord_linked": True}


@app.patch("/v1/people/{person_id}")
async def patch_person(person_id: str, request: Request):
    body = await request.json()
    return {"id": person_id, **body}


@app.get("/v1/history")
def get_history():
    return [
        {"id": "cmd-1", "text": "Turn off living room lights", "status": "ok", "timestamp": "12 mins ago"},
        {"id": "cmd-2", "text": "Lock the front door", "status": "approved", "timestamp": "1 hour ago"},
    ]


@app.get("/v1/proposals")
def get_proposals():
    return [
        {
            "id": "prop-1",
            "title": "Dim lights at 10:30 PM",
            "description": "Adjust bedtime routine schedule by 30 minutes earlier",
            "status": "pending",
            "diff": "--- routine.yaml\n+++ routine.yaml\n- time: 23:00\n+ time: 22:30",
        }
    ]


@app.post("/v1/proposals/{proposal_id}/decision")
async def proposal_decision(proposal_id: str, request: Request):
    body = await request.json()
    return {"id": proposal_id, "status": "approved" if body.get("decision") == "approve" else "rejected"}


@app.get("/v1/health/connectors")
def connectors_health():
    return [
        {"id": "hass", "name": "Home Assistant", "status": "connected", "last_sync": "Just now"},
        {"id": "sherpa", "name": "Sherpa (Media)", "status": "connected", "last_sync": "1m ago"},
        {"id": "searxng", "name": "SearXNG (Search)", "status": "connected", "last_sync": "5m ago"},
        {"id": "met_eireann", "name": "Met Éireann (Weather)", "status": "connected", "last_sync": "10m ago"},
    ]


@app.get("/v1/routines")
def routines():
    return [
        {"name": "morning", "enabled": True},
        {"name": "bedtime", "enabled": True},
    ]


@app.patch("/v1/routines/{name}")
async def update_routine(name: str, request: Request):
    body = await request.json()
    return {"name": name, "enabled": body.get("enabled", True)}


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


@app.post("/v1/chat")
async def chat(request: Request):
    body = await request.json()
    turn, cut = str(uuid4()), "cutoff" in body["message"].lower()
    conversation = body.get("conversation_id") or str(uuid4())
    reply = ("Here is the first part of a long answer, " if cut else "This is a slow reply, so the status card can be seen. ") + " ".join(
        f"Line {n} of the reply." for n in range(1, 25)
    )
    pace = 0.01 if "fast" in body["message"].lower() else 0.12  # "fast" in a message skips the wait

    async def stream():
        status = {"type": "request.status", "turn_id": turn, "outcome": None}
        await tell({**status, "status": "thinking"})
        await asyncio.sleep(0.2 if pace < 0.1 else 1.5)
        await tell({**status, "status": "writing"})
        for word in reply.split(" "):
            yield sse("text", {"text": word + " "})
            await asyncio.sleep(pace)
        await tell({**status, "status": "done", "outcome": "ok"})
        done = {"turn_id": turn, "conversation_id": conversation, "data_class": "public", "demo": True, "status": "ok", "cut_off": cut}
        yield sse("done", done)

    return StreamingResponse(stream(), media_type="text/event-stream")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
