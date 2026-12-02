"""Moving out: nothing at once, undo for 7 days, then the deleting, once."""

from datetime import UTC, datetime, timedelta

from tests.memory import boot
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
        gone = http.delete(f"/v1/people/{marco.id}", headers=ARNAV)
        assert gone.status_code == 200
        assert (
            datetime.fromisoformat(gone.json()["deletes_at"])
            - datetime.fromisoformat(gone.json()["removed_at"])
        ) == WAIT
        assert http.get("/v1/people", headers=ARNAV).json() != []
        assert marco.id not in [p["id"] for p in http.get("/v1/people", headers=ARNAV).json()]
        assert http.get("/v1/reminders", headers=MARCO).status_code == 401  # out at once
        assert f"person-{marco.id}" in access.backend.banks  # nothing deleted yet
        assert [r["id"] for r in http.get("/v1/people/removed", headers=ARNAV).json()] == [
            str(marco.id)
        ]
        back = http.post(f"/v1/people/{marco.id}/restore", headers=ARNAV)
        assert back.status_code == 200 and back.json()["display_name"] == marco.display_name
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


async def test_seven_days_later_everything_of_theirs_is_deleted_once(make_settings, monkeypatch):
    http, users, access = app(make_settings, monkeypatch)
    with http:
        marco = marco_of(users)
        st = seed(http, access, marco)
        await fill(st, marco)
        assert http.delete(f"/v1/people/{marco.id}", headers=ARNAV).status_code == 200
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
        assert http.delete(f"/v1/people/{marco.id}", headers=ARNAV).status_code == 200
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
