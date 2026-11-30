from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.conftest import MemoryCache, MemoryUsers
from tests.memory import MemoryAccess
from tests.test_chat import MemoryChat, Models, _say, events, text_of
from yeti.auth import User
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials
from yeti.main import create_app
from yeti.triage import looks_answerable, should_reply

TOKEN = "discord-service-token-0123456789"
OWNER = User(uuid4(), "Arnav", "owner")
SAM = User(uuid4(), "Sam", "flatmate")


async def _up(url):
    return True


@pytest.fixture
def world(make_settings, monkeypatch):
    settings = make_settings(
        yeti_discord_service_token=TOKEN, discord_owner_id="111", yeti_dev_login=False
    )
    users, chat = MemoryUsers(), MemoryChat()
    users.users = {OWNER.id: OWNER, SAM.id: SAM}
    users.linked = {"222": SAM}

    async def pool():
        class Pool:
            async def close(self):
                return None

        return Pool()

    async def refresh(app):
        creds = Credentials(settings, MemoryCache())
        app.state.registry = await build_registry(settings, creds, _up)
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
    with TestClient(create_app(settings)) as client:
        yield client, chat


def bot(discord_id, token=TOKEN):
    return {"Authorization": f"Bearer {token}", "X-Discord-User-Id": discord_id}


def test_the_bot_chats_as_the_person_the_discord_id_is_linked_to(world):
    client, chat = world
    reply = client.post("/v1/chat", json={"message": "hi"}, headers=bot("222"))
    evs = events(reply.text)
    assert text_of(evs) == "Hi from YETI" and evs[-1][0] == "done"
    assert list(chat.owners.values()) == [SAM.id]


def test_the_owners_discord_id_acts_as_the_owner(world):
    client, chat = world
    client.post("/v1/chat", json={"message": "hi"}, headers=bot("111"))
    assert list(chat.owners.values()) == [OWNER.id]


def test_an_unlinked_discord_account_is_a_guest_with_no_user_row(world):
    client, chat = world
    reply = client.post("/v1/chat", json={"message": "hi"}, headers=bot("999"))
    assert events(reply.text)[-1][0] == "done"
    assert list(chat.owners.values()) == [None]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Discord-User-Id": "222"},
        bot("222", token="wrong"),
        bot("222", token=""),
        {"Authorization": f"Bearer {TOKEN}"},
    ],
)
def test_without_the_service_token_and_a_discord_id_nothing_gets_in(world, headers):
    client, chat = world
    # ponytail: with no Authorization header the dev-login path answers, and it is off here (501).
    assert client.post("/v1/chat", json={"message": "hi"}, headers=headers).status_code in (
        401,
        501,
    )
    assert chat.owners == {}
    assert (
        client.post("/v1/discord/triage", json={"message": "x"}, headers=headers).status_code == 401
    )


def test_the_service_token_opens_nothing_else(world):
    client, _ = world
    assert client.get("/v1/health/connectors", headers=bot("111")).status_code in (401, 501)
    assert client.get("/v1/conversations", headers=bot("111")).status_code in (401, 501)


def test_no_token_configured_means_the_bot_cannot_get_in(make_settings, world):
    client, _ = world
    client.app.state.settings.yeti_discord_service_token = None
    assert client.post("/v1/chat", json={"message": "hi"}, headers=bot("222")).status_code == 401


def test_linked_says_who_may_dm_and_only_to_the_bot(world):
    client, _ = world
    assert [
        client.get("/v1/discord/linked", headers=bot(i)).json() for i in ("111", "222", "999")
    ] == [
        {"linked": True},
        {"linked": True},
        {"linked": False},
    ]
    assert client.get("/v1/discord/linked").status_code == 401


def test_triage_answers_for_the_bot_only(world):
    client, _ = world
    assert client.post(
        "/v1/discord/triage", json={"message": "hello"}, headers=bot("222")
    ).json() == {"reply": False}


@pytest.mark.parametrize(
    "message,expected",
    [
        ("lol", False),
        ("what a day", False),
        ("anyone know when the next bus to town is?", True),
        ("can someone turn off the kitchen lights", True),
        ("I love this song so much, great pick", False),  # on topic, but not a question
        ("how was your weekend, was it good?", False),  # a question, but not for YETI
    ],
)
def test_the_cheap_rules_drop_chatter(message, expected):
    assert looks_answerable(message) is expected


class Answers:
    def __init__(self, text):
        self.text, self.asked = text, []

    async def ask(self, prompt, *, wanted="yeti-fast", private=False):
        self.asked.append(prompt)
        return self.text, wanted


async def test_a_model_yes_means_reply_and_anything_else_means_stay_quiet():
    question = "anyone know when the next bus to town is?"
    assert await should_reply(question, Answers("YES")) is True
    assert await should_reply(question, Answers("NO")) is False
    assert (
        await should_reply(question, Answers("Sorry, I couldn't get an answer just now.")) is False
    )
    assert await should_reply(question, None) is False


async def test_chatter_never_reaches_the_model():
    model = Answers("YES")
    assert await should_reply("lol that was funny", model) is False
    assert model.asked == []
