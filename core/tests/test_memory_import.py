"""The one-off import of Arnav's `YETI/Memory/` notes into the box's empty bank."""

from uuid import uuid4

from yeti.auth import User
from yeti.memory import FakeBackend, Memory, bank_of
from yeti.memory_import import run
from yeti.memory_sync import MemoryLinks

OWNER = User(uuid4(), "Arnav", "owner")
BANK = bank_of(OWNER.id)


def vault(tmp_path):
    folder = tmp_path / "YETI" / "Memory"
    folder.mkdir(parents=True)
    (folder / "tea.md").write_text("---\ntype: memory\ntag: personal\n---\nDrinks oolong.\n")
    (folder / "pill.md").write_text("Takes a pill at night.\n")  # no tag: private
    (folder / "empty.md").write_text("---\ntag: personal\n---\n\n")
    (folder / "link.md").symlink_to(tmp_path / "outside.md")
    (tmp_path / "outside.md").write_text("Not a memory.")
    (tmp_path / "YETI" / "other.md").write_text("Not a memory either.")
    return tmp_path


async def test_each_note_is_retained_once_and_running_it_again_adds_nothing(tmp_path):
    backend, links, root = FakeBackend(), MemoryLinks(), vault(tmp_path)
    memory = Memory(backend, production=True, llm_role="yeti-private")
    assert await run(root, memory, links, OWNER) == 2
    assert sorted(backend.banks[BANK].values()) == ["Drinks oolong.", "Takes a pill at night."]
    assert sorted(backend.tags.values()) == ["personal", "private"]
    assert set(links.rows) == {"YETI/Memory/tea.md", "YETI/Memory/pill.md"}
    assert await run(root, memory, links, OWNER) == 0
    assert len(backend.banks[BANK]) == 2


async def test_a_lost_link_or_a_lost_bank_is_repaired_without_a_second_copy(tmp_path):
    backend, links, root = FakeBackend(), MemoryLinks(), vault(tmp_path)
    memory = Memory(backend)
    await run(root, memory, links, OWNER)
    before = dict(links.rows)
    links.rows.clear()  # the database came back without the links
    assert await run(root, memory, links, OWNER) == 0
    assert links.rows == before  # the same ids, from the paths
    backend.banks.clear()  # Hindsight came back empty
    assert await run(root, memory, links, OWNER) == 2
    assert links.rows == before


async def test_one_note_hindsight_refuses_does_not_stop_the_others(tmp_path, capsys):
    class Refusing(FakeBackend):
        async def retain(self, bank, document_id, text, *a, **kw):
            if "pill" in text:
                raise ValueError("Sensitive data pattern matched: Takes a pill")
            await super().retain(bank, document_id, text, *a, **kw)

    backend, links = Refusing(), MemoryLinks()
    assert await run(vault(tmp_path), Memory(backend), links, OWNER) == 1
    assert set(links.rows) == {"YETI/Memory/tea.md"}
    said = capsys.readouterr().out
    assert "YETI/Memory/pill.md" in said and "Takes a pill" not in said  # the path, not the text
