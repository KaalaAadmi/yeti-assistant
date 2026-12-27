"""Milestone 3: live request status. No network, no keys: the bus is in memory."""
# ruff: noqa: F811  (the imported `registry` fixture is named in test signatures)

import asyncio
import json
import time
from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import MemoryUsers
from tests.memory import MemoryAccess, SoftwarePasskey, boot
from tests.test_chat import (
    FLATMATE,
    OWNER,
    PARTNER,
    MemoryChat,
    Models,
    _say,
    calls_tool,
    chat_service,
    registry,  # noqa: F401
    run,
)
from tests.test_models import FakeGateway
from yeti.approvals import ApprovalService
from yeti.connectors.email import Email, FakeTransport, Person
from yeti.connectors.home_assistant import HomeAssistant
from yeti.live import (
    Live,
    MemoryBus,
    RequestStatus,
    replay,
    running,
    visible_to,
)

ARNAV = {"X-Dev-User": "owner"}
PRIYA = {"X-Dev-User": "partner"}
MARCO = {"X-Dev-User": "flatmate"}

LIGHTS = {"tool": "HassTurnOn", "arguments": {"name": "living room lights"}}
READ = {"tool": "GetLiveContext", "arguments": {}}
DOOR = {"tool": "HassTurnOn", "arguments": {"name": "front door"}}


def watching(service, user):
    """Record every event this person's stream would carry while the body runs."""
    seen: list[dict] = []
    stop = asyncio.Event()

    async def listen():
        async with service.live.listen(user.id) as messages:
            ready.set()
            async for raw in messages:
                seen.append(json.loads(raw))

    ready = asyncio.Event()
    task = asyncio.create_task(listen())
    return seen, ready, task, stop


async def statuses_of(service, registry, user=OWNER, **kw):
    """Run one chat turn and return (statuses in order, every event, the stored statuses)."""
    seen, ready, task, _ = watching(service, user)
    await ready.wait()
    await run(service, registry, user=user, **kw)
    await asyncio.sleep(0)
    task.cancel()
    order = [e["status"] for e in seen if e["type"] == "request.status"]
    (turn_id,) = service.store.turns
    return order, seen, service.store.statuses[turn_id]


# --- the order of a request ------------------------------------------------------------


async def test_a_plain_turn_goes_thinking_writing_done(registry):
    service = chat_service(Models(lambda m, i: _say("Hello")))
    order, _, stored = await statuses_of(service, registry)
    assert order == ["queued", "thinking", "writing", "done"]
    assert stored == ["thinking", "writing", "done"]  # queued is the column's default


async def test_a_turn_with_a_write_tool_goes_through_using_tools(registry):
    models = Models(calls_tool("home_assistant", LIGHTS, "The lights are on."))
    service = chat_service(models)
    order, _, stored = await statuses_of(service, registry, home=HomeAssistant.make_fake())
    assert order == ["queued", "thinking", "using_tools", "thinking", "writing", "done"]
    assert stored == order[1:]


async def test_a_read_tool_is_searching(registry):
    service = chat_service(Models(calls_tool("home_assistant", READ, "All quiet.")))
    order, _, _ = await statuses_of(service, registry, home=HomeAssistant.make_fake())
    assert order == ["queued", "thinking", "searching", "thinking", "writing", "done"]


async def test_a_turn_waiting_for_approval_says_so_then_ends_done(registry):
    service = chat_service(
        Models(calls_tool("home_assistant", DOOR, "Locked.")),
    )
    order, seen, _ = await statuses_of(
        service, registry, user=FLATMATE, home=HomeAssistant.make_fake()
    )
    assert order == ["queued", "thinking", "using_tools", "waiting_approval", "writing", "done"]
    last = [e for e in seen if e["type"] == "request.status"][-1]
    assert last["outcome"] == "awaiting_approval"  # the app can say "Waiting for your approval"


async def test_a_failed_turn_ends_failed(registry):
    import httpx2

    service = chat_service(FakeGateway(fail_with=httpx2.ReadTimeout("slow")).gateway())
    order, seen, stored = await statuses_of(service, registry)
    assert order == ["queued", "thinking", "failed"]
    assert stored[-1] == "failed"
    assert [e for e in seen if e["type"] == "request.status"][-1]["outcome"] == "error"


async def test_the_main_agent_is_a_run_that_follows_the_request_and_names_the_model(registry):
    service = chat_service(Models(lambda m, i: _say("Hi")))
    _, seen, _ = await statuses_of(service, registry)
    runs = [e for e in seen if e["type"] == "agent.status"]
    assert {r["parent_run_id"] for r in runs} == {None}  # the main agent has no parent
    assert [r["status"] for r in runs][-1] == "done"
    assert runs[-1]["role"] and runs[-1]["task"] == "Answer the request"
    (turn_id,) = service.store.turns
    (stored,) = service.store.runs[turn_id].values()
    assert stored["status"] == "done" and stored["model"] is not None


async def test_no_message_text_goes_out_on_the_stream(registry):
    service = chat_service(Models(lambda m, i: _say("a very private answer")))
    seen, ready, task, _ = watching(service, OWNER)
    await ready.wait()
    await run(service, registry, "my secret question")
    await asyncio.sleep(0)
    task.cancel()
    wire = json.dumps(seen)
    assert "secret" not in wire and "private answer" not in wire


async def test_a_dead_bus_never_fails_a_request(registry):
    class Dead(MemoryBus):
        async def publish(self, channel, message):
            raise ConnectionError("valkey is down")

        async def set(self, key, value, ttl):
            raise ConnectionError("valkey is down")

    service = chat_service(Models(lambda m, i: _say("Still here")))
    service.live = Live(Dead())
    evs = await run(service, registry)
    assert evs[-1][0] == "done" and evs[-1][1]["status"] == "ok"


# --- who hears what --------------------------------------------------------------------


async def test_nobody_hears_another_persons_events(registry):
    service = chat_service(Models(lambda m, i: _say("Hello")))
    mine, ready, task, _ = watching(service, OWNER)
    theirs, ready2, task2, _ = watching(service, PARTNER)
    await asyncio.gather(ready.wait(), ready2.wait())
    await run(service, registry, user=OWNER)
    await asyncio.sleep(0)
    task.cancel()
    task2.cancel()
    assert mine and theirs == []


@pytest.mark.usefixtures("from_tailscale")
def test_owner_only_events_reach_only_the_owner():
    for kind in ("presence.changed", "budget.changed", "alert.received"):
        assert visible_to(OWNER, {"type": kind})
        for other in (PARTNER, FLATMATE):
            assert not visible_to(other, {"type": kind})
    assert visible_to(FLATMATE, {"type": "request.status"})


# --- approvals on the stream -----------------------------------------------------------


def approval_house():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE)}
    access = MemoryAccess(users)
    live = Live(MemoryBus())
    service = ApprovalService(access, users, lambda *a: None, {}, live=live)
    return service, access, live


async def heard(live, user, body):
    seen, ready = [], asyncio.Event()

    async def listen():
        async with live.listen(user.id) as messages:
            ready.set()
            async for raw in messages:
                seen.append(json.loads(raw))

    task = asyncio.create_task(listen())
    await ready.wait()
    await body()
    await asyncio.sleep(0)
    task.cancel()
    return seen


async def test_an_approval_is_announced_to_the_approver_and_granted_people_not_the_asker():
    from tests.test_approvals import NEED

    service, access, live = approval_house()
    access.grants[PARTNER.id] = {"house_devices"}

    async def ask():
        await service.request(FLATMATE, OWNER, "shared_house", uuid4(), NEED, area="house_devices")

    async def everyone():
        results = {}
        for user in (OWNER, PARTNER, FLATMATE):
            results[user.id] = await heard(live, user, ask)
        return results

    got = await everyone()
    assert [e["type"] for e in got[OWNER.id]] == ["approval.created"]
    assert [e["type"] for e in got[PARTNER.id]] == ["approval.created"]
    assert got[FLATMATE.id] == []  # the asker has the chat reply
    event = got[OWNER.id][0]
    assert event["area"] == "house_devices" and "front" not in json.dumps(event["category"])


async def test_a_decision_is_announced_to_the_asker_and_the_decider():
    from tests.test_approvals import MARCO, NEED, PROOF, AlwaysValid

    service, access, live = approval_house()
    service.verifiers = {"passkey": AlwaysValid()}
    service.users.users[MARCO.id] = MARCO
    approval = await service.request(MARCO, OWNER, "shared_house", uuid4(), NEED)

    async def decide():
        await service.decide(OWNER, approval.id, "reject", PROOF)

    asker = await heard(live, MARCO, decide)
    assert [(e["type"], e["status"]) for e in asker] == [("approval.decided", "rejected")]
    assert (await heard(live, PARTNER, decide)) == []  # an outsider hears nothing


# --- the ticket and the socket ---------------------------------------------------------


def world(make_settings, monkeypatch, models=None):
    chat = MemoryChat()
    return boot(
        make_settings, monkeypatch, chat=chat, models=models or Models(lambda m, i: _say("ok"))
    ), chat


def ticket(client, headers):
    return client.post("/v1/events/ticket", headers=headers).json()["ticket"]


def test_a_ticket_opens_one_socket_once(make_settings, monkeypatch):
    (client, *_), _ = world(make_settings, monkeypatch)
    with client:
        t = ticket(client, ARNAV)
        url = f"/v1/events?ticket={t}"
        with client.websocket_connect(url) as ws:
            assert ws.receive_json() == {"type": "ready"}
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(f"/v1/events?ticket={t}") as ws,
        ):
            ws.receive_json()  # used up


def test_a_bad_or_missing_ticket_and_an_unsigned_request_are_refused(make_settings, monkeypatch):
    (client, *_), _ = world(make_settings, monkeypatch)
    with client:
        for url in ("/v1/events", "/v1/events?ticket=nope"):
            with pytest.raises(WebSocketDisconnect), client.websocket_connect(url) as ws:
                ws.receive_json()
        assert client.post("/v1/events/ticket").status_code == 401
        guest = client.post("/v1/events/ticket", headers={"X-Dev-User": "guest"})
        assert guest.status_code == 200  # a dev guest is a real user row in development


def test_a_ticket_lapses_after_thirty_seconds():
    clock = [0.0]
    bus = MemoryBus(now=lambda: clock[0])
    live = Live(bus)

    async def go():
        t = await live.issue_ticket(OWNER.id)
        clock[0] = 31
        assert await live.redeem(t) == (None, None)
        fresh = await live.issue_ticket(OWNER.id)
        assert await live.redeem(fresh) == (OWNER.id, None)
        assert await live.redeem(fresh) == (None, None)

    asyncio.run(go())


def test_a_socket_gets_the_requests_still_running_and_nothing_finished(make_settings, monkeypatch):
    (client, users, access), chat = world(make_settings, monkeypatch)
    with client:
        arnav = next(u for u in users.users.values() if u.role == "owner")
        marco = next(u for u in users.users.values() if u.role == "flatmate")
        live: Live = client.app.state.live
        busy, finished, theirs = uuid4(), uuid4(), uuid4()
        for turn, user, state in (
            (busy, arnav, "using_tools"),
            (finished, arnav, "done"),
            (theirs, marco, "thinking"),
        ):
            chat.turns[turn] = dict(
                user_id=user.id, conversation_id=uuid4(), channel="web", live_status=state
            )
            asyncio.run(
                live.save(
                    dict(
                        turn_id=str(turn),
                        user_id=str(user.id),
                        conversation_id=str(chat.turns[turn]["conversation_id"]),
                        channel="web",
                        status=state,
                        outcome=None,
                        agents=[
                            dict(
                                run_id=str(uuid4()),
                                parent_run_id=None,
                                task="Answer the request",
                                role="yeti-fast",
                                model="m",
                                data_class="public",
                                status=state,
                            )
                        ],
                    )
                )
            )
        with client.websocket_connect(f"/v1/events?ticket={ticket(client, ARNAV)}") as ws:
            assert ws.receive_json() == {"type": "ready"}
            first, second = ws.receive_json(), ws.receive_json()
        assert (first["type"], first["status"], first["turn_id"]) == (
            "request.status",
            "using_tools",
            str(busy),
        )
        assert first["snapshot"] is True and second["type"] == "agent.status"


async def test_reconnect_falls_back_to_postgres_when_valkey_lost_the_state():
    turn = uuid4()

    class Store:
        async def running_for(self, user_id, since):
            return [turn]

        async def request_of(self, turn_id):
            return dict(
                turn_id=str(turn_id),
                user_id=str(OWNER.id),
                conversation_id=str(uuid4()),
                channel="web",
                status="searching",
                outcome=None,
                agents=[],
            )

    events = await running(Store(), Live(MemoryBus()), OWNER.id)
    assert [(e["type"], e["status"]) for e in events] == [("request.status", "searching")]
    assert replay({**events[0], "agents": []})[0]["snapshot"] is True


# --- GET /v1/requests/{id} -------------------------------------------------------------


def test_a_request_is_yours_and_arnav_sees_all(make_settings, monkeypatch):
    models = Models(calls_tool("home_assistant", LIGHTS, "The lights are on."))
    (client, *_), chat = world(make_settings, monkeypatch, models)
    with client:
        reply = client.post("/v1/chat", json={"message": "lights"}, headers=MARCO).text
        turn = json.loads(reply.strip().split("\n\n")[-1].split("data: ")[1])["turn_id"]
        mine = client.get(f"/v1/requests/{turn}", headers=MARCO)
        assert mine.status_code == 200
        body = mine.json()
        assert body["status"] == "done" and body["outcome"] == "ok"
        assert [a["parent_run_id"] for a in body["agents"]] == [None]
        assert client.get(f"/v1/requests/{turn}", headers=ARNAV).status_code == 200
        assert client.get(f"/v1/requests/{turn}", headers=PRIYA).status_code == 404
        assert client.get(f"/v1/requests/{uuid4()}", headers=ARNAV).status_code == 404
        assert client.get(f"/v1/requests/{turn}").status_code == 401


def test_a_client_can_name_its_own_request(make_settings, monkeypatch):
    (client, *_), chat = world(make_settings, monkeypatch)
    with client:
        mine = str(uuid4())
        client.post("/v1/chat", json={"message": "hi", "request_id": mine}, headers=MARCO)
        assert client.get(f"/v1/requests/{mine}", headers=MARCO).status_code == 200


# --- the passkey challenge lives in Valkey ---------------------------------------------


def test_the_registration_challenge_lapses_after_five_minutes(make_settings, monkeypatch):
    clock = [0.0]
    (client, *_), _ = world(make_settings, monkeypatch)
    monkeypatch.setattr("yeti.main.ValkeyBus", lambda url: MemoryBus(now=lambda: clock[0]))
    with client:
        passkey = SoftwarePasskey()
        options = client.post("/v1/passkeys/options", headers=ARNAV).json()
        clock[0] = 301
        late = client.post(
            "/v1/passkeys", json={"credential": passkey.register(options)}, headers=ARNAV
        )
        assert late.status_code == 400
        fresh = client.post("/v1/passkeys/options", headers=ARNAV).json()
        clock[0] = 400
        ok = client.post(
            "/v1/passkeys", json={"credential": passkey.register(fresh)}, headers=ARNAV
        )
        assert ok.json() == {"count": 1}


# --- FAKE_TOOL_DELAY_MS ----------------------------------------------------------------


async def test_a_fake_tool_waits_as_long_as_the_dev_delay_says():
    house = HomeAssistant.make_fake(delay_ms=120)
    started = time.monotonic()
    await house.call("HassTurnOn", {"name": "living room lights"})
    assert time.monotonic() - started >= 0.11


async def test_a_fake_email_waits_too_but_a_live_one_would_not():
    class Store:
        async def find_person(self, name):
            return Person(uuid4(), "Priya", "p@example.test")

        async def count_since(self, since):
            return 0

        async def record(self, *a, **k):
            return None

    from yeti.connectors.base import TurnContext

    sender = Email(FakeTransport(), Store(), require_approval=False, fake=True, delay_ms=100)
    started = time.monotonic()
    await sender.send(TurnContext(uuid4(), False), "Priya", "hi", "hello")
    assert time.monotonic() - started >= 0.09


def test_the_delay_is_ignored_in_production_with_the_usual_warning(make_settings):
    dev = make_settings(fake_tool_delay_ms=500)
    assert dev.fake_tool_delay_ms == 500 and dev.ignored_in_production == []
    prod = make_settings(yeti_env="production", litellm_api_key=None, fake_tool_delay_ms=500)
    assert prod.fake_tool_delay_ms == 0
    assert prod.ignored_in_production == ["FAKE_TOOL_DELAY_MS"]


# --- the state machine on its own ------------------------------------------------------


async def test_a_repeat_is_not_announced_and_nothing_follows_a_final_state():
    live = Live(MemoryBus())

    class Store:
        def __init__(self):
            self.written = []

        async def set_live_status(self, turn_id, status):
            self.written.append(status)

        async def save_agent_run(self, turn_id, run):
            return None

    store = Store()
    status = RequestStatus(
        live, store, turn_id=uuid4(), user_id=OWNER.id, conversation_id=uuid4(), channel="web"
    )
    await status.begin("yeti-fast", "public")
    await status.set("thinking")
    await status.set("thinking")
    await status.finish("ok")
    await status.set("writing")  # too late
    assert store.written == ["thinking", "done"]
    assert status.status == "done"


async def test_two_tools_at_once_stay_busy_until_the_last_returns():
    live = Live(MemoryBus())

    class Store:
        async def set_live_status(self, turn_id, status):
            return None

        async def save_agent_run(self, turn_id, run):
            return None

    status = RequestStatus(
        live, Store(), turn_id=uuid4(), user_id=OWNER.id, conversation_id=uuid4(), channel="web"
    )
    await status.begin("yeti-fast", "public")
    await status.set("thinking")
    await status.tool_started(read=True)
    await status.tool_started(read=False)
    assert status.status == "using_tools"
    await status.tool_finished(read=False)
    assert status.status == "searching"
    await status.tool_finished(read=True)
    assert status.status == "thinking"
