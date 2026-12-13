"""Every P0 feature, asked through the Discord entry as a linked partner and as a linked flatmate.
The model is scripted to call one tool and repeat what it returned, so each row shows the real
tool ran as that person. A feature that worked only in the web app would fail here."""

import json
from datetime import date

import pytest
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall

from tests.memory import boot
from tests.test_chat import Models, events

TOKEN = "discord-service-token-0123456789"
PEOPLE = {"partner": "222", "flatmate": "333"}
TOMORROW = date(2026, 11, 20).isoformat()

# feature, tool, arguments, words the answer must hold
CASES = [
    ("chat", None, {}, "hello"),
    (
        "reminder: set",
        "set_reminder",
        {"text": "call the plumber", "when": "2099-03-01T09:00"},
        "Set a reminder",
    ),
    ("reminder: list", "list_reminders", {}, None),
    (
        "reminder: by place",
        "set_reminder",
        {"text": "water plants", "place": "Home", "event": "arrive"},
        None,
    ),
    ("timer", "start_timer", {"minutes": 10, "label": "pasta"}, "10 minutes"),
    ("list: add", "add_item", {"text": "milk"}, "milk"),
    ("list: read", "list_items", {}, None),
    ("note: add", "add_note", {"body": "wifi is on the fridge", "scope": "personal"}, None),
    ("note: search", "search_notes", {"query": "wifi"}, None),
    ("media: search", "search_media", {"kind": "movie", "query": "Dune"}, None),
    ("media: my requests", "my_requests", {}, None),
    ("media: downloads", "queue_status", {}, None),
    ("office: plan", "plan_day", {"when": TOMORROW, "kind": "home"}, None),
    ("office: week", "office_week", {}, "office days"),
    ("calendar", "calendar_events", {"when": "today"}, None),
    ("web: search", "web_search", {"query": "dublin weather"}, None),
]


def echoing(tool, args):
    """Calls `tool` once, then says what it returned. With no tool, it just says hello."""

    async def stream(messages, info):
        returned = [
            p for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)
        ]
        if tool is None:
            yield "hello"
        elif returned:
            yield str(returned[-1].content)
        else:
            yield {0: DeltaToolCall(name=tool, json_args=json.dumps(args))}

    return stream


@pytest.fixture
def world(make_settings, monkeypatch):
    models = Models(echoing(None, {}))
    c, users, access = boot(
        make_settings, monkeypatch, models=models, yeti_discord_service_token=TOKEN,
        discord_owner_id="111",
    )  # fmt: skip
    with c:
        for role, discord_id in PEOPLE.items():
            users.linked[discord_id] = next(u for u in users.users.values() if u.role == role)
        yield c, models, access


def ask(client, models, discord_id, tool, args):
    models.stream = echoing(tool, args)
    headers = {"Authorization": f"Bearer {TOKEN}", "X-Discord-User-Id": discord_id}
    reply = client.post("/v1/chat", json={"message": "do it"}, headers=headers)
    evs = events(reply.text)
    text = "".join(d["text"] for n, d in evs if n == "text")
    return text, evs[-1]


@pytest.mark.parametrize("role", PEOPLE)
@pytest.mark.parametrize(("feature", "tool", "args", "expect"), CASES, ids=[c[0] for c in CASES])
def test_every_feature_works_for_a_linked_member(world, role, feature, tool, args, expect):
    client, models, _ = world
    text, last = ask(client, models, PEOPLE[role], tool, args)
    print(role, feature, "->", last[1].get("status"), repr(text[:150]))
    assert last[0] == "done" and last[1]["status"] == "ok", text
    if expect:
        assert expect in text


@pytest.mark.parametrize("role", PEOPLE)
def test_what_one_message_adds_the_next_one_reads(world, role):
    client, models, _ = world
    ask(client, models, PEOPLE[role], "add_item", {"text": "oat milk", "personal": False})
    text, _ = ask(client, models, PEOPLE[role], "list_items", {})
    assert "oat milk" in text  # a shared list is read out in a channel


# These ask for a person's say-so, so the answer is "waiting", never "done".
GATED = [
    ("email", "send_email", {"person": "marco", "subject": "hi", "body": "hello"}),
    (
        "home: front door",
        "home_assistant",
        {"tool": "HassTurnOn", "arguments": {"name": "front door"}},
    ),
]


@pytest.mark.parametrize("role", PEOPLE)
@pytest.mark.parametrize(("feature", "tool", "args"), GATED, ids=[g[0] for g in GATED])
def test_a_risky_action_waits_for_approval_on_the_persons_own_device(
    world, role, feature, tool, args
):
    client, models, access = world
    text, last = ask(client, models, PEOPLE[role], tool, args)
    print(role, feature, "->", last[1].get("status"), repr(text[:120]))
    assert last[1]["status"] == "awaiting_approval"
