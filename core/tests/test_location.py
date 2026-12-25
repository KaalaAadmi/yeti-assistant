"""Location sharing: only by the owner's own grant, one direction, and never reaching the model
without one."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from tests.conftest import MemoryUsers
from tests.memory import boot
from tests.test_chat import (
    FLATMATE,
    GUEST,
    OWNER,
    PARTNER,
    Models,
    _say,
    calls_tool,
    chat_service,
    only_turn,
    registry,  # noqa: F401  (fixture)
    run,
    text_of,
)
from yeti.connectors.base import Refused
from yeti.location import NOT_SHARED, Location, MemoryLocation
from yeti.models import FAST, PRIVATE

NOW = datetime(2026, 11, 20, 18, 42, tzinfo=UTC)
MORNING = NOW.replace(hour=9, minute=52)


def world():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    store = MemoryLocation()
    store.at(PARTNER.id, "Office", "arrive", MORNING)
    return Location(store, users), store


async def test_without_a_grant_nothing_of_theirs_is_loaded_or_said():
    where, store = world()
    asked = []
    real = store.events
    store.events = lambda *a: asked.append(a) or real(*a)  # type: ignore[method-assign]
    got = await where.ask(FLATMATE, "Priya", NOW)
    assert got.text == NOT_SHARED.format(name="Priya") and not got.private
    assert "Office" not in got.text and asked == []
    assert await where.people(FLATMATE, NOW) == []


async def test_a_grant_answers_and_marks_the_result_private():
    where, store = world()
    await store.grant(PARTNER.id, FLATMATE.id)
    store.shares[(PARTNER.id, FLATMATE.id)] = MORNING - timedelta(hours=1)
    got = await where.ask(FLATMATE, "Priya", NOW)
    assert "Office since 09:52" in got.text and "arrived Office 09:52" in got.text
    assert got.private and got.logged == "(location, not logged)"  # never kept in the command log


async def test_a_grant_shows_nothing_from_before_it():
    where, store = world()
    store.at(PARTNER.id, "Gym", "arrive", MORNING - timedelta(hours=2))
    store.shares[(PARTNER.id, FLATMATE.id)] = MORNING + timedelta(minutes=5)  # after the arrival
    (seen,) = await where.people(FLATMATE, NOW)
    assert seen.zone == "Office" and seen.changes == [] and seen.since is None
    assert "09:52" not in (await where.ask(FLATMATE, "priya", NOW)).text


async def test_withdrawing_takes_effect_at_once():
    where, store = world()
    await store.grant(PARTNER.id, FLATMATE.id)
    assert (await where.ask(FLATMATE, "Priya", NOW)).private
    await store.withdraw(PARTNER.id, FLATMATE.id)
    assert (await where.ask(FLATMATE, "Priya", NOW)).text == NOT_SHARED.format(name="Priya")


async def test_a_grant_goes_one_way_only():
    where, store = world()
    store.at(FLATMATE.id, "Gym", "arrive", MORNING)
    await store.grant(PARTNER.id, FLATMATE.id)  # Priya shares with Marco, not the other way
    assert (await where.ask(FLATMATE, "Priya", NOW)).private
    assert (await where.ask(PARTNER, "Marco", NOW)).text == NOT_SHARED.format(name="Marco")


async def test_your_own_location_needs_no_grant_and_a_guest_gets_nothing():
    where, store = world()
    assert "Office" in (await where.ask(PARTNER, "me", NOW)).text
    assert (await where.ask(GUEST, "Priya", NOW)).private is False
    assert await where.people(GUEST, NOW) == []


# --- the routes ---------------------------------------------------------------------------------
def client(make_settings, monkeypatch):
    http, users, access = boot(make_settings, monkeypatch)
    return http, users, access


def test_grants_are_your_own_and_a_guest_has_none(make_settings, monkeypatch):
    http, users, access = client(make_settings, monkeypatch)
    with http:
        who = {u["role"]: u["id"] for u in http.get("/v1/dev/users").json()}
        priya, marco = {"X-Dev-User": "partner"}, {"X-Dev-User": "flatmate"}
        out = http.post("/v1/location/shares", json={"viewer_id": who["flatmate"]}, headers=priya)
        assert [s["viewer_name"] for s in out.json()["shared_with"]] == ["Marco"]
        # Marco has no grants of his own: Priya's row does not appear for him, nor can he add one
        assert http.get("/v1/location/shares", headers=marco).json()["shared_with"] == []
        assert [p["person"] for p in http.get("/v1/location/people", headers=marco).json()] == [
            "Priya"
        ]
        assert http.get("/v1/location/people", headers=priya).json() == []  # one direction
        # withdrawing: only your own row exists to delete
        http.delete(f"/v1/location/shares/{who['flatmate']}", headers=marco)
        assert len(http.get("/v1/location/shares", headers=priya).json()["shared_with"]) == 1
        http.delete(f"/v1/location/shares/{who['flatmate']}", headers=priya)
        assert http.get("/v1/location/people", headers=marco).json() == []


def test_guests_cannot_be_granted_and_cannot_grant(make_settings, monkeypatch):
    http, users, access = client(make_settings, monkeypatch)
    with http:
        who = {u["role"]: u["id"] for u in http.get("/v1/dev/users").json()}
        guest, owner = {"X-Dev-User": "guest"}, {"X-Dev-User": "owner"}
        assert http.get("/v1/location/shares", headers=guest).status_code == 403
        assert http.get("/v1/location/people", headers=guest).status_code == 403
        assert (
            http.post(
                "/v1/location/shares", json={"viewer_id": who["owner"]}, headers=guest
            ).status_code
            == 403
        )
        refused = http.post("/v1/location/shares", json={"viewer_id": who["guest"]}, headers=owner)
        assert refused.status_code == 400
        me = http.post("/v1/location/shares", json={"viewer_id": who["owner"]}, headers=owner)
        assert me.status_code == 404  # not yourself


# --- the chat tool ------------------------------------------------------------------------------
async def ask_where(registry, viewer, grant):  # noqa: F811
    where, store = world()
    if grant:
        store.shares[(PARTNER.id, viewer.id)] = MORNING - timedelta(hours=1)
    models = Models(calls_tool("location", {"person": "Priya"}, "Priya is at the office."))
    service = chat_service(models)
    service.clock = lambda: NOW
    evs = await run(service, registry, "Where is Priya?", user=viewer, location=where)
    return service, models, evs


async def test_chat_without_a_grant_never_hands_the_model_a_location(registry):  # noqa: F811
    seen = []

    async def stream(messages, info):
        seen.append(str(messages))
        yield "I can't say."

    service = chat_service(Models(stream))
    where, _ = world()
    await run(service, registry, "Where is Priya?", user=FLATMATE, location=where)
    assert not any("Office" in m or "09:52" in m for m in seen)


async def test_chat_with_a_grant_answers_on_yeti_private_and_marks_the_turn(registry):  # noqa: F811
    service, models, evs = await ask_where(registry, FLATMATE, grant=True)
    done = evs[-1][1]
    assert done["data_class"] == "private" and text_of(evs) == "Priya is at the office."
    assert models.roles == [FAST, PRIVATE]  # the first pass was stopped before the model saw it
    assert only_turn(service)["data_class"] == "private"
    assert [c["output_summary"] for c in service.access.calls] == ["(location, not logged)"] * 2


async def test_chat_a_guest_is_not_offered_the_tool(registry):  # noqa: F811
    where, _ = world()
    service = chat_service(Models(lambda m, i: _say("hi")))
    evs = await run(service, registry, "Where is Priya?", user=GUEST, location=where)
    assert evs[-1][0] == "done" and service.access.calls == []


# --- sharing asked for in chat ------------------------------------------------------------------
async def share_in_chat(registry, who, person, tool="share_location"):  # noqa: F811
    where, store = world()
    service = chat_service(Models(calls_tool(tool, {"person": person}, "Done.")))
    evs = await run(service, registry, "share my location", user=who, location=where)
    return service, store, where, evs


async def test_chat_share_asks_the_owner_and_grants_nothing_until_approved(registry):  # noqa: F811
    service, store, where, evs = await share_in_chat(registry, PARTNER, "Marco")
    assert evs[-1][1]["status"] == "awaiting_approval"
    assert await store.grants_by(PARTNER.id) == []
    (waiting,) = service.access.approvals.values()
    assert (waiting.category, waiting.approver_id) == ("own", PARTNER.id)
    assert waiting.action["tool"] == "ShareLocation"
    # approved: grants once, and Marco can now see Priya
    action = waiting.action["input"]
    await where.grant_approved(UUID(action["owner_id"]), UUID(action["viewer_id"]))
    await where.grant_approved(UUID(action["owner_id"]), UUID(action["viewer_id"]))
    assert [g["viewer_id"] for g in await store.grants_by(PARTNER.id)] == [FLATMATE.id]
    assert (await where.ask(FLATMATE, "Priya", NOW)).private


async def test_chat_share_with_a_guest_or_nobody_is_refused_and_asks_nothing(registry):  # noqa: F811
    for name in ("Guest", "Nobody"):
        service, store, _, _ = await share_in_chat(registry, PARTNER, name)
        assert service.access.approvals == {} and await store.grants_by(PARTNER.id) == []
    where, _ = world()
    with pytest.raises(Refused):
        await where.grant_approved(PARTNER.id, GUEST.id)


async def test_chat_withdrawing_is_at_once(registry):  # noqa: F811
    where, store = world()
    await store.grant(PARTNER.id, FLATMATE.id)
    service = chat_service(Models(calls_tool("stop_sharing_location", {"person": "Marco"}, "Ok.")))
    await run(service, registry, "stop sharing", user=PARTNER, location=where)
    assert await store.grants_by(PARTNER.id) == [] and service.access.approvals == {}


async def test_times_are_the_house_clocks_in_summer_too():
    store = MemoryLocation()  # only the summer arrival
    where = Location(store, world()[0].users)
    summer = datetime(2026, 6, 10, 8, 52, tzinfo=UTC)  # 09:52 in Dublin
    store.at(PARTNER.id, "Office", "arrive", summer)
    await store.grant(PARTNER.id, FLATMATE.id)
    store.shares[(PARTNER.id, FLATMATE.id)] = summer - timedelta(hours=1)
    got = await where.ask(FLATMATE, "Priya", summer + timedelta(hours=2))
    assert "Office since 09:52" in got.text and "arrived Office 09:52" in got.text
