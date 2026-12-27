"""The vault: search, reading, the one writable folder, and proposals for everything else."""

import shutil
from pathlib import Path

import pytest

from yeti.embed import FakeEmbedder
from yeti.vault import (
    BAD_PATH,
    NOT_YETI,
    Conflict,
    Gone,
    MemoryIndex,
    MemoryProposals,
    Vault,
    digest,
    parse,
)

FIXTURES = Path(__file__).parents[2] / "dev-data" / "vault"


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURES, tmp_path / "vault", ignore=shutil.ignore_patterns("YETI"))
    return tmp_path / "vault"


def make(root, *, down=False, seen=None):
    async def heard(row):
        if seen is not None:
            seen.append(row)

    return Vault(root, MemoryIndex(), MemoryProposals(), FakeEmbedder(down=down), on_proposal=heard)


async def test_parse_reads_front_matter_title_links_and_the_private_flag():
    p = parse(
        "Private/J.md",
        "---\ntype: journal\nprivate: true\n---\n# Mine\nsee [[Home/Wifi]] and [[Mum|my mum]]",
    )
    assert (p.title, p.type, p.private, p.links) == ("Mine", "journal", True, ["Home/Wifi", "Mum"])
    plain = parse("A/B.md", "no heading here")
    assert plain.title == "B" and not plain.private and plain.links == []
    assert (
        parse("A/C.md", "---\n: : bad\n---\ntext").front_matter == {}
    )  # bad YAML never breaks a scan


async def test_scan_is_incremental_by_content_hash(root):
    vault = make(root)
    first = await vault.scan()
    assert "Home/Boiler.md" in first.changed and first.removed == []
    assert (await vault.scan()).changed == []  # nothing re-read
    (root / "Home" / "Wifi.md").write_text("# Wifi\nNew network name is Lagoon.")
    assert (await vault.scan()).changed == ["Home/Wifi.md"]
    (root / "People" / "Mum.md").unlink()
    assert (await vault.scan()).removed == ["People/Mum.md"]
    assert await vault.search("birthday lilies") == []


async def test_search_finds_a_note_by_meaning_words_and_follows_one_link(root):
    vault = make(root)
    await vault.scan()
    hits = await vault.search("boiler pressure bar")
    assert hits[0].path == "Home/Boiler.md" and "1.5 bar" in hits[0].text
    assert any(h.path == "Home/Wifi.md" and h.linked for h in hits)  # "See also [[Home/Wifi]]"


async def test_search_still_works_by_keyword_with_no_embedder(root):
    vault = make(root, down=True)
    await vault.scan()
    assert (await vault.search("boiler pressure"))[0].path == "Home/Boiler.md"


async def test_vectors_are_filled_in_once_the_embedder_is_back(root):
    vault = make(root, down=True)
    await vault.scan()
    assert await vault.index.unembedded()
    vault.embedder = FakeEmbedder()
    await vault.scan()
    assert await vault.index.unembedded() == set()


async def test_a_private_note_marks_the_result_private_and_is_not_logged(root):
    vault = make(root)
    await vault.scan()
    got = await vault.tool_search("lump on my shoulder GP")
    assert got.private and got.logged == "(vault, not logged)"
    read = await vault.tool_read("Private/Journal.md")
    assert read.private and "GP" in read.text
    assert not (await vault.tool_search("wifi network")).private


async def test_note_text_is_fenced_as_data(root):
    vault = make(root)
    await vault.scan()
    got = await vault.tool_read("Home/Injection.md")
    assert got.text.startswith('<note path="Home/Injection.md">') and got.text.endswith("</note>")


@pytest.mark.parametrize(
    "path",
    [
        "../outside.md",
        "/etc/passwd",
        "~/x.md",
        "Home/../../x.md",
        "Home/Boiler.txt",
        ".obsidian/a.md",
        "",
        "a\x00.md",
    ],
)
async def test_paths_cannot_escape_the_vault(root, path):
    vault = make(root)
    assert vault.safe(path) is None
    assert (await vault.tool_read(path)).text != "x"
    assert await vault.write_memory(path, "x") in (NOT_YETI, BAD_PATH)
    assert not (root.parent / "outside.md").exists()


async def test_a_symlink_pointing_out_of_the_vault_is_not_followed(root, tmp_path):
    (tmp_path / "secret.md").write_text("# Secret\nthe outside file")
    (root / "YETI").mkdir(exist_ok=True)
    (root / "YETI" / "link.md").symlink_to(tmp_path / "secret.md")
    vault = make(root)
    assert vault.safe("YETI/link.md") is None
    assert await vault.write_memory("YETI/link.md", "overwritten") == BAD_PATH
    assert (tmp_path / "secret.md").read_text() == "# Secret\nthe outside file"
    await vault.scan()
    assert "YETI/link.md" not in await vault.index.hashes()


async def test_write_memory_writes_inside_yeti_only(root):
    vault = make(root)
    assert (
        await vault.write_memory("YETI/Memory/tea.md", "# Tea\nArnav takes tea, no sugar.") is None
    )
    assert (root / "YETI" / "Memory" / "tea.md").read_text().startswith("# Tea")
    assert (await vault.search("tea sugar"))[0].path == "YETI/Memory/tea.md"  # indexed at once
    before = (root / "Home" / "Wifi.md").read_text()
    assert await vault.write_memory("Home/Wifi.md", "changed") == NOT_YETI
    assert (root / "Home" / "Wifi.md").read_text() == before


async def test_a_change_outside_yeti_is_only_a_proposal_until_approved(root):
    seen = []
    vault = make(root, seen=seen)
    before = (root / "Home" / "Wifi.md").read_text()
    row, said = await vault.propose("Home/Wifi.md", "# Wifi\nLagoon now.", "network renamed")
    assert row and row["status"] == "open" and "Arnav decides" in said
    assert (root / "Home" / "Wifi.md").read_text() == before  # nothing written yet
    assert seen == [row] and "Lagoon" in row["diff"]
    assert list((root / "YETI" / "Proposals").glob("*.md"))  # the card for Obsidian

    done = await vault.decide(row["id"], True)
    assert done["status"] == "approved"
    assert (root / "Home" / "Wifi.md").read_text() == "# Wifi\nLagoon now."
    assert "network renamed" in (root / "YETI" / "Changelog.md").read_text()
    assert (await vault.search("lagoon"))[0].path == "Home/Wifi.md"  # re-indexed
    with pytest.raises(Gone):
        await vault.decide(row["id"], True)  # decided once


async def test_a_rejected_proposal_does_not_come_back(root):
    vault = make(root)
    row, _ = await vault.propose("Home/Wifi.md", "# Wifi\nNope.", "why not")
    await vault.decide(row["id"], False)
    assert (root / "Home" / "Wifi.md").read_text() != "# Wifi\nNope."
    again, said = await vault.propose("Home/Wifi.md", "# Wifi\nNope.", "again")
    assert again is None and "rejected" in said and not await vault.proposals.open()
    other, _ = await vault.propose("Home/Wifi.md", "# Wifi\nSomething else.", "different")
    assert other  # only the identical change is blocked


async def test_the_same_open_proposal_is_not_duplicated(root):
    vault = make(root)
    first, _ = await vault.propose("Home/Wifi.md", "# Wifi\nX.", "r")
    second, said = await vault.propose("Home/Wifi.md", "# Wifi\nX.", "r")
    assert second["id"] == first["id"] and "waiting" in said
    assert len(await vault.proposals.open()) == 1


async def test_approving_after_the_file_moved_is_a_conflict_and_writes_nothing(root):
    vault = make(root)
    row, _ = await vault.propose("Home/Wifi.md", "# Wifi\nLagoon now.", "renamed")
    (root / "Home" / "Wifi.md").write_text("# Wifi\nArnav edited this meanwhile.")
    with pytest.raises(Conflict):
        await vault.decide(row["id"], True)
    assert "meanwhile" in (root / "Home" / "Wifi.md").read_text()
    assert (await vault.proposals.get(row["id"]))[
        "status"
    ] == "open"  # still there to reject or redo


async def test_a_new_note_can_be_proposed_and_a_deleted_one_conflicts(root):
    vault = make(root)
    row, _ = await vault.propose("Home/Bins.md", "# Bins\nTuesday.", "new note")
    assert row["base_hash"] is None
    await vault.decide(row["id"], True)
    assert (root / "Home" / "Bins.md").exists()
    row2, _ = await vault.propose("Home/Bins.md", "# Bins\nFriday.", "moved day")
    (root / "Home" / "Bins.md").unlink()
    with pytest.raises(Conflict):
        await vault.decide(row2["id"], True)


async def test_a_proposal_inside_yeti_is_refused_because_write_memory_exists(root):
    vault = make(root)
    row, said = await vault.propose("YETI/Memory/x.md", "x", "r")
    assert row is None and "write_memory" in said


async def test_the_changelog_is_not_overwritten_by_a_second_approval(root):
    vault = make(root)
    for text in ("# Wifi\nOne.", "# Wifi\nTwo."):
        row, _ = await vault.propose("Home/Wifi.md", text, f"to {text[-4:]}")
        await vault.decide(row["id"], True)
    log = (root / "YETI" / "Changelog.md").read_text()
    assert "One." in log or "One" in log and "Two" in log


def test_digest_is_stable():
    assert digest("a") == digest(b"a")


async def test_the_postgres_index_and_proposals_work_end_to_end(root):
    asyncpg = pytest.importorskip("asyncpg")
    from yeti.settings import load_settings
    from yeti.vault import PgIndex, PgProposals

    try:
        pool = await asyncpg.create_pool(load_settings().asyncpg_dsn, min_size=1, max_size=2)
    except (OSError, asyncpg.PostgresError, ValueError, SystemExit):  # or no .env
        pytest.skip("no development database")
    try:
        if not await pool.fetchval("SELECT to_regclass('proposals')"):
            pytest.skip("proposals is not migrated")
        await pool.execute("DELETE FROM notes")
        await pool.execute("DELETE FROM proposals")
        vault = Vault(root, PgIndex(pool), PgProposals(pool), FakeEmbedder())
        await vault.scan()
        assert (await vault.scan()).changed == []
        hits = await vault.search("boiler pressure bar")
        assert hits[0].path == "Home/Boiler.md" and any(h.linked for h in hits)
        assert (await vault.tool_search("lump shoulder GP")).private
        (root / "Home" / "Wifi.md").unlink()
        assert (await vault.scan()).removed == ["Home/Wifi.md"]
        row, _ = await vault.propose("People/Mum.md", "# Mum\nLikes tulips.", "changed her mind")
        assert (await vault.proposals.open())[0]["id"] == row["id"]
        await vault.decide(row["id"], False)
        again, said = await vault.propose("People/Mum.md", "# Mum\nLikes tulips.", "again")
        assert again is None and "rejected" in said
        assert [r["id"] for r in await vault.proposals.recent(5)] == [row["id"]]
    finally:
        await pool.execute("DELETE FROM notes")
        await pool.execute("DELETE FROM proposals")
        await pool.close()
