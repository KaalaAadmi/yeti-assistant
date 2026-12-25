"""Vault, notes and memory as chat tools and as routes. One person never reads another's personal
notes or memories, by any route."""

from uuid import uuid4

import pytest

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
from yeti.chat import Brain
from yeti.embed import FakeEmbedder
from yeti.memory import FakeBackend, Memory, bank_of
from yeti.models import FAST, PRIVATE
from yeti.notes import MemoryNotes, Notes
from yeti.vault import MemoryIndex, MemoryProposals, Vault

ARNAV, PRIYA, MARCO, JESS = ({"X-Dev-User": r} for r in ("owner", "partner", "flatmate", "guest"))


# --- chat tools --------------------------------------------------------------------------------
def brain(tmp_path, **kw) -> Brain:
    (tmp_path / "Home").mkdir(exist_ok=True)
    (tmp_path / "Home" / "Boiler.md").write_text("# Boiler\nThe boiler key is under the mat.\n")
    (tmp_path / "Private.md").write_text("---\nprivate: true\n---\nMy therapist is Dr Moss.\n")
    vault = Vault(tmp_path, MemoryIndex(), MemoryProposals(), FakeEmbedder())
    return Brain(vault=vault, notes=Notes(MemoryNotes(), FakeEmbedder()), **kw)


async def test_the_vault_answers_the_owner_and_stays_on_the_fast_role(registry, tmp_path):  # noqa: F811
    b = brain(tmp_path)
    await b.vault.scan()
    models = Models(calls_tool("vault_search", {"query": "boiler"}, "Under the mat."))
    service = chat_service(models)
    evs = await run(service, registry, "Where is the boiler key?", brain=b)
    assert text_of(evs) == "Under the mat." and models.roles == [FAST]
    assert only_turn(service)["data_class"] != "private"


async def test_a_private_vault_note_moves_the_turn_to_yeti_private(registry, tmp_path):  # noqa: F811
    b = brain(tmp_path)
    await b.vault.scan()
    models = Models(calls_tool("vault_search", {"query": "therapist"}, "Dr Moss."))
    service = chat_service(models)
    evs = await run(service, registry, "Who is my therapist?", brain=b)
    assert text_of(evs) == "Dr Moss." and models.roles == [FAST, PRIVATE]
    assert only_turn(service)["data_class"] == "private"


@pytest.mark.parametrize("who", [PARTNER, FLATMATE, GUEST])
async def test_nobody_but_the_owner_is_offered_the_vault(registry, tmp_path, who):  # noqa: F811
    b = brain(tmp_path)
    await b.vault.scan()
    models = Models(calls_tool("vault_search", {"query": "boiler"}, "done"))
    service = chat_service(models)
    evs = await run(service, registry, "boiler?", user=who, brain=b)
    assert "under the mat" not in text_of(evs).lower()
    assert not any(
        c["tool"] == "GetSearch" and c["server"] == "vault" for c in service.access.calls
    )


async def test_a_personal_note_is_private_and_a_shared_one_is_not(registry, tmp_path):  # noqa: F811
    b = brain(tmp_path)
    await b.notes.add(PARTNER, "Priya's gift idea is a kettle", scope="personal")
    await b.notes.add(PARTNER, "Bin day is Tuesday", scope="shared")
    models = Models(calls_tool("search_notes", {"query": "gift kettle"}, "A kettle."))
    service = chat_service(models)
    await run(service, registry, "gift?", user=PARTNER, brain=b)
    assert models.roles == [FAST, PRIVATE]
    models = Models(calls_tool("search_notes", {"query": "bin day"}, "Tuesday."))
    service = chat_service(models)
    await run(service, registry, "bins?", user=FLATMATE, brain=b)
    assert models.roles == [FAST]


async def test_another_persons_personal_note_is_never_seen_not_even_by_the_owner(
    registry,  # noqa: F811
    tmp_path,
):
    b = brain(tmp_path)
    await b.notes.add(PARTNER, "Priya's gift idea is a kettle", scope="personal")
    for who in (OWNER, FLATMATE):
        models = Models(calls_tool("search_notes", {"query": "gift kettle"}, "ok"))
        service = chat_service(models)
        await run(service, registry, "gift?", user=who, brain=b)
        assert "kettle" not in str(service.access.calls)
        assert models.roles == [FAST]  # nothing private reached the turn


async def test_a_guest_is_not_offered_notes(registry, tmp_path):  # noqa: F811
    b = brain(tmp_path)
    models = Models(calls_tool("add_note", {"body": "x", "scope": "personal"}, "done"))
    service = chat_service(models)
    await run(service, registry, "note x", user=GUEST, brain=b)
    assert await b.notes.store.visible(GUEST.id) == []


async def test_a_flatmate_cannot_write_a_shared_note_without_a_grant(registry, tmp_path):  # noqa: F811
    b = brain(tmp_path, can_share=False)
    models = Models(calls_tool("add_note", {"body": "x", "scope": "shared"}, "done"))
    await run(chat_service(models), registry, "note x", user=FLATMATE, brain=b)
    assert await b.notes.store.visible(MARCO_ID) == []


MARCO_ID = FLATMATE.id


async def test_recalled_memories_reach_the_prompt_and_only_the_askers(registry, tmp_path):  # noqa: F811
    backend = FakeBackend()
    memory = Memory(backend)
    await memory.retain(PARTNER, "Priya likes oat milk", tag="personal")
    await memory.retain(FLATMATE, "Marco likes whole milk", tag="personal")
    seen: list[str] = []

    async def stream(messages, info):
        seen.append(str(messages) + str(info.instructions))
        yield "ok"

    service = chat_service(Models(stream))
    await run(service, registry, "milk please", user=PARTNER, brain=Brain(memory=memory))
    assert "oat milk" in seen[0] and "whole milk" not in seen[0]


async def prompt_seen(reg, memory, **kw):
    """What the model was handed on one turn, and the roles it ran on."""
    seen: list[str] = []

    async def stream(messages, info):
        seen.append(str(info.instructions))
        yield "ok"

    models = Models(stream)
    service = chat_service(models)
    await run(
        service, registry, "morning medication", user=PARTNER, brain=Brain(memory=memory), **kw
    )
    return seen[0], models.roles, only_turn(service)


async def test_a_private_fact_never_reaches_a_cloud_role_turn_and_never_escalates(registry):  # noqa: F811
    memory = Memory(FakeBackend())
    await memory.retain(PARTNER, "Priya takes medication in the morning", tag="private")
    await memory.retain(PARTNER, "Priya likes the morning Luas", tag="personal")
    prompt, roles, turn = await prompt_seen(registry, memory)
    assert "medication" not in prompt and "morning Luas" in prompt
    assert roles == [FAST] and turn["data_class"] != "private"


async def test_a_private_fact_does_reach_a_turn_already_on_yeti_private(registry):  # noqa: F811
    memory = Memory(FakeBackend())
    await memory.retain(PARTNER, "Priya takes medication in the morning", tag="private")
    prompt, roles, _ = await prompt_seen(registry, memory, private=True)
    assert "medication" in prompt and roles == [PRIVATE]


async def test_an_untagged_fact_counts_as_private_and_fails_closed(registry):  # noqa: F811
    memory = Memory(FakeBackend())
    memory.backend.banks[bank_of(PARTNER.id)] = {"d": "Priya takes medication in the morning"}
    prompt, *_ = await prompt_seen(registry, memory)
    assert "medication" not in prompt
    prompt, *_ = await prompt_seen(registry, memory, private=True)
    assert "medication" in prompt
    assert (await memory.list_for(PARTNER))[0].tag == "private"


async def test_memory_down_is_not_a_failed_turn(registry):  # noqa: F811
    backend = FakeBackend()
    backend.down = True
    models = Models(lambda m, i: _say("ok"))
    evs = await run(
        chat_service(models), registry, "hi", user=PARTNER, brain=Brain(memory=Memory(backend))
    )
    assert text_of(evs) == "ok"


# --- routes ------------------------------------------------------------------------------------
@pytest.fixture
def app(make_settings, monkeypatch):
    client, users, access = boot(make_settings, monkeypatch, hindsight_url="http://hindsight.test")
    with client:
        yield client, access


def test_notes_are_private_to_their_author_over_the_api(app):
    c, _ = app
    mine = c.post("/v1/notes", json={"body": "Priya's secret plan"}, headers=PRIYA).json()
    c.post("/v1/notes", json={"body": "Bins on Tuesday", "scope": "shared"}, headers=PRIYA)
    for who in (ARNAV, MARCO):
        bodies = [n["body"] for n in c.get("/v1/notes", headers=who).json()]
        assert bodies == ["Bins on Tuesday"]
        assert (
            c.patch(f"/v1/notes/{mine['id']}", json={"body": "x"}, headers=who).status_code == 404
        )
    assert [n["mine"] for n in c.get("/v1/notes", headers=PRIYA).json()] == [True, True]


def test_a_shared_note_is_read_by_all_and_edited_only_by_its_author(app):
    c, _ = app
    note = c.post(
        "/v1/notes", json={"body": "Wifi is on the fridge", "scope": "shared"}, headers=PRIYA
    ).json()
    assert (
        c.patch(f"/v1/notes/{note['id']}", json={"body": "hacked"}, headers=MARCO).status_code
        == 403
    )
    assert c.get(f"/v1/notes/{note['id']}", headers=PRIYA).json()["body"] == "Wifi is on the fridge"
    assert (
        c.patch(f"/v1/notes/{note['id']}", json={"deleted": True}, headers=PRIYA).status_code == 200
    )
    assert c.get("/v1/notes", headers=MARCO).json() == []


def test_who_may_delete_a_shared_note(app):
    """Q50 option B: the author, Arnav, or a `shared_notes` grantee. Anyone else reads it only."""
    c, access = app
    marco = next(u for u in access.users.users.values() if u.role == "flatmate")

    def shared(by):
        return c.post("/v1/notes", json={"body": "Bins", "scope": "shared"}, headers=by).json()

    def delete(note, by):
        return c.patch(f"/v1/notes/{note['id']}", json={"deleted": True}, headers=by).status_code

    # a flatmate without the grant reads it, and cannot delete it (403, not 404: they can see it)
    note = shared(PRIYA)
    assert c.get(f"/v1/notes/{note['id']}", headers=MARCO).status_code == 200
    assert delete(note, MARCO) == 403
    assert c.get(f"/v1/notes/{note['id']}", headers=PRIYA).status_code == 200
    # a guest never gets that far
    assert delete(note, JESS) == 403
    # the grantee deletes it
    access.grants[marco.id] = {"shared_notes"}
    assert delete(note, MARCO) == 200
    assert c.get(f"/v1/notes/{note['id']}", headers=PRIYA).status_code == 404
    # the author deletes their own, and so does Arnav, who did not write it
    own = shared(MARCO)
    assert delete(own, MARCO) == 200
    theirs = shared(PRIYA)
    assert delete(theirs, ARNAV) == 200
    assert c.get("/v1/notes", headers=PRIYA).json() == []
    # Priya is a partner, and a partner with no grant may not delete a flatmate's shared note
    access.grants.pop(marco.id)
    access.grants[marco.id] = {"shared_notes"}
    marcos = shared(MARCO)
    assert delete(marcos, PRIYA) == 403
    # a personal note is its author's alone: Arnav and a grantee get a 404, as for a missing one
    mine = c.post("/v1/notes", json={"body": "Priya's secret"}, headers=PRIYA).json()
    assert delete(mine, ARNAV) == 404
    assert delete(mine, MARCO) == 404
    assert c.get(f"/v1/notes/{mine['id']}", headers=PRIYA).status_code == 200
    assert delete(mine, PRIYA) == 200


def test_reading_one_note_by_id_follows_the_same_privacy_as_the_list(app):
    c, _ = app
    mine = c.post("/v1/notes", json={"body": "Priya's secret plan"}, headers=PRIYA).json()
    shared = c.post(
        "/v1/notes", json={"body": "Bins on Tuesday", "scope": "shared"}, headers=PRIYA
    ).json()
    assert c.get(f"/v1/notes/{mine['id']}", headers=PRIYA).json()["body"] == "Priya's secret plan"
    # nobody else gets a personal note, the owner included, and it looks the same as "not there"
    for who in (ARNAV, MARCO):
        assert c.get(f"/v1/notes/{mine['id']}", headers=who).status_code == 404
    assert c.get(f"/v1/notes/{uuid4()}", headers=ARNAV).status_code == 404
    # the household reads a shared one, and only its author is marked as the owner of it
    for who in (ARNAV, PRIYA, MARCO):
        assert c.get(f"/v1/notes/{shared['id']}", headers=who).json()["body"] == "Bins on Tuesday"
    assert c.get(f"/v1/notes/{shared['id']}", headers=MARCO).json()["mine"] is False
    assert c.get(f"/v1/notes/{shared['id']}", headers=JESS).status_code == 403
    # a deleted note is gone for everyone
    c.patch(f"/v1/notes/{shared['id']}", json={"deleted": True}, headers=PRIYA)
    assert c.get(f"/v1/notes/{shared['id']}", headers=MARCO).status_code == 404


def test_no_route_hands_anyone_another_persons_notes_or_memory(app):
    """Sweep every GET that needs no id, as each other person, for Priya's private words."""
    c, access = app
    users = {u.role: u for u in access.users.users.values()}
    secret_note, secret_fact = "priya-note-secret-7731", "priya-memory-secret-4402"
    mine = c.post("/v1/notes", json={"body": secret_note}, headers=PRIYA).json()
    access.backend.banks[f"person-{users['partner'].id}"] = {"d1": secret_fact}
    assert secret_note in c.get("/v1/notes", headers=PRIYA).text  # the secrets are really there
    assert secret_fact in c.get("/v1/memories", headers=PRIYA).text

    paths = [
        p
        for p, ops in c.app.openapi()["paths"].items()
        if "get" in ops and "{" not in p and not p.endswith("/events")
    ]
    assert (
        "/v1/notes" in paths and "/v1/memories" in paths
    )  # the sweep covers the routes in question
    for who in (ARNAV, MARCO, JESS):
        for path in paths:
            reply = c.get(path, headers=who)
            assert secret_note not in reply.text, (who, path)
            assert secret_fact not in reply.text, (who, path)
        assert c.get(f"/v1/notes/{mine['id']}", headers=who).status_code in (403, 404)


def test_a_guest_has_no_notes_no_memories_no_proposals(app):
    c, _ = app
    assert c.get("/v1/notes", headers=JESS).status_code == 403
    assert c.post("/v1/notes", json={"body": "x"}, headers=JESS).status_code == 403
    assert c.get("/v1/memories", headers=JESS).status_code == 403
    assert c.get("/v1/proposals", headers=JESS).status_code == 403


def test_a_flatmate_needs_the_grant_for_a_shared_note(app):
    c, access = app
    body = {"body": "x", "scope": "shared"}
    assert c.post("/v1/notes", json=body, headers=MARCO).status_code == 403
    marco = next(u for u in access.users.users.values() if u.role == "flatmate")
    access.grants[marco.id] = {"shared_notes"}
    assert c.post("/v1/notes", json=body, headers=MARCO).status_code == 201


def test_memories_are_your_own_to_list_edit_and_delete(app):
    c, access = app
    users = {u.role: u for u in access.users.users.values()}
    bank = access.backend.banks
    bank[f"person-{users['partner'].id}"] = {"d1": "Priya likes oat milk"}
    bank[f"person-{users['flatmate'].id}"] = {"d2": "Marco likes whole milk"}
    assert c.get("/v1/memories", headers=PRIYA).json() == [
        {
            "id": "d1",
            "text": "Priya likes oat milk",
            "data_class": "private",
            "source": None,
            "source_at": None,
        }
    ]  # fmt: skip  (filed with no tag and no source: private, and no source line)
    assert c.delete("/v1/memories/d2", headers=PRIYA).status_code == 404  # Marco's, not hers
    assert c.patch("/v1/memories/d2", json={"text": "x"}, headers=PRIYA).status_code == 404
    assert bank[f"person-{users['flatmate'].id}"] == {"d2": "Marco likes whole milk"}
    assert (
        c.patch("/v1/memories/d1", json={"text": "Priya likes soy milk"}, headers=PRIYA).status_code
        == 200
    )
    assert c.get("/v1/memories", headers=PRIYA).json()[0]["text"] == "Priya likes soy milk"
    assert c.delete("/v1/memories/d1", headers=PRIYA).json() == {"forgotten": True}
    assert c.get("/v1/memories", headers=PRIYA).json() == []


def test_a_memory_lists_its_class_and_where_it_came_from_and_an_edit_keeps_both(app):
    c, access = app
    priya = {u.role: u for u in access.users.users.values()}["partner"]
    bank = f"person-{priya.id}"
    be = access.backend
    be.banks[bank] = {"new": "Likes the Luas", "old": "Has a cat"}
    be.tags[bank, "new"] = "personal"
    be.sources[bank, "new"] = ("Morning plans", "2026-12-03")
    got = {m["id"]: m for m in c.get("/v1/memories", headers=PRIYA).json()}
    assert got["new"]["data_class"] == "personal"
    assert (got["new"]["source"], got["new"]["source_at"]) == ("Morning plans", "2026-12-03")
    assert got["old"]["data_class"] == "private" and got["old"]["source"] is None  # filed before
    edited = c.patch("/v1/memories/new", json={"text": "Loves the Luas"}, headers=PRIYA).json()
    assert (edited["data_class"], edited["source"]) == ("personal", "Morning plans")
    assert be.sources[bank, "new"] == ("Morning plans", "2026-12-03")


async def _propose(c):
    vault = c.app.state.vault
    (vault.root / "Home").mkdir(exist_ok=True)
    (vault.root / "Home" / "Wifi.md").write_text("old\n")
    row, _ = await vault.propose("Home/Wifi.md", "new\n", "the password changed")
    return row


def test_a_proposal_is_decided_only_by_the_owner_and_applies_once(app):
    import asyncio

    c, _ = app
    row = asyncio.run(_propose(c))
    pid = str(row["id"])
    assert [p["id"] for p in c.get("/v1/proposals", headers=ARNAV).json()] == [pid]
    for who in (PRIYA, MARCO, JESS):
        assert c.get("/v1/proposals", headers=who).status_code == 403
        assert (
            c.post(
                f"/v1/proposals/{pid}/decision", json={"decision": "approve"}, headers=who
            ).status_code
            == 403
        )
    wifi = c.app.state.vault.root / "Home" / "Wifi.md"
    assert wifi.read_text() == "old\n"  # nothing written without the decision
    ok = c.post(f"/v1/proposals/{pid}/decision", json={"decision": "approve"}, headers=ARNAV)
    assert (
        ok.status_code == 200 and ok.json()["status"] == "approved" and wifi.read_text() == "new\n"
    )
    again = c.post(f"/v1/proposals/{pid}/decision", json={"decision": "approve"}, headers=ARNAV)
    assert again.status_code == 404


def test_a_proposal_for_a_note_that_changed_is_a_conflict(app):
    import asyncio

    c, _ = app
    row = asyncio.run(_propose(c))
    (c.app.state.vault.root / "Home" / "Wifi.md").write_text("edited by hand\n")
    got = c.post(f"/v1/proposals/{row['id']}/decision", json={"decision": "approve"}, headers=ARNAV)
    assert got.status_code == 409
    assert (c.app.state.vault.root / "Home" / "Wifi.md").read_text() == "edited by hand\n"
