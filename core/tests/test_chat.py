import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import OutputTokenLimitExceeded
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from tests.conftest import MemoryCache, MemoryUsers
from tests.memory import MemoryAccess, with_sign_in
from tests.test_models import FakeGateway
from yeti.approvals import ApprovalService
from yeti.auth import User
from yeti.chat import NOT_SET_UP_REPLY, ChatService, StoredTurn
from yeti.connectors.base import NeedsApproval
from yeti.connectors.email import Email, FakeTransport, Person
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials
from yeti.gate import Gate
from yeti.main import create_app
from yeti.models import APOLOGY, CANT_DO_THAT, FAST, PRIVATE

OWNER = User(uuid4(), "Arnav", "owner")
PARTNER = User(uuid4(), "Priya", "partner")
FLATMATE = User(uuid4(), "Marco", "flatmate")
GUEST = User(uuid4(), "Jess", "guest")


NEED_LOCK = NeedsApproval(
    "Home Assistant: HassTurnOn front door",
    {"server": "home-assistant", "tool": "HassTurnOn", "input": {"name": "front door"}},
)


def house():
    """The four people, in memory, with the approvals and the command log behind one gate."""
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    access = MemoryAccess(users)
    approvals = ApprovalService(access, users, lambda *a: None, {})
    return users, access, Gate(approvals, users)


def chat_service(models, chat=None):
    users, access, gate = house()
    chat = chat or MemoryChat()
    access.turns = chat.turns
    service = ChatService(chat, models, gate)
    service.access = access
    return service


class MemoryChat:
    def __init__(self):
        self.owners: dict = {}
        self.turns: dict = {}
        self.channels: dict = {}  # conversation id -> the surface it was opened on
        self.statuses: dict = {}  # turn id -> every live_status written, in order
        self.runs: dict = {}

    async def conversation_owned_by(self, conversation_id, user):
        return self.owners.get(conversation_id) == user.id

    async def new_conversation(self, user, channel):
        cid = uuid4()
        self.owners[cid], self.channels[cid] = user.id, channel
        return cid

    async def recent_turns(self, conversation_id, limit):
        mine = [
            StoredTurn(
                t["input_text"],
                t["reply_text"],
                t["used_fake_data"],
                t["created_at"],
                t["read_web"],
                t.get("data_class"),
            )
            for t in self.turns.values()
            if t["conversation_id"] == conversation_id
        ]
        return sorted(mine, key=lambda t: t.created_at)[-limit:]

    async def begin_turn(self, turn_id, conversation_id, user, channel, text):
        self.turns[turn_id] = dict(
            conversation_id=conversation_id,
            input_text=text,
            user_id=user.id,
            channel=channel,
            status="error",
            reply_text=None,
            data_class=None,
            used_fake_data=False,
            read_web=False,
            created_at=datetime.now(UTC),
        )

    async def finish_turn(self, turn_id, outcome):
        self.turns[turn_id].update(
            reply_text=outcome.reply,
            status=outcome.status,
            model_role=outcome.role,
            data_class=outcome.data_class,
            used_fake_data=outcome.used_fake_data,
            read_web=outcome.read_web,
            sources=outcome.sources,
            prompt_versions=outcome.prompt_versions,
        )

    # live status
    async def set_live_status(self, turn_id, status):
        self.turns[turn_id]["live_status"] = status
        self.statuses.setdefault(turn_id, []).append(status)

    async def save_agent_run(self, turn_id, run):
        self.runs.setdefault(turn_id, {})[run["run_id"]] = dict(run)

    async def running_for(self, user_id, since):
        return [
            t
            for t, v in self.turns.items()
            if v["user_id"] == user_id and v.get("live_status") not in ("done", "failed")
        ]

    async def request_of(self, turn_id):
        t = self.turns.get(turn_id)
        if t is None:
            return None
        return {
            "turn_id": str(turn_id),
            "user_id": str(t["user_id"]),
            "conversation_id": str(t["conversation_id"]),
            "channel": t["channel"],
            "status": t.get("live_status", "queued"),
            "outcome": None,
            "agents": list(self.runs.get(turn_id, {}).values()),
        }

    async def fail_unfinished(self):
        return 0

    async def conversations(self, user):
        return [
            dict(id=c, channel="web", last_at=datetime.now(UTC), first_message="hi")
            for c, u in self.owners.items()
            if u == user.id
        ]

    async def history(self, conversation_id):
        return [
            {**t, "id": tid}
            for tid, t in self.turns.items()
            if t["conversation_id"] == conversation_id
        ]


def calls_tool(name: str, args: dict, then: str):
    """A model that asks for one tool, then says `then` once the tool has answered."""

    async def stream(messages, info):
        if any(isinstance(p, ToolReturnPart) for p in getattr(messages[-1], "parts", [])):
            yield then
        else:
            yield {0: DeltaToolCall(name=name, json_args=json.dumps(args))}

    return stream


class Models:
    def __init__(self, stream):
        self.stream, self.roles = stream, []

    def model(self, role):
        self.roles.append(role)
        return FunctionModel(stream_function=self.stream)

    async def mapped(self, role):
        return False  # no speech model here

    async def served(self):
        return {"yeti-fast", "yeti-private", "yeti-embed"}


async def _up(url):
    return True


@pytest.fixture
async def registry(make_settings):
    settings = make_settings()
    return await build_registry(settings, Credentials(settings, MemoryCache()), _up)


def events(raw: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw.strip().split("\n\n"):
        name, data = block.split("\n")
        out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


async def run(service, registry, message="hi", user=OWNER, **kw):
    cid = await service.open_conversation(user, None, "web")
    chunks = service.stream(
        user,
        cid,
        "web",
        message,
        registry=registry,
        home=kw.pop("home", None),
        email=kw.pop("email", None),
        **kw,
    )
    return events("".join([c async for c in chunks]))


def text_of(evs):
    return "".join(e["text"] for name, e in evs if name == "text")


def only_turn(service):
    (turn,) = service.store.turns.values()
    return turn


async def test_turn_on_the_living_room_lights_reaches_the_fake_house(registry):
    house = HomeAssistant.make_fake()
    models = Models(
        calls_tool(
            "home_assistant",
            {"tool": "HassTurnOn", "arguments": {"name": "living room lights"}},
            "Done, the living room lights are on.",
        )
    )
    service = chat_service(models)
    evs = await run(service, registry, "turn on the living room lights", home=house)
    assert text_of(evs) == "Done, the living room lights are on."
    assert (
        "names: Living Room Lights\n  domain: light\n  state: 'on'"
        in (await house.call("GetLiveContext", {"name": "living room lights"})).text
    )
    assert evs[-1][0] == "done" and evs[-1][1]["demo"] is True
    turn = only_turn(service)
    assert (turn["status"], turn["model_role"], turn["data_class"]) == ("ok", FAST, "personal")
    assert turn["input_text"] == "turn on the living room lights" and turn["used_fake_data"]


async def test_a_plain_answer_is_public_and_not_demo(registry):
    service = chat_service(Models(lambda m, i: _say("Hello there")))
    evs = await run(service, registry)
    assert text_of(evs) == "Hello there"
    assert evs[-1][1]["data_class"] == "public" and evs[-1][1]["demo"] is False
    assert evs[-1][1]["turn_id"] in {str(t) for t in service.store.turns}


async def _say(text):
    yield text


async def test_a_sensitive_tool_stops_at_needs_approval_and_does_nothing(registry):
    sent = FakeTransport()

    class Store:
        async def find_person(self, name):
            return Person(uuid4(), "Priya", "priya@example.test")

        async def count_since(self, since):
            return 0

        async def record(self, *a, **k):
            raise AssertionError("nothing may be recorded before approval")

    email = Email(sent, Store(), fake=True)
    models = Models(
        calls_tool("send_email", {"person": "Priya", "subject": "hi", "body": "hello"}, "Sent!")
    )
    service = chat_service(models)
    evs = await run(service, registry, "email Priya hello", email=email)
    assert text_of(evs) == "That needs your approval. Open Approvals in the app. I haven't done it."
    assert evs[-1][0] == "done" and evs[-1][1]["status"] == "awaiting_approval"
    assert sent.sent == []
    assert only_turn(service)["status"] == "awaiting_approval"
    (waiting,) = service.access.approvals.values()
    assert (waiting.approver_id, waiting.category, waiting.status) == (
        OWNER.id,
        "homelab",
        "pending",
    )
    assert waiting.action["tool"] == "send_email" and waiting.action["input"]["body"] == "hello"


async def test_emailing_yourself_is_yours_to_approve_and_anyone_else_is_arnavs(registry):
    class Store:
        def __init__(self, person):
            self.person = person

        async def find_person(self, name):
            return self.person

        async def count_since(self, since):
            return 0

    ask = calls_tool("send_email", {"person": "x", "subject": "hi", "body": "hello"}, "Sent!")
    for person, expected in ((FLATMATE.id, ("own", FLATMATE.id)), (uuid4(), ("homelab", OWNER.id))):
        email = Email(FakeTransport(), Store(Person(person, "X", "x@example.test")), fake=True)
        service = chat_service(Models(ask))
        await run(service, registry, "email", user=FLATMATE, email=email)
        (waiting,) = service.access.approvals.values()
        assert (waiting.category, waiting.approver_id) == expected


async def test_a_lapsed_or_interrupted_approval_is_told_at_the_next_turn(registry):
    service = chat_service(Models(lambda m, i: _say("Hello")))
    approvals = service.gate.approvals
    stuck = await approvals.request(OWNER, OWNER, "own", uuid4(), NEED_LOCK)
    await service.access.claim(stuck.id, "approved", OWNER.id, None, approvals.now())
    await approvals.sweep()
    first = await run(service, registry, "hi")
    (said,) = [d["text"] for name, d in first if name == "notice"]
    assert "That didn't run; ask again if you still want it." in said
    assert text_of(first) == "Hello"  # the notice is not part of the reply
    assert "didn't run" not in only_turn(service)["reply_text"]
    assert "didn't run" not in text_of(await run(service, registry, "hi again"))


async def test_locking_the_door_is_sensitive_and_unlocking_it_is_refused(registry):
    house = HomeAssistant.make_fake()
    lock = Models(
        calls_tool(
            "home_assistant", {"tool": "HassTurnOn", "arguments": {"name": "front door"}}, "Done"
        )
    )
    service = chat_service(lock)
    evs = await run(service, registry, "lock the front door", home=house)
    assert "approval" in text_of(evs)
    assert only_turn(service)["status"] == "awaiting_approval"
    (waiting,) = service.access.approvals.values()
    assert waiting.action == {
        "server": "home-assistant",
        "tool": "intent__HassTurnOn",
        "input": {"name": "front door"},
        "device": "front door lock",
    }
    assert (waiting.category, waiting.area) == ("shared_house", "house_devices")

    unlock = Models(
        calls_tool(
            "home_assistant", {"tool": "HassTurnOff", "arguments": {"name": "front door"}}, "Done"
        )
    )
    service = chat_service(unlock)
    await run(service, registry, "unlock the front door", home=house)
    assert service.access.approvals == {}  # nothing to approve: YETI never does it
    assert [c["result"] for c in service.access.calls] == ["denied"]


async def test_a_private_turn_uses_only_yeti_private_and_gets_cant_do_that(registry):
    fake = FakeGateway()  # yeti-private is unmapped, as in the dev gateway
    service = chat_service(fake.gateway())
    evs = await run(service, registry, "what did my blood test say", private=True)
    assert evs == [("error", {"message": CANT_DO_THAT})]
    assert [r[2] for r in fake.requests] == [PRIVATE]  # one attempt, never another role
    turn = only_turn(service)
    assert (turn["status"], turn["model_role"], turn["data_class"]) == (
        "refused",
        PRIVATE,
        "private",
    )


async def test_a_failing_model_gives_a_short_apology_and_the_turn_is_stored(registry):
    import httpx2

    fake = FakeGateway(fail_with=httpx2.ReadTimeout("slow"))
    service = chat_service(fake.gateway())
    evs = await run(service, registry)
    assert evs == [("error", {"message": APOLOGY})]
    assert only_turn(service)["status"] == "error"


class LengthModel(FunctionModel):
    """A FunctionModel whose reply ends with finish_reason 'length', as a capped model's does."""

    @asynccontextmanager
    async def request_stream(self, *args, **kwargs):
        async with super().request_stream(*args, **kwargs) as response:
            response.finish_reason = "length"
            yield response


class LengthModels(Models):
    def model(self, role):
        self.roles.append(role)
        return LengthModel(stream_function=self.stream)


async def test_a_reply_that_ends_at_the_output_limit_is_kept_and_marked_cut_off(registry):
    # Mutation: ignore finish_reason and cut_off stays False, so the app shows the reply as whole.
    service = chat_service(LengthModels(lambda m, i: _say("The first half of a long answer")))
    evs = await run(service, registry)
    assert text_of(evs) == "The first half of a long answer"
    assert evs[-1][0] == "done" and evs[-1][1]["cut_off"] is True
    turn = only_turn(service)
    assert (turn["status"], turn["reply_text"]) == ("ok", "The first half of a long answer")


async def test_a_reply_that_stops_normally_is_not_cut_off(registry):
    service = chat_service(Models(lambda m, i: _say("All of it")))
    evs = await run(service, registry)
    assert evs[-1][1]["cut_off"] is False


async def test_the_limit_error_after_text_has_streamed_keeps_the_text(registry):
    async def stream(messages, info):
        yield "Half an answer"
        raise OutputTokenLimitExceeded("Model token limit exceeded")

    service = chat_service(Models(stream))
    evs = await run(service, registry)
    assert [n for n, _ in evs] == ["text", "done"]  # no error event
    assert text_of(evs) == "Half an answer" and evs[-1][1]["cut_off"] is True
    turn = only_turn(service)
    assert (turn["status"], turn["reply_text"]) == ("ok", "Half an answer")


async def test_the_limit_error_with_no_text_is_still_a_failure(registry):
    async def stream(messages, info):
        raise OutputTokenLimitExceeded("Model token limit exceeded before any response")
        yield ""

    service = chat_service(Models(stream))
    evs = await run(service, registry)
    assert evs == [("error", {"message": APOLOGY})]
    assert only_turn(service)["status"] == "error"


async def test_without_a_gateway_key_chat_says_it_is_not_set_up(registry):
    service = chat_service(None)
    evs = await run(service, registry)
    assert evs == [("error", {"message": NOT_SET_UP_REPLY})]


async def test_someone_else_cannot_open_my_conversation(registry):
    service = chat_service(None)
    cid = await service.open_conversation(OWNER, None, "web")
    assert await service.open_conversation(OWNER, cid, "web") == cid
    with pytest.raises(LookupError):
        await service.open_conversation(PARTNER, cid, "web")


def test_the_chat_route_streams_events_for_a_signed_in_person(make_settings, monkeypatch):
    settings = make_settings(yeti_dev_login=True)
    users, chat = MemoryUsers(), MemoryChat()

    async def pool():
        class Pool:
            async def close(self):
                return None

        return Pool()

    async def refresh(app):
        app.state.registry = await build_registry(
            settings, Credentials(settings, MemoryCache()), _up
        )
        app.state.chat.models = Models(lambda m, i: _say("Hi from YETI"))

    async def migrated():
        return None

    monkeypatch.setattr("yeti.main.run_migrations", lambda s: migrated())
    monkeypatch.setattr("yeti.main.connect", lambda s: pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda p: users)
    monkeypatch.setattr("yeti.main.PgChatStore", lambda p: chat)
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda p: MemoryCache())
    monkeypatch.setattr("yeti.main.PgEmailStore", lambda p: None)
    monkeypatch.setattr("yeti.main.PgAccess", lambda p: MemoryAccess(users))
    monkeypatch.setattr("yeti.main.refresh", refresh)
    with with_sign_in(TestClient(create_app(settings)), users) as client:
        assert client.post("/v1/chat", json={"message": "hi"}).status_code == 401
        head = {"X-Dev-User": "partner"}
        assert client.post("/v1/chat", json={"message": ""}, headers=head).status_code == 422
        reply = client.post("/v1/chat", json={"message": "hi"}, headers=head)
        assert reply.headers["content-type"].startswith("text/event-stream")
        evs = events(reply.text)
        assert text_of(evs) == "Hi from YETI" and evs[-1][0] == "done"
        cid = evs[-1][1]["conversation_id"]
        assert [c["id"] for c in client.get("/v1/conversations", headers=head).json()] == [cid]
        assert client.get("/v1/conversations", headers={"X-Dev-User": "owner"}).json() == []
        assert len(client.get(f"/v1/conversations/{cid}", headers=head).json()) == 1
        other = client.get(f"/v1/conversations/{cid}", headers={"X-Dev-User": "flatmate"})
        assert other.status_code == 404
        arnav = client.get(f"/v1/conversations/{cid}", headers={"X-Dev-User": "owner"})
        assert arnav.status_code == 200  # the spec: own, and Arnav reads all
        stolen = client.post(
            "/v1/chat",
            json={"message": "hi", "conversation_id": cid},
            headers={"X-Dev-User": "owner"},
        )
        assert stolen.status_code == 404


async def test_an_approval_asked_after_reading_a_tool_result_says_so_on_its_card(registry):
    house = HomeAssistant.make_fake()

    async def stream(messages, info):
        parts = getattr(messages[-1], "parts", [])
        returned = [p for p in parts if isinstance(p, ToolReturnPart)]
        if not returned:
            yield {
                0: DeltaToolCall(
                    name="home_assistant", json_args=json.dumps({"tool": "GetLiveContext"})
                )
            }
        elif returned[0].tool_name == "home_assistant":
            args = dict(person="Priya", subject="hi", body="Arnav is away all week")
            yield {0: DeltaToolCall(name="send_email", json_args=json.dumps(args))}
        else:
            yield "done"

    class Store:
        async def find_person(self, name):
            return Person(uuid4(), "Priya", "priya@example.test")

        async def count_since(self, since):
            return 0

    email = Email(FakeTransport(), Store(), fake=True)
    service = chat_service(Models(stream))
    await run(service, registry, "is the door locked?", home=house, email=email)
    (waiting,) = service.access.approvals.values()
    assert "after reading a tool result" in waiting.summary
    assert waiting.action["input"]["body"] == "Arnav is away all week"  # the action is untouched


async def test_an_approval_asked_with_no_tool_read_first_has_the_plain_card(registry):
    service = chat_service(
        Models(calls_tool("send_email", {"person": "Priya", "subject": "hi", "body": "hello"}, "x"))
    )

    class Store:
        async def find_person(self, name):
            return Person(uuid4(), "Priya", "priya@example.test")

        async def count_since(self, since):
            return 0

    await run(service, registry, "email Priya", email=Email(FakeTransport(), Store(), fake=True))
    (waiting,) = service.access.approvals.values()
    assert "tool result" not in waiting.summary


async def test_a_private_turn_says_so_in_done_so_discord_can_dm_it(registry):
    service = chat_service(Models(lambda m, i: _say("Your heart rate was 62.")))
    evs = await run(service, registry, "how did I sleep", private=True)
    assert evs[-1][0] == "done" and evs[-1][1]["data_class"] == "private"
    assert only_turn(service)["data_class"] == "private"


async def test_a_follow_up_to_a_private_answer_stays_private(registry):
    fake = FakeGateway()  # yeti-private is unmapped, as in the dev gateway
    service = chat_service(fake.gateway())
    cid = await service.open_conversation(OWNER, None, "web")
    await service.store.begin_turn(uuid4(), cid, OWNER, "web", "what did my blood test say")
    (turn,) = service.store.turns.values()
    turn |= {"reply_text": "Your iron is low.", "data_class": "private"}
    chunks = [
        c
        async for c in service.stream(
            OWNER, cid, "web", "repeat that", registry=registry, home=None, email=None
        )
    ]
    assert events("".join(chunks)) == [("error", {"message": CANT_DO_THAT})]
    assert [r[2] for r in fake.requests] == [PRIVATE]  # the history never reaches a cloud role
    assert list(service.store.turns.values())[-1]["data_class"] == "private"
