"""Arnav's memories are notes in YETI/Memory/, and the vault wins."""

import shutil
from pathlib import Path

import pytest

from tests.test_chat import OWNER, PARTNER
from tests.test_vault import FIXTURES, make
from yeti.memory import FakeBackend, Memory, bank_of
from yeti.memory_sync import MemoryLinks, VaultMemory


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "vault"
    shutil.copytree(FIXTURES, root, ignore=shutil.ignore_patterns("YETI"))
    vault = make(root)
    backend = FakeBackend()
    memory = Memory(backend)
    link = VaultMemory(vault, MemoryLinks(), memory, OWNER.id)
    memory.link = link
    return vault, memory, backend, link, root


def notes(root: Path):
    return (
        sorted((root / "YETI" / "Memory").glob("*.md"))
        if (root / "YETI" / "Memory").is_dir()
        else []
    )


async def test_a_fact_kept_for_arnav_also_becomes_a_note_but_not_for_anyone_else(world):
    vault, memory, _, _, root = world
    doc = await memory.retain(OWNER, "Arnav takes tea with no sugar")
    await memory.retain(PARTNER, "Priya takes coffee")
    (note,) = notes(root)
    text = note.read_text()
    assert "type: memory" in text and "source: yeti" in text and "Arnav takes tea" in text
    assert doc[:8] in note.name and "Priya" not in text
    assert (await vault.search("tea sugar"))[0].path.startswith("YETI/Memory/")


async def test_the_note_carries_the_tag_and_an_edit_that_drops_it_makes_it_private(world):
    vault, memory, backend, link, root = world
    doc = await memory.retain(OWNER, "Arnav takes tea with no sugar", tag="personal")
    (note,) = notes(root)
    assert "tag: personal" in note.read_text()
    await vault.scan()
    note.write_text("---\ntype: memory\n---\nArnav takes tea with one sugar now\n")
    await link.sync(await vault.scan())
    assert backend.tags[bank_of(OWNER.id), doc] == "private"
    assert await memory.recall(OWNER, "tea sugar") == []


async def test_editing_the_note_updates_the_memory(world):
    vault, memory, backend, link, root = world
    doc = await memory.retain(OWNER, "Arnav takes tea with no sugar")
    (note,) = notes(root)
    await vault.scan()
    note.write_text("---\ntype: memory\n---\nArnav takes tea with one sugar now\n")
    scan = await vault.scan()
    assert scan.changed == [f"YETI/Memory/{note.name}"]
    await link.sync(scan)
    assert backend.banks[bank_of(OWNER.id)] == {doc: "Arnav takes tea with one sugar now"}
    again = await vault.scan()
    assert again.changed == [] and notes(root) == [note]  # nothing written back, no loop


async def test_deleting_the_note_forgets_the_memory(world):
    vault, memory, backend, link, root = world
    await memory.retain(OWNER, "Arnav takes tea with no sugar")
    keep = await memory.retain(OWNER, "Arnav runs on Sundays")
    (tea,) = [n for n in notes(root) if "tea" in n.name]
    await vault.scan()
    tea.unlink()
    await link.sync(await vault.scan())
    assert list(backend.banks[bank_of(OWNER.id)]) == [keep]
    assert await memory.recall(OWNER, "tea sugar") == []


async def test_an_emptied_note_means_forget_and_is_removed(world):
    vault, memory, backend, link, root = world
    await memory.retain(OWNER, "Arnav takes tea with no sugar")
    (note,) = notes(root)
    await vault.scan()
    note.write_text("---\ntype: memory\n---\n\n")
    await link.sync(await vault.scan())
    assert backend.banks[bank_of(OWNER.id)] == {} and notes(root) == []


async def test_forgetting_from_the_app_removes_the_note(world):
    _, memory, _, _, root = world
    doc = await memory.retain(OWNER, "Arnav takes tea with no sugar")
    assert notes(root)
    await memory.forget(OWNER, doc)
    assert notes(root) == []


async def test_retaining_again_with_the_same_id_rewrites_the_same_note(world):
    _, memory, _, _, root = world
    doc = await memory.retain(OWNER, "Arnav takes tea with no sugar")
    await memory.retain(OWNER, "Arnav takes coffee", document_id=doc)
    (note,) = notes(root)
    assert "coffee" in note.read_text() and "tea" not in note.read_text()


async def test_a_hand_made_note_in_the_folder_without_a_memory_is_left_alone(world):
    vault, _, backend, link, root = world
    (root / "YETI" / "Memory").mkdir(parents=True)
    (root / "YETI" / "Memory" / "mine.md").write_text("# Mine\njust a note")
    await link.sync(await vault.scan())
    assert backend.banks == {}
    (root / "YETI" / "Memory" / "mine.md").unlink()
    await link.sync(await vault.scan())
    assert backend.banks == {}
