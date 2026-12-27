"""Moving out: nothing at once, undo for 7 days, then the deleting, once."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from tests.memory import boot, remove_person
from tests.test_permissions import decide, pending, register
from yeti.removal import WAIT

ARNAV = {"X-Dev-User": "owner"}
MARCO = {"X-Dev-User": "flatmate"}


def app(make_settings, monkeypatch):
    return boot(make_settings, monkeypatch, hindsight_url="http://hindsight.test")


def marco_of(users):
    return next(u for u in users.users.values() if u.role == "flatmate")


def seed(http, access, marco):
    """Marco has a memory, a personal note, a reminder, a list item and a zone event."""
    st = http.app.state
    access.backend.banks[f"person-{marco.id}"] = {"d": "Marco likes whole milk"}
    return st


async def fill(st, marco):
    await st.notes.add(marco, "my private plan", scope="personal")
    await st.notes.add(marco, "bins on Tuesday", scope="shared")
    await st.reminders.create(marco, "call mum", at=datetime.now(UTC) + timedelta(days=30))
    await st.lists.add_item(marco, "milk", name="Mine", personal=True)
    await st.location.store.record(marco.id, "Home", "enter", datetime.now(UTC), "test")


def test_removing_someone_deletes_nothing_and_undo_brings_them_back(make_settings, monkeypatch):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        seed(http, access, marco)
        remove_person(http, marco.id)
        (gone,) = http.get("/v1/people/removed", headers=ARNAV).json()
        assert (
            datetime.fromisoformat(gone["deletes_at"]) - datetime.fromisoformat(gone["removed_at"])
        ) == WAIT
        assert http.get("/v1/people", headers=ARNAV).json() != []
        assert marco.id not in [p["id"] for p in http.get("/v1/people", headers=ARNAV).json()]
        assert http.get("/v1/reminders", headers=MARCO).status_code == 401  # out at once
        assert f"person-{marco.id}" in access.backend.banks  # nothing deleted yet
        assert [r["id"] for r in http.get("/v1/people/removed", headers=ARNAV).json()] == [
            str(marco.id)
        ]
        passkey = register(http, ARNAV)
        asked = http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV)
        assert asked.json()["approval_id"]
        assert http.get("/v1/reminders", headers=MARCO).status_code == 401  # not before approval
        (waiting,) = pending(http, ARNAV)
        assert marco.display_name in waiting["summary"] and waiting["category"] == "people"
        done = decide(http, ARNAV, asked.json()["approval_id"], passkey)
        assert done.status_code == 200, done.text
        assert http.get("/v1/reminders", headers=MARCO).status_code == 200
        assert http.get("/v1/people/removed", headers=ARNAV).json() == []
        assert http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV).status_code == 404


def test_only_the_owner_removes_or_restores(make_settings, monkeypatch):
    http, users, _ = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        assert http.delete(f"/v1/people/{marco.id}", headers=MARCO).status_code == 403
        assert http.get("/v1/people/removed", headers=MARCO).status_code == 403
        assert http.post(f"/v1/people/{marco.id}/restore", headers=MARCO).status_code == 403


def test_an_undo_approved_after_the_deletion_says_it_did_not_happen(make_settings, monkeypatch):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        remove_person(http, marco.id)
        passkey = register(http, ARNAV)
        asked = http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV)
        http.portal.call(access.purge_person, marco.id)
        done = decide(http, ARNAV, asked.json()["approval_id"], passkey)
        assert "nothing to undo" in done.text.lower()
        assert marco.id not in users.users


async def test_seven_days_later_everything_of_theirs_is_deleted_once(make_settings, monkeypatch):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        st = seed(http, access, marco)
        await fill(st, marco)
        remove_person(http, marco.id)
        removal = st.removal
        assert await removal.purge_due() == 0  # day 0: the wait is on
        assert access.purged == []
        removal.clock = lambda: datetime.now(UTC) + WAIT - timedelta(minutes=1)
        assert await removal.purge_due() == 0  # a minute short
        removal.clock = lambda: datetime.now(UTC) + WAIT + timedelta(minutes=1)
        assert await removal.purge_due() == 1
        assert f"person-{marco.id}" not in access.backend.banks
        assert access.purged == [marco.id]
        notes = st.notes.store.notes.values()
        assert [n["body"] for n in notes] == ["bins on Tuesday"]  # the shared one stays
        assert st.reminders.store.rows == {}
        assert st.lists.store.all_items == {}
        assert st.location.store.log == []
        assert await removal.purge_due() == 0  # it never runs twice
        assert http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV).status_code == 404


async def test_a_memory_outage_leaves_them_waiting_and_the_next_run_finishes(
    make_settings, monkeypatch
):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        st = seed(http, access, marco)
        remove_person(http, marco.id)
        st.removal.clock = lambda: datetime.now(UTC) + WAIT + timedelta(hours=1)
        real = st.memory.forget_person

        async def down(user_id):
            raise ConnectionError("hindsight is down")

        st.memory.forget_person = down
        assert await st.removal.purge_due() == 0
        assert access.purged == []  # not marked done
        assert len(http.get("/v1/people/removed", headers=ARNAV).json()) == 1
        st.memory.forget_person = real  # an hour later, it is back
        assert await st.removal.purge_due() == 1
        assert f"person-{marco.id}" not in access.backend.banks and access.purged == [marco.id]


def test_undo_tapped_twice_asks_for_one_approval(make_settings, monkeypatch):
    http, users, access = app(make_settings, monkeypatch)
    create = access.create_approval

    async def slow(approval):  # the first tap is still being written when the second arrives
        await asyncio.sleep(0.2)
        await create(approval)

    with http:
        marco = marco_of(users)
        remove_person(http, marco.id)
        access.create_approval = slow

        def undo(_):
            return http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV).json()["approval_id"]

        with ThreadPoolExecutor(2) as taps:
            first, second = taps.map(undo, range(2))
        assert first == second == undo(2)
        assert len(pending(http, ARNAV)) == 1


def test_the_owner_is_told_to_disable_their_authentik_account(make_settings, monkeypatch):
    http, users, _ = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        asked = http.delete(f"/v1/people/{marco.id}", headers=ARNAV).json()
        passkey = register(http, ARNAV)
        done = decide(http, ARNAV, asked["approval_id"], passkey).json()
        assert "disable their Authentik account" in done["approval"]["result"]
