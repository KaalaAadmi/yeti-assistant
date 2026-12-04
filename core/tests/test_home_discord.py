"""A private room holds through Discord too: the bot acts as the linked person, never wider."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.conftest import MemoryCache, MemoryUsers
from tests.memory import MemoryAccess
from tests.test_chat import MemoryChat, Models, calls_tool, events
from tests.test_discord_entry import _up, bot
from yeti.auth import User
from yeti.connectors.registry import build_registry
from yeti.credentials import Credentials
from yeti.home import MemoryRooms, make_private
from yeti.main import create_app

TOKEN = "discord-service-token-0123456789"
OWNER = User(uuid4(), "Arnav", "owner")
SAM = User(uuid4(), "Sam", "flatmate")
LAMP = calls_tool(
    "home_assistant", {"tool": "HassTurnOn", "arguments": {"name": "bedroom lamp"}}, "ok"
)


@pytest.fixture
def world(make_settings, monkeypatch):
    settings = make_settings(
        yeti_discord_service_token=TOKEN, discord_owner_id="111", yeti_dev_login=False
    )
    users, chat, rooms = MemoryUsers(), MemoryChat(), MemoryRooms()
    users.users = {OWNER.id: OWNER, SAM.id: SAM}
    users.linked = {"222": SAM}
    access = MemoryAccess(users)

    async def pool():
        class Pool:
            async def close(self):
                return None

        return Pool()

    async def refresh(app):
        app.state.registry = await build_registry(
            settings, Credentials(settings, MemoryCache()), _up
        )
        app.state.chat.models = Models(LAMP)

    async def migrated():
        return None

    monkeypatch.setattr("yeti.main.run_migrations", lambda s: migrated())
    monkeypatch.setattr("yeti.main.connect", lambda s: pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda p: users)
    monkeypatch.setattr("yeti.main.PgChatStore", lambda p: chat)
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda p: MemoryCache())
    monkeypatch.setattr("yeti.main.PgEmailStore", lambda p: None)
    monkeypatch.setattr("yeti.main.PgAccess", lambda p: access)
    monkeypatch.setattr("yeti.main.PgRooms", lambda p: rooms)
    monkeypatch.setattr("yeti.main.refresh", refresh)
    with TestClient(create_app(settings)) as client:
        yield client, access, rooms, users


async def private_bedroom(rooms, users):
    room = await rooms.upsert_room("Arnav's Bedroom", "Arnav's Bedroom")
    await make_private(rooms, users, room.id, OWNER.id)


def test_a_flatmate_on_discord_cannot_use_arnavs_private_room_but_arnav_can(world):
    client, access, rooms, users = world
    import asyncio

    asyncio.run(private_bedroom(rooms, users))
    sam = client.post("/v1/chat", json={"message": "lamp on"}, headers=bot("222"))
    assert events(sam.text)[-1][0] == "done"
    assert [c["result"] for c in access.calls] == ["denied"]
    arnav = client.post("/v1/chat", json={"message": "lamp on"}, headers=bot("111"))
    assert events(arnav.text)[-1][0] == "done"
    assert [c["result"] for c in access.calls] == ["denied", "ok"]


def test_an_unlinked_discord_account_gets_no_home_at_all(world):
    client, access, rooms, users = world
    client.post("/v1/chat", json={"message": "lamp on"}, headers=bot("999"))
    assert access.calls == []  # a guest has no home tool
