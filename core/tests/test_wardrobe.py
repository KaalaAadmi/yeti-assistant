"""The wardrobe: the Engine does the work, YETI takes no photo, and it is Arnav's alone."""

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import httpx2
import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import DeltaToolCall

from tests.memory import boot
from tests.test_chat import Models, events
from tests.test_home import ARNAV, JESS, MARCO, PRIYA, who
from yeti import connectors
from yeti.clock import FixedClock
from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.events import Event
from yeti.connectors.wardrobe import Engine, Missing, segment
from yeti.wardrobe import Wardrobe

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
DAY = NOW.date()
OTHERS = [MARCO, PRIYA, JESS]
NAMES = ("Navy overshirt", "Black knit", "Dark chinos", "White trainers", "Grey tee", "Rust tee")
TOKEN = "discord-service-token-0123456789"
BOT = {"Authorization": f"Bearer {TOKEN}", "X-Discord-User-Id": "111"}
PHOTO = "https://cdn.discordapp.com/attachments/1/2/jacket.jpg?sig=abc"


class Model(Models):
    """Calls one tool, then says Done. It records what it was offered and what it was shown."""

    def __init__(self, tool="", args=None):
        super().__init__(self.reply)
        self.tool, self.args = tool, args or {}
        self.offered, self.seen, self.returned = set(), [], []

    async def reply(self, messages, info):
        self.offered |= {t.name for t in info.function_tools}
        self.seen += [p.content for m in messages for p in m.parts if isinstance(p, UserPromptPart)]
        back = [p for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
        if back or not self.tool:
            self.returned += [p.content for p in back]
            yield "Done."
        else:
            yield {0: DeltaToolCall(name=self.tool, json_args=json.dumps(self.args))}


class Diary:
    fake = True

    def __init__(self, *titles):
        self.events = [
            Event(t, NOW + timedelta(hours=11), NOW + timedelta(hours=12)) for t in titles
        ]

    async def list_events(self, start, end):
        return self.events


@pytest.fixture
def house(make_settings, monkeypatch):
    client, _, access = boot(
        make_settings,
        monkeypatch,
        models=Model(),
        yeti_discord_service_token=TOKEN,
        discord_owner_id="111",
    )
    with client:
        st = client.app.state
        st.clock = FixedClock(NOW)
        diary(st)
        yield client, st, access


def diary(st, *titles):
    async def calendar(user):
        return Diary(*titles)

    st.sources.calendar = calendar


def paths(st):
    return [path for _, path, _ in st.fake_wardrobe.log]


def posts(st, path):
    return [body for method, p, body in st.fake_wardrobe.log if method == "POST" and p == path]


def say(client, headers, text="what should I wear", **body):
    return events(client.post("/v1/chat", json={"message": text, **body}, headers=headers).text)


def cards(got, kind):
    return [d for n, d in got if n == "card" and d["kind"] == kind]


def ask(client, st, tool, args=None, text="what should I wear", headers=ARNAV, **body):
    st.chat.models = Model(tool, args)
    return say(client, headers, text, **body), st.chat.models


def outfit(client, occasion=""):
    got = client.post("/v1/wardrobe/outfits", json={"occasion": occasion}, headers=ARNAV)
    assert got.status_code == 200, got.text
    return got.json()


# --- the adapter keeps to the documented routes ---------------------------------------------------


def test_the_fake_engine_serves_exactly_the_documented_routes(make_settings):
    doc = Path(__file__).resolve().parents[2] / "docs" / "wardrobe-engine-api.md"
    table = doc.read_text().split("## Routes")[1].split("\n## ")[0]
    documented = set(re.findall(r"^\| (GET|POST|PATCH|PUT|DELETE) \| `([^`]+)`", table, re.M))
    served = {
        (method, route.path)
        for route in connectors.fake_wardrobe.FakeWardrobe().asgi.routes
        for method in route.methods - {"HEAD"}
    }
    assert len(documented) == 17
    assert served == documented


def test_the_fake_engines_answers_have_the_documented_shapes():
    """Routes alone don't show drift: the wrappers and the nested review are documented too."""
    app = connectors.fake_wardrobe.FakeWardrobe()
    link = {"url": "https://shop.example/j"}

    async def run():
        transport = httpx2.ASGITransport(app=app.asgi)
        async with httpx2.AsyncClient(transport=transport, base_url="http://engine") as http:
            made = (await http.post("/outfits", json={"occasion": "date"})).json()
            more = (await http.post("/outfits/1/another")).json()
            check = (await http.post("/buy-check", json=link)).json()
            second = (await http.post("/buy-check/1/second-opinion")).json()
            sets = (await http.get("/outfit-sets")).json()
            checks = (await http.get("/buy-checks")).json()
            redo = (await http.patch("/items/T-001", json={"cutout": "redo"})).json()
            await http.get("/catalogue")
            later = (await http.get("/items/T-001")).json()
            bought = (await http.post("/buy-check/1/decision", json={"decision": "bought"})).json()
        return made, more, check, second, sets, checks, redo, later, bought

    made, more, check, second, sets, checks, redo, later, bought = asyncio.run(run())
    # per object, transcribed from "Exact shapes" and the routes table: a field that file does not
    # list, at the level it lists it, fails here
    outfits = {"set_id", "outfits", "text", "collages", "request", "weather", "rejected", "dropped"}
    outfit = {
        "suggestion_id", "rank", "name", "top", "layers", "bottom", "shoes", "accessories",
        "styling", "needs", "why", "conditions", "items", "item_ids", "collage",
    }  # fmt: skip
    for got in (made, more):
        assert set(got) == outfits and all(set(o) == outfit for o in got["outfits"])
        assert set(got["request"]) == {"occasion", "location", "when", "date", "start", "end"}
        assert set(got["weather"]) == {"source"}
    assert set(check) == {
        "status", "id", "candidate", "notes", "first_pass", "pairs_check", "review",
        "second_opinion", "text",
    }  # fmt: skip
    assert set(check["candidate"]) == {"source", "colourways", "fetch_status", "my_note", "product"}
    assert set(check["candidate"]["product"]) <= {"name", "brand", "offers", "material"}
    assert set(check["first_pass"]) == {
        "verdict", "condition", "reason", "colourway", "decided_by", "pairs", "redundant_with",
        "fills_gap", "beats_it", "buy_instead", "unassessed_colours",
    }  # fmt: skip
    assert set(check["first_pass"]["colourway"]) == {"pick", "ranked"}
    assert set(check["first_pass"]["colourway"]["ranked"][0]) == {"colour", "works", "note"}
    assert set(check["first_pass"]["decided_by"][0]) == {"check", "finding"}
    assert set(check["first_pass"]["pairs"][0]) == {"items", "occasion"}
    assert set(check["pairs_check"]) == {"valid_pairs", "dropped", "notes"}
    assert set(second) == {"id", "requested_at", "review", "text"}
    assert set(second["review"]) == {
        "agree", "verdict", "condition", "colourway", "reason", "corrections",
    }  # fmt: skip
    assert set(sets) == {"sets"} and set(checks) == {"checks"}
    assert set(sets["sets"][0]) == {
        "id", "created_at", "request", "source", "previous_set_id", "suggestions",
    }  # fmt: skip
    assert set(sets["sets"][0]["suggestions"][0]) == {
        "id", "rank", "name", "item_ids", "has_collage", "chosen_at",
    }  # fmt: skip
    assert set(checks["checks"][0]) == {
        "id", "created_at", "url", "note", "product_name", "first_verdict", "second_opinions",
        "decision", "item_id",
    }  # fmt: skip
    assert set(checks["checks"][0]["second_opinions"][0]) == {"requested_at", "verdict", "agree"}
    verdicts = {check["first_pass"]["verdict"], second["review"]["verdict"]}
    assert verdicts <= {"BUY", "SKIP", "BUY_ONLY_IF"}
    assert redo["cutout"] == "none" and later["cutout"] == "ok"
    assert bought["item"]["cutout"] == "none" and bought["item"]["source"] == "purchase"


def documented_outfit_body() -> dict:
    doc = Path(__file__).resolve().parents[2] / "docs" / "wardrobe-engine-api.md"
    section = doc.read_text().split("**`POST /outfits` body**")[1]
    return json.loads(section.split("```json")[1].split("```")[0])


def test_the_fake_reads_an_outfit_request_as_the_engine_does():
    """The fields come from the documented body. No `occasion` is a 422; extras are ignored."""
    fake = connectors.fake_wardrobe
    assert set(fake.OutfitRequest.model_fields) == set(documented_outfit_body())
    app = fake.FakeWardrobe()

    async def run():
        transport = httpx2.ASGITransport(app=app.asgi)
        async with httpx2.AsyncClient(transport=transport, base_url="http://engine") as http:
            old = {"request": "dinner", "weather": "rain", "source": "chat"}
            none = await http.post("/outfits", json=old)
            bad = await http.post("/outfits", json={"occasion": "dinner", "source": "email"})
            extra = await http.post("/outfits", json=documented_outfit_body() | {"weather": "x"})
            sets = await http.get("/outfit-sets")
        return none, bad, extra, sets.json()["sets"]

    none, bad, extra, sets = asyncio.run(run())
    assert (none.status_code, bad.status_code, extra.status_code) == (422, 422, 200)
    assert "detail" in none.json()
    assert set(sets[0]["request"]) == {
        "occasion", "location", "when", "date", "start", "end", "window", "season",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("typed", "when", "expected"),
    [
        ("", "", {"occasion": "dinner", "date": str(DAY), "start": "19:00"}),
        ("gym", "", {"occasion": "gym", "date": str(DAY)}),
        ("gym", "tomorrow night", {"occasion": "gym", "when": "tomorrow night"}),
    ],
)
def test_yeti_sends_only_the_documented_body(house, typed, when, expected):
    client, st, _ = house
    st.chat.clock = FixedClock(NOW)
    diary(st, "Dinner with Priya")
    ask(client, st, "get_outfit", {"occasion": typed, "when": when})
    (body,) = posts(st, "/outfits")
    assert body == expected | {"source": "chat"}
    assert set(body) <= set(documented_outfit_body())


def test_an_outfit_for_another_time_borrows_nothing_from_today(house):
    client, st, _ = house
    st.chat.clock = FixedClock(NOW)
    diary(st, "Dinner with Priya")
    got, _ = ask(client, st, "get_outfit", {"when": "tomorrow night"})
    (body,) = posts(st, "/outfits")
    assert body == {"occasion": "everyday", "when": "tomorrow night", "source": "chat"}
    (card,) = cards(got, "outfit")
    assert card["title"] == "Tomorrow night"


def test_tonight_is_still_today_and_keeps_its_dinner(house):
    client, st, _ = house
    st.chat.clock = FixedClock(NOW)
    diary(st, "Dinner with Priya")
    got, _ = ask(client, st, "get_outfit", {"when": "tonight"})
    (body,) = posts(st, "/outfits")
    assert body == {"occasion": "dinner", "when": "tonight", "source": "chat"}
    assert cards(got, "outfit")[0]["title"] == "Today · dinner at 19:00"


def test_another_set_for_another_day_is_not_titled_today(house):
    client, st, _ = house
    st.chat.clock = FixedClock(NOW)
    ask(client, st, "get_outfit", {"when": "tomorrow night"})
    got, _ = ask(client, st, "get_outfit", {"another": True}, "something else")
    assert cards(got, "outfit")[0]["title"] == "Tomorrow night"


def test_an_event_already_over_sends_no_start_time(house):
    client, st, _ = house
    diary(st, "Dinner with Priya")
    st.clock = FixedClock(NOW.replace(hour=21))
    outfit(client)
    (body,) = posts(st, "/outfits")
    assert body == {"occasion": "dinner", "date": str(DAY), "source": "screen"}


def test_an_outfit_with_nothing_to_go_on_still_names_an_occasion(house):
    client, st, _ = house
    outfit(client)
    (body,) = posts(st, "/outfits")
    assert body == {"occasion": "everyday", "date": str(DAY), "source": "screen"}


def test_history_shows_the_occasion_and_the_window(house):
    client, _, _ = house
    outfit(client, "dinner")
    (past,) = client.get("/v1/wardrobe/history", headers=ARNAV).json()["outfit_sets"]
    occasion, window = past["request"].split(" · ")
    assert occasion == "dinner" and window


def test_each_outfit_reads_its_own_collage_never_a_position_in_the_list(house):
    client, st, _ = house
    st.fake_wardrobe.bare = {1}  # the first has none, so a positional match would give it rank 2's
    made = outfit(client)
    first, second = made["outfits"]
    assert first["collage"] is None and second["collage"] == f"s{made['set_id']}-2.png"


@pytest.mark.parametrize(
    "product, name", [({"name": "Field jacket"}, "Field jacket"), ({}, "This item")]
)
def test_a_buy_check_is_named_from_the_shops_product_and_keeps_its_condition(product, name):
    def engine_says(request):
        return httpx2.Response(
            200,
            json={
                "status": "ok", "id": 1, "candidate": {"name": "Wrong level", "product": product},
                "first_pass": {"verdict": "BUY_ONLY_IF", "condition": "it is under 80 euro.",
                               "reason": "It fills a gap."},
            },
        )  # fmt: skip

    st = SimpleNamespace()
    wardrobe = Wardrobe(st)
    wardrobe.engine = lambda user: asyncio.sleep(
        0,
        Engine(
            lambda: httpx2.AsyncClient(
                transport=httpx2.MockTransport(engine_says), base_url="http://engine"
            ),
            fake=True,
        ),
    )
    got = asyncio.run(wardrobe.buy_check(None, "https://shop.example/j"))
    assert (got.name, got.verdict) == (name, "buy with a condition")
    assert got.reason == "Only if it is under 80 euro. It fills a gap."


def test_an_old_check_says_to_run_it_again():
    def old(request):
        return httpx2.Response(400, json={"error": "made before the change"})

    engine = Engine(
        lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(old), base_url="http://engine"),
        fake=False,
    )
    with pytest.raises(Refused, match="Run the buy check again"):
        asyncio.run(engine.second_opinion(1))


def test_wearing_number_one_means_the_set_he_saw_last(house):
    client, st, _ = house
    ask(client, st, "get_outfit", {"occasion": "date"})  # a chat set
    newer = outfit(client)  # then a newer one on a screen
    ask(client, st, "log_worn", {"number": 1}, "wearing number 1")
    assert posts(st, "/wears") == [{"suggestion_id": newer["outfits"][0]["suggestion_id"]}]


def test_an_empty_another_set_is_not_the_one_he_wears_or_keeps(house):
    client, st, _ = house
    made = outfit(client)
    while made["outfits"]:
        kept = made
        url = f"/v1/wardrobe/outfits/{made['set_id']}/another"
        made = client.post(url, headers=ARNAV).json()
    ask(client, st, "log_worn", {"number": 1}, "wearing number 1")
    assert posts(st, "/wears") == [{"suggestion_id": kept["outfits"][0]["suggestion_id"]}]


def test_today_does_not_wait_for_a_slow_engine(house, monkeypatch):
    client, st, _ = house
    st.office.planned = office
    release = asyncio.Event()
    real, calls = st.wardrobe.outfit, []

    async def slow(*args, **kwargs):
        calls.append(1)
        await release.wait()
        return await real(*args, **kwargs)

    monkeypatch.setattr(st.wardrobe, "outfit", slow)
    monkeypatch.setattr("yeti.wardrobe.TODAY_WAIT", 0.05)
    for _ in range(2):
        assert client.get("/v1/today", headers=ARNAV).json()["outfit"] is None
    assert len(calls) == 1  # the one request is still running
    client.portal.call(release.set)
    assert client.get("/v1/today", headers=ARNAV).json()["outfit"]["outfits"]


def test_a_failed_suggestion_is_not_asked_for_again_at_once(house, monkeypatch):
    client, st, _ = house
    st.office.planned = office
    calls = []

    async def broken(*args, **kwargs):
        calls.append(1)
        raise ConnectorError("down")

    monkeypatch.setattr(st.wardrobe, "outfit", broken)
    for _ in range(2):
        assert client.get("/v1/today", headers=ARNAV).status_code == 200
    assert len(calls) == 1
    st.clock = FixedClock(NOW + timedelta(minutes=11))
    client.get("/v1/today", headers=ARNAV)
    assert len(calls) == 2


async def office(*args):
    return "office"


def test_a_read_only_engine_is_never_written_to():
    engine = Engine(lambda: pytest.fail("nothing may be sent"), fake=False, can_write=False)
    for call in (engine.sync(), engine.wear({}), engine.buy_check({}), engine.second_opinion(1)):
        with pytest.raises(Refused):
            asyncio.run(call)


@pytest.mark.parametrize("bad", ["../catalogue", "T-001/photo", "a b", "", "x" * 41, "%2e%2e"])
def test_an_id_is_one_path_segment(bad):
    with pytest.raises(Missing):
        segment(bad)


# --- the screen -------------------------------------------------------------------------------


def test_the_screen_lists_what_the_engine_has_and_asks_it_for_no_outfit(house):
    client, st, _ = house
    got = client.get("/v1/wardrobe", headers=ARNAV).json()
    assert got["demo"] is True
    assert got["suggest"] == {"office_days": True, "before_events": True, "every_morning": False}
    pending = [i for i in got["items"] if i["status"] == "pending"]
    assert [i["id"] for i in pending] == ["T-004", "L-004"]
    assert pending[1]["possible_same_as"] == "L-003"
    assert posts(st, "/outfits") == []


def test_accept_same_as_discard_correct_and_wash(house):
    client, st, _ = house
    url = "/v1/wardrobe/items"
    same = client.post(f"{url}/L-004/resolve", json={"action": "same"}, headers=ARNAV)
    assert same.json()["status"] == "merged"
    ok = client.post(f"{url}/T-004/resolve", json={"action": "accept"}, headers=ARNAV)
    assert ok.json()["status"] == "active"
    fixed = client.patch(f"{url}/T-004", json={"overrides": {"colour": "red"}}, headers=ARNAV)
    assert fixed.json()["colour"] == "red"
    wash = client.patch(f"{url}/T-004", json={"status": "out"}, headers=ARNAV)
    assert wash.json()["status"] == "out"
    back = client.patch(f"{url}/T-004", json={"status": "back"}, headers=ARNAV)
    assert back.json()["status"] == "active"
    crop = client.patch(f"{url}/T-004", json={"cutout": "use_crop"}, headers=ARNAV)
    assert crop.json()["cutout"] == "use_crop"
    assert client.post("/v1/wardrobe/sync", headers=ARNAV).json()["text"].startswith("Synced")
    gone = client.post(f"{url}/T-999/resolve", json={"action": "discard"}, headers=ARNAV)
    assert gone.status_code == 404


def test_pictures_are_served_to_arnav_and_never_cached(house):
    client, *_ = house
    made = outfit(client)
    for url in (
        "/v1/wardrobe/items/T-001/photo",
        "/v1/wardrobe/items/T-001/photo?kind=crop",
        f"/v1/wardrobe/collages/{made['outfits'][0]['collage']}",
    ):
        got = client.get(url, headers=ARNAV)
        assert got.content.startswith(b"\x89PNG"), url
        assert got.headers["cache-control"] == "private, no-store"
    assert client.get("/v1/wardrobe/collages/nope.png", headers=ARNAV).status_code == 404
    assert client.get("/v1/wardrobe/collages/..%2Fx.png", headers=ARNAV).status_code == 404


def test_another_set_repeats_nothing_and_says_when_nothing_is_left(house):
    client, st, _ = house
    made = outfit(client)
    shown = set()
    for _ in range(40):
        combos = [tuple(i["id"] for i in o["items"]) for o in made["outfits"]]
        assert not shown & set(combos)
        shown |= set(combos)
        if not combos:
            break
        url = f"/v1/wardrobe/outfits/{made['set_id']}/another"
        made = client.post(url, headers=ARNAV).json()
    assert made["outfits"] == [] and "Nothing new" in made["text"] and len(shown) > 4


def test_wore_this_and_the_history(house):
    client, st, _ = house
    first = outfit(client)
    second = client.post(f"/v1/wardrobe/outfits/{first['set_id']}/another", headers=ARNAV).json()
    chosen = second["outfits"][0]["suggestion_id"]
    worn = client.post("/v1/wardrobe/worn", json={"suggestion_id": chosen}, headers=ARNAV)
    assert worn.status_code == 204
    assert posts(st, "/wears") == [{"suggestion_id": chosen}]
    sets = client.get("/v1/wardrobe/history", headers=ARNAV).json()["outfit_sets"]
    assert [s["set_id"] for s in sets] == [second["set_id"], first["set_id"]]
    assert sets[0]["previous_set_id"] == first["set_id"]
    assert [o["worn"] for o in sets[0]["outfits"]] == [True, False]
    assert sets[0]["source"] == "screen"
    neither = client.post("/v1/wardrobe/worn", json={}, headers=ARNAV)
    bad = client.post("/v1/wardrobe/worn", json={"item_ids": ["nope"]}, headers=ARNAV)
    assert neither.status_code == 422 and bad.status_code == 400 and len(posts(st, "/wears")) == 1


# --- Today and the brief ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("titles", "plan", "patch", "offered"),
    [
        ((), None, {}, False),
        ((), "office", {}, True),
        ((), "office", {"office_days": False}, False),
        (("Job interview",), None, {}, True),
        (("Job interview",), None, {"before_events": False}, False),
        (("Stand-up",), None, {}, False),
        ((), None, {"every_morning": True}, True),
    ],
)
def test_today_offers_an_outfit_only_when_a_toggle_calls_for_one(
    house, titles, plan, patch, offered
):
    client, st, _ = house
    diary(st, *titles)
    if plan:
        client.put(f"/v1/office-days/{DAY}", json={"planned": plan}, headers=ARNAV)
    client.patch("/v1/wardrobe/settings", json=patch, headers=ARNAV)
    assert (client.get("/v1/today", headers=ARNAV).json()["outfit"] is not None) is offered


def test_opening_today_twice_makes_one_set(house):
    client, st, _ = house
    client.patch("/v1/wardrobe/settings", json={"every_morning": True}, headers=ARNAV)
    first = client.get("/v1/today", headers=ARNAV).json()["outfit"]
    assert client.get("/v1/today", headers=ARNAV).json()["outfit"] == first
    assert [b["source"] for b in posts(st, "/outfits")] == ["today"]
    url = f"/v1/wardrobe/outfits/{first['set_id']}/another"
    moved = client.post(url, headers=ARNAV).json()
    today = client.get("/v1/today", headers=ARNAV).json()["outfit"]
    assert today["set_id"] == moved["set_id"] != first["set_id"]


def test_the_engine_is_told_only_the_kind_of_a_matching_event(house):
    client, st, _ = house
    diary(st, "Chemo review", "Dinner with Priya")
    assert outfit(client)["title"] == "Today · dinner at 19:00"
    (body,) = posts(st, "/outfits")
    assert body["occasion"] == "dinner" and "Chemo" not in str(body) and "Priya" not in str(body)


def test_the_brief_names_no_item(house):
    client, st, _ = house
    client.put(f"/v1/office-days/{DAY}", json={"planned": "office"}, headers=ARNAV)
    text = client.post("/v1/today/brief", headers=ARNAV).json()["brief"]["text"]
    assert "Outfit: your outfit is on Today." in text and not any(n in text for n in NAMES)
    # the one set is the Today screen's, made for the response, not by the brief
    assert [b["source"] for b in posts(st, "/outfits")] == ["today"]


def test_no_push_notice_or_discord_message_names_an_item(house):
    client, st, _ = house
    sent = []
    real = st.outbox.notify

    async def spy(*a, **kw):
        sent.append((a, kw))
        return await real(*a, **kw)

    st.outbox.notify = spy
    client.put(f"/v1/office-days/{DAY}", json={"planned": "office"}, headers=ARNAV)
    client.post("/v1/today/brief", headers=ARNAV)
    assert sent and not any(n in str(sent) for n in NAMES)


# --- chat -----------------------------------------------------------------------------------------


def test_get_outfit_is_private_and_asks_the_engine_once(house):
    client, st, access = house
    st.chat.clock = FixedClock(NOW)
    got, model = ask(client, st, "get_outfit", {"occasion": "date in town"})
    assert model.roles == ["yeti-fast", "yeti-private"]
    (body,) = posts(st, "/outfits")
    assert body == {"occasion": "date in town", "date": str(DAY), "source": "chat"}
    (card,) = cards(got, "outfit")
    assert len(card["outfits"]) == 2 and card["outfits"][0]["collage"]
    assert dict(got)["done"]["data_class"] == "private"


def test_show_me_something_else_and_wearing_number_one(house):
    client, st, _ = house
    ask(client, st, "get_outfit")
    got, _ = ask(client, st, "get_outfit", {"another": True}, "something else")
    (card,) = cards(got, "outfit")
    assert paths(st).count("/outfits/1/another") == 1 and card["set_id"] == 2
    ask(client, st, "log_worn", {"number": 1}, "wearing number 1")
    assert posts(st, "/wears") == [{"suggestion_id": card["outfits"][0]["suggestion_id"]}]


def test_log_worn_by_name_writes_once(house):
    client, st, _ = house
    _, model = ask(client, st, "log_worn", {"items": ["grey tee"]}, "I wore the grey tee")
    assert posts(st, "/wears") == [{"item_ids": ["T-002"]}]
    assert model.roles[-1] == "yeti-private"


def test_a_size_on_a_list_read_back_later_stays_private(house):
    client, st, _ = house
    ask(client, st, "add_item", {"text": "jeans W32"}, "add jeans to the list")
    got, model = ask(client, st, "list_items", {}, "what's on the list?")
    assert model.roles[-1] == "yeti-private" and dict(got)["done"]["data_class"] == "private"


def test_buy_check_takes_only_a_link_he_sent(house):
    client, st, _ = house
    text = "should I get this? https://shop.example/jacket"
    args = {"url": "https://shop.example/jacket"}
    got, model = ask(client, st, "buy_check", args, text)
    assert posts(st, "/buy-check") == [{"url": "https://shop.example/jacket"}]
    (card,) = cards(got, "verdict")
    assert card["verdict"] == "skip" and model.roles[-1] == "yeti-private"
    _, model = ask(client, st, "buy_check", {"url": "http://192.168.1.1/admin"}, "buy this?")
    assert len(posts(st, "/buy-check")) == 1 and "link" in model.returned[0]


def test_a_photo_in_his_dm_goes_to_the_engine_and_to_no_model(house):
    client, st, _ = house
    got, model = ask(
        client, st, "buy_check", text="buy this?", headers=BOT, dm=True, image_urls=[PHOTO]
    )
    assert posts(st, "/buy-check") == [{"image_urls": [PHOTO]}]
    assert cards(got, "verdict") and "(A photo is attached.)" in model.seen[-1]
    assert PHOTO not in str(model.seen)


@pytest.mark.parametrize(
    ("headers", "dm", "url"),
    [
        (BOT, False, PHOTO),  # a channel
        (ARNAV, True, PHOTO),  # not the bot: the web may not send either field
        (BOT, True, "http://cdn.discordapp.com/a.jpg"),
        (BOT, True, "https://evil.example/a.jpg"),
        (BOT, True, "https://cdn.discordapp.com@evil.example/a.jpg"),
    ],
)
def test_no_other_picture_address_reaches_the_engine(house, headers, dm, url):
    client, st, _ = house
    ask(client, st, "buy_check", text="buy this?", headers=headers, dm=dm, image_urls=[url])
    assert posts(st, "/buy-check") == []


def test_a_shared_discord_channel_gets_no_outfit_and_no_buy_check(house):
    client, st, _ = house
    got, model = ask(client, st, "get_outfit", headers=BOT)
    assert model.returned == ["Your outfit is in the app, on the Wardrobe screen. (demo data)"]
    assert not cards(got, "outfit") and dict(got)["done"]["data_class"] == "private"
    assert "buy_check" not in model.offered and {"get_outfit", "log_worn"} <= model.offered
    text = "buy? https://shop.example/x"
    ask(client, st, "buy_check", {"url": "https://shop.example/x"}, text, headers=BOT)
    assert posts(st, "/buy-check") == []


def test_arnavs_dm_gets_the_engines_own_words(house):
    client, st, _ = house
    got, model = ask(client, st, "get_outfit", headers=BOT, dm=True)
    assert model.returned[0].startswith("1. ") and posts(st, "/outfits")[0]["source"] == "discord"


# --- the second opinion: his tap, never a tool ----------------------------------------------------


def judged(client, st):
    ask(client, st, "buy_check", {"url": "https://shop.example/j"}, "https://shop.example/j")


def test_no_tool_the_model_can_call_reaches_the_second_opinion(house):
    client, st, _ = house
    judged(client, st)
    text = "second opinion please https://shop.example/j"
    offered = ask(client, st, "", text=text)[1].offered
    assert not [t for t in offered if "opinion" in t]
    args = {"url": "https://shop.example/j", "number": 1, "another": True, "items": ["Grey tee"]}
    for tool in sorted(offered & {"get_outfit", "log_worn", "buy_check"}):
        ask(client, st, tool, {k: v for k, v in args.items() if tool in USES[k]}, text)
    assert posts(st, "/buy-check") and not [p for p in paths(st) if "second-opinion" in p]


USES = {"url": ("buy_check",), "number": ("log_worn",), "another": ("get_outfit",), "items": ()}


def test_the_second_opinion_is_arnavs_button(house):
    client, st, _ = house
    judged(client, st)
    url = "/v1/wardrobe/buy-checks/1/second-opinion"
    for headers in [*OTHERS, {}]:
        assert client.post(url, headers=headers).status_code == 404
    assert not [p for p in paths(st) if "second-opinion" in p]
    got = client.post(url, headers=ARNAV).json()
    assert got["verdict"] == "buy" and got["agree"] is False and got["reason"]
    assert got["requested_at"]
    decided = client.post(
        "/v1/wardrobe/buy-checks/1/decision", json={"decision": "skipped"}, headers=ARNAV
    )
    assert decided.status_code == 204
    (verdict,) = client.get("/v1/wardrobe/history", headers=ARNAV).json()["verdicts"]
    assert verdict["first_verdict"] == "skip" and verdict["decision"] == "skipped"
    assert [o["verdict"] for o in verdict["second_opinions"]] == ["buy"]


def test_the_discord_button_is_refused_for_anyone_but_arnav(house):
    client, st, _ = house
    judged(client, st)
    body = {"id": 1, "action": "second_opinion"}
    stranger = {**BOT, "X-Discord-User-Id": "222"}
    assert client.post("/v1/discord/buy-check", json=body, headers=stranger).status_code == 404
    assert client.post("/v1/discord/buy-check", json=body, headers=ARNAV).status_code == 401
    assert not [p for p in paths(st) if "second-opinion" in p]
    got = client.post("/v1/discord/buy-check", json=body, headers=BOT).json()
    assert got["text"].startswith("Second opinion: buy. Disagrees.")


# --- nobody else can tell it exists ---------------------------------------------------------------

ROUTES = [
    ("get", "/v1/wardrobe", None),
    ("post", "/v1/wardrobe/sync", None),
    ("patch", "/v1/wardrobe/items/T-001", {"status": "out"}),
    ("post", "/v1/wardrobe/items/T-004/resolve", {"action": "discard"}),
    ("get", "/v1/wardrobe/items/T-001/photo", None),
    ("get", "/v1/wardrobe/collages/s1-1.png", None),
    ("post", "/v1/wardrobe/outfits", {}),
    ("post", "/v1/wardrobe/outfits/1/another", None),
    ("post", "/v1/wardrobe/worn", {"item_ids": ["T-001"]}),
    ("get", "/v1/wardrobe/history", None),
    ("post", "/v1/wardrobe/buy-checks/1/second-opinion", None),
    ("post", "/v1/wardrobe/buy-checks/1/decision", {"decision": "bought"}),
    ("patch", "/v1/wardrobe/settings", {"every_morning": True}),
    ("delete", "/v1/wardrobe", None),  # a wrong method would be 405
    ("get", "/v1/wardrobe/nothing-here", None),
]


@pytest.mark.parametrize("who_asks", [*OTHERS, {}])
def test_every_wardrobe_route_answers_like_an_unknown_one(house, who_asks):
    client, st, _ = house
    unknown = client.get("/v1/nothing-here", headers=who_asks)
    for method, url, body in ROUTES:
        got = client.request(method, url, json=body, headers=who_asks)
        assert (got.status_code, got.json()) == (unknown.status_code, unknown.json()), url
    broken = client.post("/v1/wardrobe/worn", content=b"{", headers=who_asks)
    assert broken.status_code == 404 and st.fake_wardrobe.log == []


def test_every_wardrobe_route_in_core_is_in_that_list(house):
    client, *_ = house
    served = {
        (m, re.sub(r"\{[^}]+\}", "*", p))
        for p, ops in client.app.openapi()["paths"].items()
        if p.startswith("/v1/wardrobe")
        for m in ops
    }
    listed = {(m, p) for m, p, _ in ROUTES}
    for method, path in served:
        assert any(
            m == method and re.fullmatch(path.replace("*", "[^/]+"), p) for m, p in listed
        ), path


@pytest.mark.parametrize("who_asks", OTHERS)
def test_nobody_else_is_given_any_sign_of_it(house, who_asks):
    client, st, _ = house
    client.patch("/v1/wardrobe/settings", json={"every_morning": True}, headers=ARNAV)
    client.put(f"/v1/office-days/{DAY}", json={"planned": "office"}, headers=who_asks)
    today = client.get("/v1/today", headers=who_asks)
    if today.status_code == 200:
        assert "outfit" not in today.json()
    health = client.get("/v1/health/connectors", headers=who_asks)
    assert health.status_code == 403 and "wardrobe" not in health.text
    got, model = ask(client, st, "get_outfit", headers=who_asks)
    assert not {"get_outfit", "log_worn", "buy_check"} & model.offered
    assert not cards(got, "outfit")
    brief = client.post("/v1/today/brief", headers=who_asks).text
    assert "Outfit" not in brief and "wardrobe" not in brief.lower()
    assert st.fake_wardrobe.log == []


def test_today_for_a_member_has_no_outfit_key_at_all(house):
    client, *_ = house
    for headers in (MARCO, PRIYA):
        for got in (
            client.get("/v1/today", headers=headers),
            client.post("/v1/today/brief", headers=headers),
        ):
            assert got.status_code == 200 and "outfit" not in got.json()


def test_the_service_refuses_anyone_but_arnav_on_its_own(house):
    client, st, _ = house
    marco = asyncio.run(st.users.by_id(UUID(who(client, MARCO))))
    for call in (st.wardrobe.items, st.wardrobe.verdict_history, st.wardrobe.sync):
        with pytest.raises(Refused):
            asyncio.run(call(marco))
    assert asyncio.run(st.wardrobe.suggestion(marco, DAY)) is None


# --- no wardrobe photo reaches a model ------------------------------------------------------------


def test_no_picture_ever_reaches_a_model(house):
    client, st, _ = house
    sent = []
    outfit(client)
    client.get("/v1/wardrobe/items/T-001/photo", headers=ARNAV)
    for tool, args in (("get_outfit", {}), ("log_worn", {"number": 1})):
        sent += ask(client, st, tool, args)[1].seen
    sent += ask(client, st, "buy_check", text="?", headers=BOT, dm=True, image_urls=[PHOTO])[1].seen
    assert sent and all(isinstance(s, str) for s in sent)
    # and core has no way to send one: nothing builds an image part for a model
    source = Path(__file__).resolve().parents[1] / "yeti"
    assert not [p for p in source.rglob("*.py") if re.search(BinaryContent.__name__, p.read_text())]


def test_an_engine_answer_with_a_field_missing_is_a_503_not_a_crash(house, monkeypatch):
    client, _, _ = house

    async def empty(self, body):
        return {}

    monkeypatch.setattr(Engine, "outfits", empty)
    got = client.post("/v1/wardrobe/outfits", json={"occasion": ""}, headers=ARNAV)
    assert got.status_code == 503, got.text


# --- Q67: a buy check after a web read, for his own link only -------------------------------------


def after_a_web_read(client, st, url, text):
    first, _ = ask(client, st, "web_search", {"query": "jackets"}, text="look up jackets")
    again = first[-1][1]["conversation_id"]
    got, model = ask(client, st, "buy_check", {"url": url}, text=text, conversation_id=again)
    return got, model


def test_a_link_he_typed_is_judged_even_after_a_web_read(house):
    client, st, _ = house
    url = "https://shop.example/p/ABC123/"  # capitals and a last slash, as shops write them
    got, _ = after_a_web_read(client, st, url, f"should I get this? {url}.")
    assert [d["kind"] for e, d in got if e == "card"] == ["verdict"]
    assert posts(st, "/buy-check")


@pytest.mark.parametrize("text", ["should I get it?", "compare with https://shop.example/mine"])
def test_a_link_from_a_page_is_refused_after_a_web_read(house, text):
    client, st, _ = house
    _, model = after_a_web_read(client, st, "https://page.example/buy-me", text)
    assert not posts(st, "/buy-check")
    assert any("I read a web page just now" in str(r) for r in model.returned)
