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


@app.get("/v1/routines")
def routines():
    return []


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
