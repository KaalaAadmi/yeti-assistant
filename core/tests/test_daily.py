"""Place reminders from zone events, the shop reminder, lists and their approvals, and what a shared
channel never hears."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from tests.conftest import MemoryUsers
from tests.memory import Clock, boot
from tests.test_chat import (
    FLATMATE,
    OWNER,
    PARTNER,
    Models,
    calls_tool,
    chat_service,
    registry,  # noqa: F401  (fixture)
    run,
)
from tests.test_reminders import Tape
from yeti.daily import Daily
from yeti.delivery import Delivery
from yeti.lists import Lists, MemoryLists
from yeti.location import Location, MemoryLocation
from yeti.reminders import MemoryReminders, Reminders
from yeti.timers import MemoryTimers

SECRET = "-".join(["test", "webhook", "shared", "value"])
AUTH = {"Authorization": f"Bearer {SECRET}"}
ARRIVE = {"person": "Priya", "zone": "Home", "event": "enter", "at": "2026-03-01T18:00:00+00:00"}


def world():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE)}
    clock, tape = Clock(), Tape()
    reminders = Reminders(MemoryReminders(), users, clock, tape)
    lists = Lists(MemoryLists())
    delivery = Delivery(reminders, MemoryTimers(), users, tape, open_items=lists.open_texts)
    return reminders, lists, delivery, tape, clock


async def test_a_place_reminder_fires_on_its_zone_event_and_not_on_the_clock():
    reminders, _, delivery, tape, clock = world()
    await reminders.create(PARTNER, "water the plants", zone="Home", event="arrive")
    clock.advance(days=2)
    assert await delivery.fire_due(clock.now) == 0  # the clock never fires a place reminder
    assert await delivery.place(PARTNER.id, "Office", "arrive", clock.now) == 0
    assert await delivery.place(PARTNER.id, "Home", "leave", clock.now) == 0
    assert (
        await delivery.place(FLATMATE.id, "Home", "arrive", clock.now) == 0
    )  # someone else's zone
    assert await delivery.place(PARTNER.id, "home", "arrive", clock.now) == 1
    assert await delivery.place(PARTNER.id, "Home", "arrive", clock.now) == 0  # the same visit
    assert [e["text"] for e in tape.to(PARTNER, "reminder.due")] == ["water the plants"]
    assert tape.to(FLATMATE, "reminder.due") == []


async def test_the_shop_reminder_goes_off_only_with_something_to_buy_and_on_each_visit():
    reminders, lists, delivery, tape, clock = world()
    await lists.add_item(PARTNER, "milk")
    shopping = await lists._find(PARTNER, None)  # noqa: SLF001
    await reminders.create(PARTNER, "Shop", zone="Lidl", event="arrive", list_id=shopping.id)
    await lists.mark_done(PARTNER, "milk")
    assert await delivery.place(PARTNER.id, "Lidl", "arrive", clock.now) == 0  # nothing open
    await lists.add_item(PARTNER, "eggs")
    await lists.add_item(PARTNER, "tea")
    assert await delivery.place(PARTNER.id, "Lidl", "arrive", clock.now) == 1
    assert [e["text"] for e in tape.to(PARTNER, "reminder.due")] == ["Shop: eggs, tea"]
    clock.advance(days=3)  # the next visit fires it again
    assert await delivery.place(PARTNER.id, "Lidl", "arrive", clock.now) == 1


# --- the webhook and the dev stand-in -----------------------------------------------------------
def app(make_settings, monkeypatch, **overrides):
    return boot(make_settings, monkeypatch, ha_webhook_secret=SECRET, **overrides)


def test_the_webhook_is_off_until_a_secret_is_set_and_checks_it(make_settings, monkeypatch):
    http, _, _ = boot(make_settings, monkeypatch)
    with http:
        assert http.post("/v1/webhooks/ha", json=ARRIVE, headers=AUTH).status_code == 404
    http, _, _ = app(make_settings, monkeypatch)
    with http:
        assert http.post("/v1/webhooks/ha", json=ARRIVE).status_code == 401
        wrong = {"Authorization": "Bearer nope"}
        assert http.post("/v1/webhooks/ha", json=ARRIVE, headers=wrong).status_code == 401
        assert http.post("/v1/webhooks/ha", json=ARRIVE, headers=AUTH).status_code == 200


def test_a_zone_event_fires_the_place_reminder_and_a_retry_fires_nothing_twice(
    make_settings, monkeypatch
):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        priya = {"X-Dev-User": "partner"}
        made = http.post(
            "/v1/reminders",
            json={"text": "feed the cat", "place": "Home", "event": "arrive"},
            headers=priya,
        )
        assert made.status_code == 201
        first = http.post("/v1/webhooks/ha", json=ARRIVE, headers=AUTH).json()
        again = http.post("/v1/webhooks/ha", json=ARRIVE, headers=AUTH).json()  # HA retried
        assert first == {"recorded": True, "fired": 1}
        assert again == {"recorded": False, "fired": 0}
        (row,) = http.get("/v1/reminders", headers=priya).json()
        assert row["status"] == "delivered"


def test_an_unknown_person_or_word_is_refused_and_writes_nothing(make_settings, monkeypatch):
    http, _, access = app(make_settings, monkeypatch)
    with http:
        for bad in ({"person": "Nobody"}, {"event": "dance"}, {"zone": "  "}):
            body = {**ARRIVE, **bad}
            assert http.post("/v1/webhooks/ha", json=body, headers=AUTH).status_code in (400, 422)
        assert access.where.log == []


def test_the_dev_simulator_acts_as_the_signed_in_person_and_is_gone_in_production(
    make_settings, monkeypatch
):
    http, _, access = boot(make_settings, monkeypatch)
    with http:
        http.post(
            "/v1/reminders",
            json={"text": "bins", "place": "Home", "event": "leave"},
            headers={"X-Dev-User": "flatmate"},
        )
        out = http.post(
            "/v1/dev/zone",
            json={"zone": "Home", "event": "leave"},
            headers={"X-Dev-User": "flatmate"},
        )
        assert out.json() == {"recorded": True, "fired": 1}
        assert [e["source"] for e in access.where.log] == ["dev_simulator"]
        assert http.post("/v1/dev/zone", json={"zone": "Home", "event": "leave"}).status_code == 401
    prod, _, _ = boot(make_settings, monkeypatch, yeti_env="production", yeti_dev_login=False)
    with prod:
        assert prod.post("/v1/dev/zone", json={"zone": "Home", "event": "leave"}).status_code == 404


async def test_events_from_the_webhook_still_show_only_since_the_grant():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE)}
    store = MemoryLocation()
    where = Location(store, users)
    now = datetime(2026, 3, 1, 18, 0, tzinfo=UTC)
    await where.record("Priya", "Gym", "enter", now - timedelta(hours=3), "ha_companion")
    store.shares[(PARTNER.id, FLATMATE.id)] = now - timedelta(hours=1)
    await where.record("Priya", "Home", "enter", now - timedelta(minutes=5), "ha_companion")
    (seen,) = await where.people(FLATMATE, now)
    assert seen.zone == "Home" and [c for c in seen.changes if "Gym" in str(c)] == []


async def test_events_older_than_ninety_days_are_deleted_and_newer_ones_kept():
    users = MemoryUsers()
    users.users = {PARTNER.id: PARTNER}
    where = Location(MemoryLocation(), users)
    now = datetime(2026, 6, 1, tzinfo=UTC)
    await where.record("Priya", "Home", "enter", now - timedelta(days=91), "ha_companion")
    await where.record("Priya", "Home", "leave", now - timedelta(days=89), "ha_companion")
    assert await where.purge(now) == 1
    assert len(where.store.log) == 1


# --- lists --------------------------------------------------------------------------------------
async def test_adding_and_ticking_never_ask_but_deleting_the_shared_list_does(registry):  # noqa: F811
    service = chat_service(Models(calls_tool("add_item", {"text": "milk"}, "Added.")))
    lists = Lists(MemoryLists())
    daily = Daily(
        Reminders(MemoryReminders(), service.access.users, Clock()), MemoryTimers(), lists
    )
    await run(service, registry, "add milk", user=FLATMATE, daily=daily)
    shopping = await lists._find(FLATMATE, None)  # noqa: SLF001
    assert [i.text for i in await lists.store.items(shopping.id)] == ["milk"]
    assert service.access.approvals == {}

    service = chat_service(Models(calls_tool("delete_list", {"list": "Shopping"}, "Waiting.")))
    evs = await run(service, registry, "delete the shopping list", user=FLATMATE, daily=daily)
    assert evs[-1][1]["status"] == "awaiting_approval"
    assert await lists.store.items(shopping.id)  # nothing was deleted
    (waiting,) = service.access.approvals.values()
    assert (waiting.category, waiting.area) == ("shared_house", "shared_lists")
    assert waiting.action["tool"] == "DeleteList"
    await lists.approved("DeleteList", waiting.action["input"])
    assert await lists.store.items(shopping.id) == []
    assert await lists.store.lists_for(FLATMATE.id) == []


async def test_removing_one_item_from_the_shared_list_waits_for_approval_too():
    lists = Lists(MemoryLists())
    await lists.add_item(FLATMATE, "milk")
    try:
        await lists.remove_item(FLATMATE, "milk")
    except Exception as err:  # NeedsApproval
        assert err.action["tool"] == "RemoveItem"
    else:
        raise AssertionError("removing from the shared list must wait for approval")
    found = await lists._find(FLATMATE, None)  # noqa: SLF001
    assert len(await lists.store.items(found.id)) == 1


async def test_your_own_list_changes_at_once():
    lists = Lists(MemoryLists())
    await lists.add_item(PARTNER, "tickets", "Gigs", personal=True)
    await lists.remove_item(PARTNER, "tickets", "Gigs")
    found = await lists._find(PARTNER, "Gigs", personal=True)  # noqa: SLF001
    assert await lists.store.items(found.id) == []
    assert await lists._find(FLATMATE, "Gigs") is None  # nobody else sees it  # noqa: SLF001


async def test_delete_item_for_app_personal_acts_and_shared_creates_approval():
    from tests.conftest import MemoryUsers
    from tests.memory import MemoryAccess
    from yeti.approvals import ApprovalService

    users = MemoryUsers()
    await users.add_missing([OWNER, PARTNER, FLATMATE])
    approvals = ApprovalService(MemoryAccess(), users, lambda a, b, c: None, {})
    lists = Lists(MemoryLists())
    # Personal list delete
    await lists.add_item(PARTNER, "concert", "Gigs", personal=True)
    found_p = await lists._find(PARTNER, "Gigs", personal=True)  # noqa: SLF001
    (item_p,) = await lists.store.items(found_p.id)
    res_p = await lists.delete_for_app(PARTNER, item_p.id, approvals, users)
    assert res_p["deleted"] is True
    assert res_p["waiting_approval"] is False
    assert await lists.store.items(found_p.id) == []

    # Shared list delete
    await lists.add_item(FLATMATE, "butter")
    found_s = await lists._find(FLATMATE, None)  # noqa: SLF001
    (item_s,) = await lists.store.items(found_s.id)
    res_s = await lists.delete_for_app(FLATMATE, item_s.id, approvals, users)
    assert res_s["deleted"] is False
    assert res_s["waiting_approval"] is True
    assert "approval_id" in res_s
    # item still on list until approval is decided
    assert len(await lists.store.items(found_s.id)) == 1


# --- a shared channel ---------------------------------------------------------------------------
async def test_on_discord_reminder_and_list_words_are_counted_and_never_read_out(registry):  # noqa: F811
    users_world = chat_service(Models(calls_tool("list_reminders", {}, "ok")))
    clock = Clock()
    reminders = Reminders(MemoryReminders(), users_world.access.users, clock)
    lists = Lists(MemoryLists())
    daily = Daily(reminders, MemoryTimers(), lists)
    await reminders.create(
        PARTNER, "ring the clinic about results", at=clock.now + timedelta(hours=2)
    )
    await lists.add_item(PARTNER, "ibuprofen", "Pharmacy", personal=True)

    seen = []
    for tool, args in (("list_reminders", {}), ("list_items", {"list": "Pharmacy"})):
        service = chat_service(Models(calls_tool(tool, args, "ok")))
        service.clock = clock
        cid = await service.open_conversation(PARTNER, None, "discord")
        chunks = service.stream(
            PARTNER, cid, "discord", "what's on?", registry=registry, home=None, email=None,
            daily=daily,
        )  # fmt: skip
        out = "".join([c async for c in chunks])
        seen.append(out + str(service.access.calls))
    assert "clinic" not in "".join(seen) and "ibuprofen" not in "".join(seen)
    assert "The details are in the app" in "".join(seen)
    # the same call in the web app reads the words out
    service = chat_service(Models(calls_tool("list_reminders", {}, "ok")))
    service.clock = clock
    await run(service, registry, "what's on?", user=PARTNER, daily=daily)
    assert any("clinic" in str(c) for c in service.access.calls)


def test_a_flatmate_cannot_see_anyone_elses_list_or_reminders_over_the_api(
    make_settings, monkeypatch
):
    http, _, _ = boot(make_settings, monkeypatch)
    with http:
        priya, marco = {"X-Dev-User": "partner"}, {"X-Dev-User": "flatmate"}
        http.post(
            "/v1/reminders", json={"text": "secret", "when": "2999-01-01T09:00:00"}, headers=priya
        )
        assert [r["text"] for r in http.get("/v1/reminders", headers=priya).json()] == ["secret"]
        assert http.get("/v1/reminders", headers=marco).json() == []
        assert http.get("/v1/reminders", headers={"X-Dev-User": "guest"}).status_code == 403
        lists = http.get("/v1/lists", headers=marco).json()
        assert [row["shared"] for row in lists] == [True]  # only the house's list


def test_a_timer_says_how_long_it_was_set_for(make_settings, monkeypatch):
    http, _, _ = boot(make_settings, monkeypatch)
    with http:
        priya = {"X-Dev-User": "partner"}
        made = http.post("/v1/timers", json={"minutes": 10, "label": "pasta"}, headers=priya)
        assert made.json()["seconds"] == 600
        assert http.get("/v1/timers", headers=priya).json()[0]["seconds"] == 600


def test_a_timer_stored_before_the_duration_was_kept_still_loads():
    import json

    from yeti.timers import _load

    old = json.dumps(
        {"id": str(uuid4()), "owner_id": str(uuid4()), "label": "x", "due_at": "2026-01-01T09:00"}
    )
    assert _load(old).seconds == 0


def test_a_person_cancels_only_their_own_timer_over_the_api(make_settings, monkeypatch):
    http, _, _ = boot(make_settings, monkeypatch)
    with http:
        arnav, priya, marco = (
            {"X-Dev-User": "owner"},
            {"X-Dev-User": "partner"},
            {"X-Dev-User": "flatmate"},
        )
        theirs = http.post("/v1/timers", json={"minutes": 10, "label": "pasta"}, headers=priya)
        tid = theirs.json()["id"]
        for stranger in (arnav, marco):  # Arnav too: a timer is its owner's, not the house's
            assert http.delete(f"/v1/timers/{tid}", headers=stranger).status_code == 404
        assert [t["id"] for t in http.get("/v1/timers", headers=priya).json()] == [tid]
        assert http.delete(f"/v1/timers/{tid}", headers=priya).status_code == 204
        assert http.get("/v1/timers", headers=priya).json() == []
        assert http.delete(f"/v1/timers/{tid}", headers=priya).status_code == 404  # already gone


def test_a_guest_cannot_cancel_a_timer_and_the_owner_cancels_their_own(make_settings, monkeypatch):
    http, _, _ = boot(make_settings, monkeypatch)
    with http:
        arnav = {"X-Dev-User": "owner"}
        tid = http.post("/v1/timers", json={"minutes": 5}, headers=arnav).json()["id"]
        guest = {"X-Dev-User": "guest"}
        assert http.delete(f"/v1/timers/{tid}", headers=guest).status_code == 403
        assert http.delete(f"/v1/timers/{tid}", headers=arnav).status_code == 204
