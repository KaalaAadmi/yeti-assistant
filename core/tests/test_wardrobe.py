"""The wardrobe: Arnav's alone, photos only to a local role, outfits when asked or called for."""

import asyncio
import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall

from tests.memory import boot
from tests.test_chat import Models, _say, calls_tool, events
from tests.test_home import ARNAV, JESS, MARCO, PRIYA, who
from yeti.clock import FixedClock
from yeti.connectors.base import Refused
from yeti.connectors.events import Event
from yeti.connectors.fake_wardrobe import FakeWardrobe, Tags, png
from yeti.prompts import default_prompts
from yeti.wardrobe import line

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
DAY = NOW.date()
JEANS = base64.b64encode(png((70, 100, 150))).decode()
TAGS = {"kind": "jeans", "colour": "blue", "season": "all year", "formality": "casual"}


class Local(Models):
    """A model source with a photo model, as at home."""

    def __init__(self, stream=None, answer="", fails=False):
        super().__init__(stream or (lambda m, i: _say("ok")))
        self.answer, self.fails, self.seen = answer or json.dumps(TAGS), fails, []

    async def look(self, prompt, image, media_type, *, role="yeti-private"):
        if self.fails:
            raise RuntimeError("unknown model")
        self.seen.append((role, media_type))
        return self.answer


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
    client, users, access = boot(make_settings, monkeypatch, models=Local())
    with client:
        st = client.app.state
        st.clock = FixedClock(NOW)
        yield client, st, access


def diary(st, *titles):
    async def calendar(user):
        return Diary(*titles)

    st.sources.calendar = calendar


def screen(client, **params):
    got = client.get("/v1/wardrobe", headers=ARNAV, params=params)
    assert got.status_code == 200, got.text
    return got.json()


def say(client, headers, text="what should I wear"):
    return events(client.post("/v1/chat", json={"message": text}, headers=headers).text)


EVERY_ROUTE = [
    ("get", "/v1/wardrobe", None),
    ("get", "/v1/wardrobe/items/w1/photo", None),
    ("post", "/v1/wardrobe/tags", {"photo": JEANS}),
    ("post", "/v1/wardrobe/items", {"photo": JEANS, "tags": TAGS}),
    ("patch", "/v1/wardrobe/items/w1", TAGS),
    ("post", "/v1/wardrobe/worn", {"item_ids": ["w1"]}),
    ("post", "/v1/wardrobe/verdicts", {"photo": JEANS}),
    ("patch", "/v1/wardrobe/settings", {"every_morning": True}),
]


@pytest.mark.parametrize("who_asks", [MARCO, PRIYA, JESS])
@pytest.mark.parametrize(("method", "url", "body"), EVERY_ROUTE)
def test_marco_cannot_reach_arnavs_wardrobe(house, who_asks, method, url, body):
    client, st, access = house
    got = client.request(method, url, json=body, headers=who_asks)
    assert got.status_code == 403, got.text
    assert "Navy" not in got.text and st.chat.models.seen == []
    assert access.outfits.rows == [] and len(st.fake_wardrobe.rows) == 12


def test_marco_is_never_offered_the_tools_and_gets_no_outfit(house):
    client, st, access = house
    st.chat.models = Local(calls_tool("get_outfit", {}, "Done."))
    got = say(client, MARCO)
    assert not [d for n, d in got if n == "card"]
    assert all(c["server"] != "wardrobe" or c["result"] != "ok" for c in access.calls)
    assert client.get("/v1/today", headers=MARCO).json()["outfit"] is None
    marco = asyncio.run(st.users.by_id(UUID(who(client, MARCO))))
    assert asyncio.run(st.wardrobe.suggestion(marco, DAY)) is None


def test_the_service_refuses_anyone_but_arnav_on_its_own(house):
    client, st, _ = house
    marco = asyncio.run(st.users.by_id(UUID(who(client, MARCO))))
    for call in (st.wardrobe.items, st.wardrobe.verdicts):
        with pytest.raises(Refused):
            asyncio.run(call(marco))


def test_the_screen_has_items_an_outfit_and_the_designs_defaults(house):
    client, *_ = house
    got = screen(client)
    assert len(got["items"]) == 12 and got["demo"] is True
    assert got["suggest"] == {"office_days": True, "before_events": True, "every_morning": False}
    assert [i["group"] for i in got["outfit"]["items"]] == ["layers", "tops", "trousers", "shoes"]


def test_photos_are_served_to_arnav_and_never_cached(house):
    client, *_ = house
    got = client.get("/v1/wardrobe/items/w1/photo", headers=ARNAV)
    assert (
        got.content.startswith(b"\x89PNG") and got.headers["cache-control"] == "private, no-store"
    )
    assert client.get("/v1/wardrobe/items/zz/photo", headers=ARNAV).status_code == 404


def test_another_option_differs_and_what_was_worn_is_not_offered_again(house):
    client, st, access = house
    first = [i["id"] for i in screen(client)["outfit"]["items"]]
    assert [i["id"] for i in screen(client, option=1)["outfit"]["items"]] != first
    worn = client.post("/v1/wardrobe/worn", json={"item_ids": first}, headers=ARNAV)
    assert worn.status_code == 204 and len(access.outfits.rows) == 1
    after = [i["id"] for i in screen(client)["outfit"]["items"]]
    assert not set(after) & set(first)
    bad = client.post("/v1/wardrobe/worn", json={"item_ids": ["nope"]}, headers=ARNAV)
    assert bad.status_code == 400 and len(access.outfits.rows) == 1


def test_the_engine_is_told_only_the_kind_of_a_matching_event(house, monkeypatch):
    client, st, _ = house
    diary(st, "Chemo review", "Dinner with Priya")
    asked = []
    real = FakeWardrobe.outfit

    async def spy(self, **kw):
        asked.append(kw)
        return await real(self, **kw)

    monkeypatch.setattr(FakeWardrobe, "outfit", spy)
    assert screen(client)["outfit"]["title"] == "Today · dinner at 19:00"
    assert (
        asked[0]["occasion"] == "dinner" and "Chemo" not in str(asked) and "Priya" not in str(asked)
    )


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


def test_the_wardrobe_toggles_are_not_a_routine(house):
    client, *_ = house
    client.patch("/v1/wardrobe/settings", json={"every_morning": True}, headers=ARNAV)
    assert "wardrobe" not in client.get("/v1/routines", headers=ARNAV).text


def brief_text(client, st):
    client.put(f"/v1/office-days/{DAY}", json={"planned": "office"}, headers=ARNAV)
    got = client.post("/v1/today/brief", headers=ARNAV)
    assert got.status_code == 200, got.text
    return got.json()["brief"]["text"]


def test_the_office_day_brief_carries_the_outfit_and_no_model_sees_it(house):
    client, st, _ = house
    prompts = []

    async def ask(prompt, **kw):
        prompts.append(prompt)
        return "nonsense that fails the check", "yeti-fast"

    st.chat.models.ask = ask
    text = brief_text(client, st)
    assert "Outfit: " in text and "Navy overshirt" in text
    assert prompts and all("Navy overshirt" not in p for p in prompts)


def test_the_brief_goes_out_without_an_outfit(house, monkeypatch):
    client, st, _ = house

    async def down(self, **kw):
        raise RuntimeError("engine down")

    monkeypatch.setattr(FakeWardrobe, "outfit", down)
    text = brief_text(client, st)
    assert text and "Outfit" not in text


def test_a_reason_about_sizes_is_left_out_of_the_brief():
    got = {"items": [{"name": "Navy overshirt"}], "why": "Good for a size M."}
    assert line(got) == "Outfit: Navy overshirt."


def test_chat_shows_an_outfit_card(house):
    client, st, _ = house
    st.chat.models = Local(calls_tool("get_outfit", {}, "Done."))
    (card,) = [d for n, d in say(client, ARNAV) if n == "card"]
    assert card["kind"] == "outfit" and len(card["items"]) == 4


def test_a_discord_channel_is_never_told_what_to_wear(make_settings, monkeypatch):
    token = "discord-service-token-0123456789"
    heard = []

    async def stream(messages, info):
        back = [p for p in getattr(messages[-1], "parts", []) if isinstance(p, ToolReturnPart)]
        if back:
            heard.append(back[0].content)
            yield "Done."
        else:
            yield {0: DeltaToolCall(name="get_outfit", json_args="{}")}

    client, _, _ = boot(
        make_settings,
        monkeypatch,
        models=Local(stream),
        yeti_discord_service_token=token,
        discord_owner_id="111",
    )
    with client:
        bot = {"Authorization": f"Bearer {token}", "X-Discord-User-Id": "111"}
        got = say(client, bot)
    assert heard and "Navy" not in heard[0] and "app" in heard[0]
    assert not [d for n, d in got if n == "card"]


def test_sizes_from_the_engine_escalate_the_turn(house, monkeypatch):
    client, st, _ = house

    async def sized(self, **kw):
        return {"items": ["w1"], "why": "Cut for a size M."}

    monkeypatch.setattr(FakeWardrobe, "outfit", sized)
    st.chat.models = Local(calls_tool("get_outfit", {}, "Done."))
    got = say(client, ARNAV)
    assert st.chat.models.roles[-1] == "yeti-private"
    assert len([d for n, d in got if n == "card"]) == 1


def test_adding_an_item_tags_first_and_writes_nothing_until_saved(house):
    client, st, _ = house
    tags = client.post("/v1/wardrobe/tags", json={"photo": JEANS}, headers=ARNAV)
    assert tags.json() == TAGS and len(st.fake_wardrobe.rows) == 12
    assert st.chat.models.seen == [("yeti-private", "image/png")]
    saved = client.post(
        "/v1/wardrobe/items",
        json={"photo": JEANS, "tags": {**TAGS, "colour": "black"}},
        headers=ARNAV,
    )
    assert saved.status_code == 201 and saved.json()["name"] == "Black jeans"
    fixed = client.patch("/v1/wardrobe/items/w13", json=TAGS, headers=ARNAV)
    assert fixed.json()["colour"] == "blue"


def test_a_verdict_is_against_what_he_owns_and_is_kept(house):
    client, *_ = house
    got = client.post("/v1/wardrobe/verdicts", json={"photo": JEANS}, headers=ARNAV)
    assert got.json()["buy"] is False and "blue jeans" in got.json()["why"]
    assert screen(client)["verdicts"] == [got.json()]


@pytest.mark.parametrize("url", ["/v1/wardrobe/tags", "/v1/wardrobe/verdicts"])
def test_with_no_local_model_it_says_it_cant_and_stores_nothing(house, url):
    client, st, _ = house
    st.chat.models = Local(fails=True)
    got = client.post(url, json={"photo": JEANS}, headers=ARNAV)
    assert got.status_code == 503 and "runs at home" in got.json()["detail"]
    assert len(st.fake_wardrobe.rows) == 12 and st.chat.models.roles == []


@pytest.mark.parametrize(
    "photo",
    [
        base64.b64encode(b"<svg/>").decode(),
        "not base64!",
        base64.b64encode(b"\xff\xd8\xff" + b"0" * (8 * 1024 * 1024)).decode(),
    ],
)
def test_an_upload_must_be_a_small_jpeg_or_png(house, photo):
    client, st, _ = house
    got = client.post("/v1/wardrobe/tags", json={"photo": photo}, headers=ARNAV)
    assert got.status_code in (400, 422) and st.chat.models.seen == []


@pytest.mark.parametrize(
    "answer", ['{"error": "one item on its own, please"}', "a lovely shirt", '{"kind": "x"}']
)
def test_what_a_photo_model_says_is_not_trusted(house, answer):
    client, st, _ = house
    st.chat.models = Local(answer=answer)
    got = client.post("/v1/wardrobe/tags", json={"photo": JEANS}, headers=ARNAV)
    assert got.status_code == 503


def test_wore_this_in_chat_is_logged_by_name(house):
    client, st, access = house
    st.chat.models = Local(calls_tool("log_worn", {"items": ["grey tee"]}, "Noted."))
    say(client, ARNAV, "I wore the grey tee")
    ((_, day, ids, suggested),) = access.outfits.rows
    assert (day, ids, suggested) == (DAY, ["w4"], False)


def test_a_made_up_outfit_says_so_in_the_brief():
    got = {"items": [{"name": "Navy overshirt"}], "why": "Cold.", "demo": True}
    assert line(got) == "Outfit: Navy overshirt. Cold. (demo data)"


@pytest.mark.parametrize("plan", ["off", "home"])
def test_a_day_off_is_not_an_occasion(house, plan):
    client, st, _ = house
    diary(st)  # the fake calendar has a dinner of its own
    client.put(f"/v1/office-days/{DAY}", json={"planned": plan}, headers=ARNAV)
    got = screen(client)["outfit"]
    assert got["title"] == "Today" and "works for" not in got["why"]


def test_the_brief_says_demo_data_once(house):
    client, st, _ = house
    assert brief_text(client, st).count("(demo data)") == 1


def test_an_item_name_with_a_size_keeps_the_turn_private(house):
    client, st, _ = house
    st.fake_wardrobe.rows["w6"]["name"] = "Size 34 navy trousers"
    st.chat.models = Local(calls_tool("get_outfit", {}, "Done."))
    say(client, ARNAV)
    assert st.chat.models.roles[-1] == "yeti-private"


def test_a_size_in_an_item_name_keeps_it_out_of_the_brief():
    got = {"items": [{"name": "Size 34 trousers"}], "why": "Cold."}
    assert line(got) == "Outfit: it's on the Wardrobe screen."


def test_capitalised_tags_are_picked_and_compared_like_any_other(house):
    client, st, _ = house
    tags = {"kind": "Shoes", "colour": "Red", "season": "all year", "formality": "Smart casual"}
    client.post("/v1/wardrobe/items", json={"photo": JEANS, "tags": tags}, headers=ARNAV)
    picked = {i["id"] for n in range(4) for i in screen(client, option=n)["outfit"]["items"]}
    assert "w13" in picked
    st.chat.models = Local(answer=json.dumps({"kind": "shoes", "colour": "red"}))
    got = client.post("/v1/wardrobe/verdicts", json={"photo": JEANS}, headers=ARNAV)
    assert got.json()["buy"] is False


def test_correcting_a_colour_renames_the_item(house):
    client, *_ = house
    tags = {"kind": "overshirt", "colour": "black", "season": "all year", "formality": "casual"}
    got = client.patch("/v1/wardrobe/items/w1", json=tags, headers=ARNAV)
    assert got.json()["name"] == "Black overshirt"
    same = {**tags, "colour": "olive", "kind": "jacket", "season": "summer"}
    assert client.patch("/v1/wardrobe/items/w2", json=same, headers=ARNAV).json()["name"] == (
        "Olive bomber"
    )


def test_the_tagging_prompt_asks_for_every_field_core_reads():
    prompt = default_prompts().render("vision", {"task_type": "wardrobe"})
    assert all(f'"{field}"' in prompt for field in Tags.model_fields)
