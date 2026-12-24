"""The phone's fake answers only in core's shapes: every body it serves is checked against core's
OpenAPI for that route, and a field core's schema lacks fails. The fake once invented weather and
commute fields, and the screens that read them never worked against core."""

import copy
import importlib.util
import json
import re

import jsonschema
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from tests.memory import boot
from tests.test_fake_core import FAKE

# Bodies that are not JSON, and the chat stream, which has its own test below.
NOT_JSON = {"/v1/wardrobe/items/{item_id}/photo", "/v1/wardrobe/collages/{file}", "/v1/chat"}
PARAMS = {"approval_id": "ap1", "item_id": "u1", "file": "s1-1.png", "note_id": "note-1",
          "day": "2026-10-14", "name": "morning"}  # fmt: skip
BODIES = {
    "/v1/approvals/{approval_id}/decision": {"decision": "approve", "proof": {}},
    "/v1/proposals/{proposal_id}/decision": {"decision": "approve"},
    "/v1/devices/approval-key": {"platform": "ios", "public_key": "k"},
    "/v1/devices": {"platform": "ios", "public_key": "k"},
}


def closed(node):
    """The same schema, but an object that lists its fields accepts no others."""
    if isinstance(node, dict):
        out = {k: closed(v) for k, v in node.items()}
        if "properties" in node and "additionalProperties" not in node:
            out["additionalProperties"] = False
        return out
    return [closed(v) for v in node] if isinstance(node, list) else node


@pytest.fixture
def both(make_settings, monkeypatch):
    pytest.importorskip("uvicorn", reason="the fake imports uvicorn")
    spec = importlib.util.spec_from_file_location("fake_core", FAKE)
    fake = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fake)
    client, *_ = boot(make_settings, monkeypatch)
    return fake, client.app.openapi()


def check(doc: dict, schema: dict, body, where: str) -> list[str]:
    full = closed({**copy.deepcopy(schema), "components": doc["components"]})
    validator = jsonschema.Draft202012Validator(full)
    return [f"{where}: {e.json_path} {e.message[:160]}" for e in validator.iter_errors(body)]


def test_every_answer_the_fake_gives_is_cores_shape(both):
    fake, doc = both
    problems, checked = [], 0
    with TestClient(fake.app) as client:
        for route in [r for r in fake.app.routes if isinstance(r, APIRoute)]:
            path = route.path
            if path == "/__reset" or path in NOT_JSON:
                continue
            url = re.sub(r"\{(\w+)\}", lambda m: PARAMS.get(m[1], "x"), path)
            for method in sorted(route.methods):
                client.post("/__reset")
                got = client.request(
                    method, url, json=BODIES.get(path, {}), params={"decision": "approve",
                    "device_id": "dev-android", "query": "dune", "kind": "movie"},
                )  # fmt: skip
                where = f"{method} {path}"
                declared = doc["paths"][path][method.lower()]["responses"]
                if str(got.status_code) not in declared:
                    problems.append(f"{where}: core never answers {got.status_code}")
                    continue
                if got.status_code == 204:
                    continue
                schema = declared[str(got.status_code)]["content"]["application/json"]["schema"]
                problems += check(doc, schema, got.json(), where)
                checked += 1
    assert checked > 30  # the routes were really read
    assert problems == [], "\n".join(problems)


def test_the_fakes_chat_events_are_cores_shapes(both):
    fake, doc = both
    stream = doc["components"]["schemas"]["ChatStream"]["properties"]
    problems, seen = [], set()
    with TestClient(fake.app) as client:
        for message in ("hello fast", "what should I wear", "should I buy this",
                        "lamp off every night", "search the web fast"):  # fmt: skip
            text = client.post("/v1/chat", json={"message": message}).text
            for name, data in re.findall(r"event: (\w+)\ndata: (.*)\n\n", text):
                seen.add(name)
                if name in stream:
                    problems += check(doc, stream[name], json.loads(data), f"{message}: {name}")
    assert {"done", "card"} <= seen
    assert problems == [], "\n".join(problems)


def test_the_check_refuses_a_made_up_field(both):
    _, doc = both
    schema = {"$ref": "#/components/schemas/TodayOut"}
    week = {"week_start": "2026-10-12", "days": [], "done": 0, "target": 3}
    brief = {"weather_sub": "High 16"}
    body = {"brief": brief, "leave_by": None, "reminders": [], "shopping_open": 0}
    body["office_week"] = week
    assert any("weather_sub" in p for p in check(doc, schema, body, "today"))
