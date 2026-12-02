"""Vault, notes and memory as chat tools and as routes. One person never reads another's personal
notes or memories, by any route."""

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
        == 404
    )
    assert (
        c.patch(f"/v1/notes/{note['id']}", json={"deleted": True}, headers=PRIYA).status_code == 200
    )
    assert c.get("/v1/notes", headers=MARCO).json() == []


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
        {"id": "d1", "text": "Priya likes oat milk"}
    ]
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


def test_removing_a_person_deletes_their_memory_bank(app):
    c, access = app
    marco = next(u for u in access.users.users.values() if u.role == "flatmate")
    access.backend.banks[f"person-{marco.id}"] = {"d": "Marco likes whole milk"}
    assert c.delete(f"/v1/people/{marco.id}", headers=ARNAV).status_code == 200
    assert f"person-{marco.id}" not in access.backend.banks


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


async def test_the_background_tick_scans_the_vault_and_survives_a_failure(tmp_path):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from yeti.workers import tick

    scanned, closed = [], []

    class V:
        async def scan(self):
            scanned.append(1)
            raise OSError("disk gone")

    class C:
        async def run_once(self, now):
            closed.append(now)

    app = SimpleNamespace(state=SimpleNamespace(vault=V(), vault_memory=None, closer=C()))
    await tick(app, datetime.now(UTC), close=True, scan=True)  # the scan fails, closing still runs
    assert scanned == [1] and len(closed) == 1
