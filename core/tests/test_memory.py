"""Memory: one person's recall never reaches another's bank, and forgetting forgets."""

import pytest
from pydantic import ValidationError

from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from yeti.memory import HOUSE, FakeBackend, Memory, MemoryRefused, bank_of
from yeti.settings import Settings


def make(**kw):
    backend = FakeBackend()
    return Memory(backend, **kw), backend


async def test_recall_searches_only_the_askers_bank_and_the_house():
    memory, backend = make()
    await memory.retain(PARTNER, "Priya is allergic to walnuts", tag="personal")
    await memory.retain(FLATMATE, "Marco's walnuts are in the top cupboard", tag="personal")
    backend.banks.setdefault(HOUSE, {})["h1"] = "The walnuts shelf is by the kettle"
    backend.tags[HOUSE, "h1"] = "personal"
    got = await memory.recall(PARTNER, "walnuts")
    assert sorted(got) == ["Priya is allergic to walnuts", "The walnuts shelf is by the kettle"]
    assert {b for _, b in backend.asked} == {bank_of(PARTNER.id), HOUSE}  # Marco's was never asked
    assert "Marco" not in await memory.recall_text(PARTNER, "walnuts")


async def test_the_owner_has_no_window_into_other_peoples_banks_either():
    memory, backend = make()
    await memory.retain(PARTNER, "Priya's secret plan is a surprise trip")
    assert await memory.recall(OWNER, "surprise trip secret plan") == []
    assert await memory.list_for(OWNER) == []
    assert bank_of(PARTNER.id) not in {b for _, b in backend.asked}


async def test_a_guest_has_no_bank_no_recall_and_nothing_is_stored():
    memory, backend = make()
    assert memory.banks_for(GUEST) == []
    assert await memory.retain(GUEST, "Jess likes tea") is None
    assert (
        await memory.recall(GUEST, "tea") == [] and await memory.recall_text(GUEST, "tea") == "none"
    )
    assert await memory.list_for(GUEST) == [] and backend.banks == {} and backend.asked == []
    assert (
        memory.banks_for(type(GUEST)(None, "Someone", "guest")) == []
    )  # a Discord guest has no id


async def test_the_recall_block_is_cut_at_whole_facts_without_repeats():
    memory, _ = make()
    for i in range(40):
        await memory.retain(
            PARTNER, f"fact number {i:02d} about tea, biscuits and more tea " * 2, tag="personal"
        )
    await memory.retain(
        PARTNER, "fact number 03 about tea, biscuits and more tea " * 2, tag="personal"
    )  # a repeat
    lines = (await memory.recall_text(PARTNER, "tea")).splitlines()
    assert 5 < len(lines) < 40  # cut, not everything
    assert sum(len(x) - 2 for x in lines) <= 1500
    assert all(x.startswith("- fact number") and x.rstrip().endswith("more tea") for x in lines)
    assert len({x.lower() for x in lines}) == len(lines)


async def test_a_broken_memory_never_fails_a_turn_and_says_none():
    memory, backend = make()
    await memory.retain(PARTNER, "likes tea")
    backend.down = True
    assert await memory.recall(PARTNER, "tea") == []
    assert await memory.recall_text(PARTNER, "tea") == "none"


async def test_forgetting_removes_it_from_recall_and_the_list():
    memory, _ = make()
    keep = await memory.retain(PARTNER, "likes tea")
    gone = await memory.retain(PARTNER, "likes biscuits with tea")
    await memory.forget(PARTNER, gone)
    assert [f.id for f in await memory.list_for(PARTNER)] == [keep]
    assert await memory.recall(PARTNER, "biscuits") == []


async def test_tool_forget_needs_approval_and_approved_forget_acts():
    from yeti.connectors.base import NeedsApproval

    memory, _ = make()
    doc_id = await memory.retain(PARTNER, "likes green tea in the morning")
    with pytest.raises(NeedsApproval) as exc:
        await memory.tool_forget(PARTNER, "green tea")
    assert exc.value.own is True
    assert exc.value.action["server"] == "memory"
    assert exc.value.action["tool"] == "ForgetMemory"
    assert exc.value.action["input"]["document_id"] == doc_id

    # and once approved:
    res = await memory.forget_approved(PARTNER, doc_id)
    assert "Forgot" in res.text
    assert await memory.list_for(PARTNER) == []


async def test_you_cannot_forget_someone_elses_fact_by_its_id():
    memory, _ = make()
    theirs = await memory.retain(PARTNER, "Priya's fact")
    await memory.forget(FLATMATE, theirs)  # same id, wrong bank: nothing happens
    assert [f.text for f in await memory.list_for(PARTNER)] == ["Priya's fact"]


async def test_editing_a_fact_replaces_it_under_the_same_id():
    memory, _ = make()
    doc = await memory.retain(PARTNER, "likes tea")
    await memory.retain(PARTNER, "likes coffee now", document_id=doc)
    assert [(f.id, f.text) for f in await memory.list_for(PARTNER)] == [(doc, "likes coffee now")]


async def test_removing_a_person_deletes_their_whole_bank_and_only_theirs():
    memory, backend = make()
    await memory.retain(PARTNER, "likes tea")
    await memory.retain(FLATMATE, "likes coffee")
    await memory.forget_person(PARTNER.id)
    assert bank_of(PARTNER.id) not in backend.banks and bank_of(FLATMATE.id) in backend.banks
    assert await memory.recall(PARTNER, "tea") == []


async def test_production_refuses_to_retain_unless_the_role_is_yeti_private():
    for role in ("yeti-fast", "yeti-deep"):
        memory, backend = make(production=True, llm_role=role)
        with pytest.raises(MemoryRefused):
            await memory.retain(PARTNER, "likes tea")
        assert backend.banks == {}
    memory, _ = make(production=True, llm_role="yeti-private")
    assert await memory.retain(PARTNER, "likes tea")
    dev, _ = make(production=False, llm_role="yeti-fast")
    assert await dev.retain(PARTNER, "likes tea")


def test_production_settings_refuse_to_start_with_another_role(make_settings):
    with pytest.raises(ValidationError, match="yeti-private"):
        make_settings(yeti_env="production", hindsight_llm_role="yeti-fast")
    assert make_settings(yeti_env="production").hindsight_role == "yeti-private"
    assert make_settings(yeti_env="production", hindsight_llm_role="yeti-private")
    assert make_settings().hindsight_role == "yeti-fast"  # the work laptop


class Link:
    """What the owner's vault link sees."""

    def __init__(self, owner_id):
        self.owner_id, self.kept, self.dropped = owner_id, {}, []

    async def retained(self, document_id, text, tag):
        self.kept[document_id] = text

    async def forgot(self, document_id):
        self.dropped.append(document_id)
        self.kept.pop(document_id, None)


async def test_only_the_owners_memories_are_mirrored_into_the_vault():
    link = Link(OWNER.id)
    memory, _ = make(link=link)
    mine = await memory.retain(OWNER, "Arnav takes tea with no sugar")
    await memory.retain(PARTNER, "Priya takes coffee")
    assert link.kept == {mine: "Arnav takes tea with no sugar"}
    await memory.forget(OWNER, mine)
    assert link.dropped == [mine]
    await memory.forget(PARTNER, "x")
    assert link.dropped == [mine]


def test_settings_type_is_unchanged():
    assert Settings.model_fields["hindsight_llm_role"].default is None
