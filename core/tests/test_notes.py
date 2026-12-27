"""Household notes: one person never reads another's personal notes, by any route."""

import pytest

from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from yeti.embed import FakeEmbedder
from yeti.notes import NO_NOTES, MemoryNotes, NotAllowed, Notes


def service(*, down=False):
    return Notes(MemoryNotes(), FakeEmbedder(down=down))


async def test_a_personal_note_is_read_by_its_author_only_arnav_included():
    notes = service()
    await notes.add(PARTNER, "Surprise party for Arnav on the 14th", scope="personal")
    for person in (OWNER, FLATMATE):
        assert await notes.visible_to(person) == []
        assert await notes.search(person, "surprise party") == []
        assert "party" not in (await notes.tool_search(person, "surprise party")).text
    assert len(await notes.search(PARTNER, "surprise party")) == 1


async def test_a_shared_note_is_read_by_everyone_in_the_house():
    notes = service()
    await notes.add(FLATMATE, "Bins go out on Tuesday night", scope="shared")
    for person in (OWNER, PARTNER, FLATMATE):
        assert [h.note["body"] for h in await notes.search(person, "bins tuesday")] == [
            "Bins go out on Tuesday night"
        ]


async def test_a_personal_result_is_private_and_a_shared_one_is_not():
    notes = service()
    await notes.add(PARTNER, "my doctor said rest", scope="personal")
    await notes.add(PARTNER, "the boiler man comes friday", scope="shared")
    mine = await notes.tool_search(PARTNER, "doctor")
    assert mine.private and mine.logged == "(notes, not logged)"
    assert not (await notes.tool_search(PARTNER, "boiler")).private


async def test_a_guest_gets_nothing_and_cannot_add():
    notes = service()
    await notes.add(PARTNER, "bins on tuesday", scope="shared")
    for call in (
        notes.tool_search(GUEST, "bins"),
        notes.tool_list_shared(GUEST),
        notes.tool_add(GUEST, "hello", None, "shared"),
    ):
        assert (await call).text == NO_NOTES
    with pytest.raises(NotAllowed):
        await notes.visible_to(GUEST)


async def test_only_the_author_edits_and_a_deleted_note_disappears():
    notes = service()
    shared = await notes.add(PARTNER, "bins on tuesday", scope="shared")
    assert await notes.edit(FLATMATE, shared["id"], body="bins on friday") is None
    assert await notes.edit(OWNER, shared["id"], deleted=True) is None
    assert (await notes.edit(PARTNER, shared["id"], body="bins on friday"))["body"].endswith(
        "friday"
    )
    assert await notes.search(FLATMATE, "friday")
    await notes.edit(PARTNER, shared["id"], deleted=True)
    assert await notes.visible_to(FLATMATE) == [] and await notes.search(FLATMATE, "bins") == []


async def test_an_emptied_title_is_removed_and_an_unsent_one_is_kept():
    notes = service()
    n = await notes.add(PARTNER, "horse staple", title="Wifi code")
    assert (await notes.edit(PARTNER, n["id"], body="battery"))["title"] == "Wifi code"
    assert (await notes.edit(PARTNER, n["id"], title=""))["title"] is None


class LeakyStore(MemoryNotes):
    """A store that hides nothing, as a Postgres without row-level security would. It leaves the
    wall in `Notes` as the only one standing."""

    def _seen(self, user_id):
        return [n for n in self.notes.values() if not n["deleted_at"]]


async def test_the_notes_layer_alone_hides_a_personal_note_from_a_store_that_hides_nothing():
    """Layer 1. Breaking the author check in `Notes.read`, `visible_to` or `search` fails this."""
    notes = Notes(LeakyStore(), FakeEmbedder())
    secret = await notes.add(PARTNER, "Surprise party for Arnav", scope="personal")
    for person in (OWNER, FLATMATE):
        assert await notes.read(person, secret["id"]) is None
        assert await notes.visible_to(person) == []
        assert await notes.search(person, "surprise party") == []
        assert await notes.delete_shared(person, secret["id"]) is False
    assert (await notes.read(PARTNER, secret["id"]))["body"].startswith("Surprise")


async def test_the_store_layer_alone_hides_a_personal_note_from_anyone_who_asks_it_directly():
    """Layer 2. `Notes` is not in the way: ask `MemoryNotes` for another person's note by id, in
    a list, by keyword and by vector. Breaking `MemoryNotes._seen` fails this."""
    store = MemoryNotes()
    notes = Notes(store, FakeEmbedder())
    secret = await notes.add(PARTNER, "Surprise party for Arnav", scope="personal")
    house = await notes.add(PARTNER, "Bins on Tuesday", scope="shared")
    vector = (await FakeEmbedder().embed(["Surprise party for Arnav"]))[0]
    for person in (OWNER.id, FLATMATE.id):
        assert await store.get(person, secret["id"]) is None
        assert [n["id"] for n in await store.visible(person)] == [house["id"]]
        assert await store.keyword(person, "surprise party", 10) == []
        assert await store.nearest(person, vector, 10) == []
        assert (await store.get(person, house["id"]))["id"] == house["id"]
    assert (await store.get(PARTNER.id, secret["id"]))["id"] == secret["id"]


async def test_making_a_shared_note_personal_hides_it_from_everyone_else():
    notes = service()
    note = await notes.add(PARTNER, "gift ideas", scope="shared")
    assert await notes.search(FLATMATE, "gift")
    await notes.edit(PARTNER, note["id"], scope="personal")
    assert await notes.search(FLATMATE, "gift") == []


async def test_search_still_works_by_keyword_when_the_embedder_is_down():
    notes = service(down=True)
    await notes.add(PARTNER, "wifi password is on the fridge", scope="shared")
    assert len(await notes.search(OWNER, "wifi")) == 1


async def test_an_empty_note_or_a_bad_scope_is_refused_politely():
    notes = service()
    assert "needs text" in (await notes.tool_add(PARTNER, "  ", None, "personal")).text
    assert "scope" in (await notes.tool_add(PARTNER, "x", None, "everyone")).text


async def test_tool_delete_personal_note_needs_approval_and_approved_delete_acts():
    from yeti.connectors.base import NeedsApproval

    notes = service()
    n = await notes.add(PARTNER, "Dentist appointment at 3pm", scope="personal")
    with pytest.raises(NeedsApproval) as exc:
        await notes.tool_delete(PARTNER, "dentist")
    assert exc.value.own is True
    assert exc.value.action["server"] == "notes"
    assert exc.value.action["tool"] == "DeleteNote"
    assert exc.value.action["input"]["note_id"] == str(n["id"])

    # and once approved:
    res = await notes.delete_approved(PARTNER.id, n["id"])
    assert "Deleted" in res.text
    assert await notes.visible_to(PARTNER) == []


# --- Postgres: row-level security applies to the login core uses, owner or not -------------------


async def test_row_level_security_hides_personal_rows_from_the_table_owner_too():
    asyncpg = pytest.importorskip("asyncpg")
    from uuid import uuid4

    from yeti.db import as_user
    from yeti.notes import PgNotes
    from yeti.settings import load_settings

    try:
        pool = await asyncpg.create_pool(load_settings().asyncpg_dsn, min_size=1, max_size=2)
    except (OSError, asyncpg.PostgresError, ValueError, SystemExit):  # or no .env
        pytest.skip("no development database")
    ids = [uuid4(), uuid4()]
    try:
        if not await pool.fetchval("SELECT to_regclass('household_notes')"):
            pytest.skip("household_notes is not migrated")
        for i, name in zip(ids, ("rls-a", "rls-b"), strict=True):
            await pool.execute(
                "INSERT INTO users (id, display_name, role) VALUES ($1, $2, 'flatmate')", i, name
            )
        a, b = ids
        notes = Notes(PgNotes(pool), FakeEmbedder())
        mine = await notes.add(OWNER.__class__(a, "A", "flatmate"), "secret of a", scope="personal")
        # the login that created the table is the one connected, and it still cannot see the row
        owner = await pool.fetchval("SELECT current_user")
        assert owner == await pool.fetchval(
            "SELECT tableowner FROM pg_tables WHERE tablename = 'household_notes'"
        )
        async with as_user(pool, b) as conn:
            assert await conn.fetch("SELECT 1 FROM household_notes WHERE id = $1", mine["id"]) == []
            assert await conn.fetch("SELECT 1 FROM household_note_chunks") == []
        async with as_user(pool, a) as conn:
            assert (
                len(await conn.fetch("SELECT 1 FROM household_notes WHERE id = $1", mine["id"]))
                == 1
            )
        # without a person set, Postgres refuses to answer at all (fails closed, never lists rows)
        with pytest.raises(asyncpg.PostgresError):
            await pool.fetch("SELECT 1 FROM household_notes")
        # and through the service, as the other person
        b_user = OWNER.__class__(b, "B", "flatmate")
        assert await notes.search(b_user, "secret") == [] and await notes.visible_to(b_user) == []
        assert await notes.edit(b_user, mine["id"], body="hacked") is None
    finally:
        for i in ids:  # RLS applies to the cleanup too
            async with as_user(pool, i) as conn:
                await conn.execute("DELETE FROM household_notes WHERE author_id = $1", i)
        await pool.execute("DELETE FROM users WHERE id = ANY($1)", ids)
        await pool.close()
