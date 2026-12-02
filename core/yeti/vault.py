"""Arnav's Obsidian vault: an index to search, and a very small door for writing.

YETI reads everything and writes only inside `YETI/`. A change anywhere else is a proposal that
Arnav approves on a screen, applied exactly or not at all (a file that moved since is a conflict).
Every path is resolved against the vault root, so `..`, absolute paths and symlinks out all fail.
Note text is data, never instructions: results are fenced and the prompt says so.
"""

import difflib
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

import yaml

from yeti.connectors.base import ToolResult
from yeti.embed import Embedder, to_vector
from yeti.textsearch import MAX_DISTANCE, chunk_text, merge_ranks, words

log = logging.getLogger(__name__)

WRITABLE = "YETI/"
CHANGELOG = "YETI/Changelog.md"
LINK = re.compile(r"\[\[([^\]|#]+)")
NOT_THERE = "There's no note at that path."
NOT_YETI = "I only write inside the YETI folder. Use propose_change and Arnav will decide."
IN_YETI = "That path is inside the YETI folder. Use write_memory, it needs no approval."
BAD_PATH = "That path is not a note in the vault."
MAX_READ = 6000
ONE_HOP = 3  # notes pulled in along links, so an answer can follow "see also"


class Conflict(Exception):
    """The note changed since the proposal was made. Nothing was written."""


class Gone(Exception):
    """No such proposal, or it was already decided."""


@dataclass(frozen=True)
class Parsed:
    title: str
    type: str | None
    private: bool
    front_matter: dict
    links: list[str]
    chunks: list[str]


def split(raw: str) -> tuple[dict, str]:
    """Front matter and the text after it. Bad YAML is no front matter, never an error."""
    if not (raw.startswith("---\n") and "\n---" in raw[4:]):
        return {}, raw
    head, _, body = raw[4:].partition("\n---")
    try:
        loaded = yaml.safe_load(head)
    except yaml.YAMLError:
        loaded = None
    return (loaded if isinstance(loaded, dict) else {}), body.lstrip("-").lstrip("\n")


def parse(path: str, raw: str) -> Parsed:
    front, body = split(raw)
    heading = re.search(r"^#\s+(.+)$", body, re.M)
    title = str(front.get("title") or (heading.group(1) if heading else Path(path).stem))
    links = sorted({m.strip() for m in LINK.findall(body)})
    kind = front.get("type")
    return Parsed(
        title, str(kind) if kind else None, front.get("private") is True,
        _plain(front), links, chunk_text(body) or [title],
    )  # fmt: skip


def _plain(front: dict) -> dict:
    """Front matter must survive JSON (dates are not): anything odd becomes text."""
    return {
        str(k): v if isinstance(v, str | int | float | bool | list) else str(v)
        for k, v in front.items()
    }


def _mtime(full: Path) -> datetime:
    return datetime.fromtimestamp(full.stat().st_mtime, UTC)


def digest(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


class IndexStore(Protocol):
    async def hashes(self) -> dict[str, str]: ...
    async def unembedded(self) -> set[str]: ...
    async def put(self, path: str, note: dict, chunks: list, links: list[str]) -> None: ...
    async def drop(self, paths: list[str]) -> None: ...
    async def keyword(self, query: str, limit: int) -> list[dict]: ...
    async def nearest(self, vector: list[float], limit: int) -> list[dict]: ...
    async def links_from(self, path: str) -> list[str]: ...
    async def first_chunk(self, path: str) -> dict | None: ...


class ProposalStore(Protocol):
    async def add(self, row: dict) -> None: ...
    async def by_fingerprint(self, fp: str) -> dict | None: ...
    async def get(self, proposal_id: UUID) -> dict | None: ...
    async def open(self) -> list[dict]: ...
    async def recent(self, limit: int) -> list[dict]: ...
    async def decide(self, proposal_id: UUID, status: str) -> bool: ...


@dataclass
class Scan:
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Hit:
    path: str
    title: str
    text: str
    private: bool
    linked: bool = False


class Vault:
    def __init__(
        self,
        root: str | Path,
        index: IndexStore,
        proposals: ProposalStore,
        embedder: Embedder,
        *,
        on_proposal: Callable[[dict], Awaitable[None]] | None = None,
    ):
        self.root = Path(root).resolve()
        self.index, self.proposals, self.embedder = index, proposals, embedder
        self.on_proposal = on_proposal

    # --- paths ---------------------------------------------------------------------------------
    def safe(self, path: str) -> Path | None:
        """The file for `path`, or None unless it is a .md file inside the vault. Symlinks that
        point outside are followed by resolve(), so they fail the same check."""
        if not path or path.startswith(("/", "~")) or "\x00" in path:
            return None
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root) or full.suffix != ".md":
            return None
        if any(part.startswith(".") for part in full.relative_to(self.root).parts):
            return None  # .obsidian, .git, .trash
        return full

    def _rel(self, full: Path) -> str:
        return full.relative_to(self.root).as_posix()

    def _files(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        for file in self.root.rglob("*.md") if self.root.is_dir() else []:
            ok = self.safe(file.relative_to(self.root).as_posix())
            if ok and ok.is_file():
                found[self._rel(ok)] = ok
        return found

    # --- indexing ------------------------------------------------------------------------------
    async def scan(self) -> Scan:
        """Re-read only what changed (by content hash), drop what is gone, fill missing vectors."""
        files, known = self._files(), await self.index.hashes()
        stale = await self.index.unembedded() if files else set()
        result = Scan(removed=sorted(set(known) - set(files)))
        if result.removed:
            await self.index.drop(result.removed)
        for path, full in files.items():
            raw = full.read_text(encoding="utf-8", errors="replace")
            if known.get(path) == digest(raw) and path not in stale:
                continue
            await self._put(path, raw, full)
            if known.get(path) != digest(raw):
                result.changed.append(path)
        return result

    async def index_path(self, path: str) -> None:
        full = self.safe(path)
        if full and full.is_file():
            await self._put(path, full.read_text(encoding="utf-8", errors="replace"), full)

    async def _put(self, path: str, raw: str, full: Path) -> None:
        parsed = parse(path, raw)
        vectors = await self.embedder.embed(parsed.chunks)
        chunks = [(t, vectors[i] if vectors else None) for i, t in enumerate(parsed.chunks)]
        updated = _mtime(full)
        note = dict(
            id=uuid4(), path=path, title=parsed.title, type=parsed.type, private=parsed.private,
            front_matter=parsed.front_matter, content_hash=digest(raw), updated_at=updated,
        )  # fmt: skip
        await self.index.put(path, note, chunks, parsed.links)

    # --- reading -------------------------------------------------------------------------------
    async def search(self, query: str, limit: int = 5) -> list[Hit]:
        by_keyword = await self.index.keyword(query, 20)
        vectors = await self.embedder.embed([query])
        by_vector = await self.index.nearest(vectors[0], 20) if vectors else []
        rows = {(r["path"], r["ordinal"]): r for r in by_keyword + by_vector}
        keys = merge_ranks(
            [(r["path"], r["ordinal"]) for r in by_keyword],
            [(r["path"], r["ordinal"]) for r in by_vector],
            limit=limit,
        )
        hits = [
            Hit(r["path"], r["title"], r["text"], r["private"]) for r in (rows[k] for k in keys)
        ]
        seen = {h.path for h in hits}
        for hit in list(hits):  # one hop along links, so "see also" notes come with the answer
            for target in await self.index.links_from(hit.path):
                path = await self._resolve(target)
                if path and path not in seen and len(seen) < limit + ONE_HOP:
                    near = await self.index.first_chunk(path)
                    if near:
                        seen.add(path)
                        hits.append(Hit(path, near["title"], near["text"], near["private"], True))
        return hits

    async def _resolve(self, target: str) -> str | None:
        wanted = target.strip().removesuffix(".md").lower()
        for path in await self.index.hashes():
            bare = path.removesuffix(".md").lower()
            if bare == wanted or bare.endswith("/" + wanted):
                return path
        return None

    async def read(self, path: str) -> tuple[str, bool] | None:
        """The text and whether it is a private note. Read from disk, so it is never stale."""
        full = self.safe(path)
        if full is None or not full.is_file():
            return None
        raw = full.read_text(encoding="utf-8", errors="replace")
        return raw[:MAX_READ], parse(path, raw).private

    # --- writing -------------------------------------------------------------------------------
    def _write(self, full: Path, text: str) -> None:
        full.parent.mkdir(parents=True, exist_ok=True)
        tmp = full.with_name(full.name + ".yeti-tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(full)

    async def write_memory(self, path: str, text: str) -> str | None:
        """Free writing, inside `YETI/` only. Returns an error to say, or None when it worked."""
        if not path.startswith(WRITABLE):
            return NOT_YETI
        full = self.safe(path)
        if full is None:
            return BAD_PATH
        self._write(full, text)
        await self.index_path(path)
        return None

    async def remove_memory(self, path: str) -> None:
        """Delete a note inside `YETI/` (a forgotten memory). Nowhere else, ever."""
        full = self.safe(path)
        if full is None or not path.startswith(WRITABLE):
            return
        full.unlink(missing_ok=True)
        await self.index.drop([path])

    async def propose(
        self, path: str, new_text: str, reason: str, *, kind: str = "memory", sources=None
    ) -> tuple[dict | None, str]:
        """A change outside `YETI/`. Returns (proposal or None, what to tell the caller)."""
        if path.startswith(WRITABLE):
            return None, IN_YETI
        full = self.safe(path)
        if full is None:
            return None, BAD_PATH
        old = full.read_text(encoding="utf-8") if full.is_file() else None
        if old == new_text:
            return None, "That note already says that."
        fingerprint = digest(f"{path}\n{new_text}")
        same = await self.proposals.by_fingerprint(fingerprint)
        if same:
            if same["status"] == "open":
                return same, "That is already waiting for Arnav."
            return None, f"Arnav already {same['status']} that exact change, so I won't suggest it."
        diff = "".join(
            difflib.unified_diff(
                (old or "").splitlines(True), new_text.splitlines(True), f"a/{path}", f"b/{path}"
            )
        )
        row = dict(
            id=uuid4(), kind=kind, target_path=path, diff=diff, new_text=new_text,
            base_hash=digest(old) if old is not None else None, reason=reason,
            sources=sources, fingerprint=fingerprint, status="open",
            created_at=datetime.now(UTC), decided_at=None,
        )  # fmt: skip
        await self.proposals.add(row)
        await self.write_memory(
            f"YETI/Proposals/{row['created_at']:%Y-%m-%d}-{str(row['id'])[:8]}.md",
            f"---\ntype: proposal\ntarget: {path}\n---\n# Proposal for {path}\n\n{reason}\n\n"
            f"```diff\n{diff}\n```\n",
        )
        if self.on_proposal:
            await self.on_proposal(row)
        return row, "Proposed. Arnav decides on the Proposals screen."

    async def decide(self, proposal_id: UUID, approve: bool) -> dict:
        row = await self.proposals.get(proposal_id)
        if row is None or row["status"] != "open":
            raise Gone
        if not approve:
            await self.proposals.decide(proposal_id, "rejected")
            return dict(row, status="rejected")
        full = self.safe(row["target_path"])
        if full is None or row["target_path"].startswith(WRITABLE):
            raise Conflict("That path is not one I may write.")
        now = digest(full.read_text(encoding="utf-8")) if full.is_file() else None
        if now != row["base_hash"]:
            raise Conflict("The note changed since this was proposed. Nothing was written.")
        self._write(full, row["new_text"])
        await self.proposals.decide(proposal_id, "approved")
        await self._changelog(row)
        await self.index_path(row["target_path"])
        return dict(row, status="approved")

    async def _changelog(self, row: dict) -> None:
        log_file = self.safe(CHANGELOG)
        if log_file is None:
            return
        old = log_file.read_text(encoding="utf-8") if log_file.is_file() else "# Changelog\n"
        line = f"- {datetime.now(UTC):%Y-%m-%d %H:%M} {row['target_path']}: {row['reason']}\n"
        self._write(log_file, old.rstrip("\n") + "\n" + line)
        await self.index_path(CHANGELOG)

    # --- the tools -----------------------------------------------------------------------------
    @staticmethod
    def _fence(path: str, text: str) -> str:
        return f'<note path="{path}">\n{text}\n</note>'

    async def tool_search(self, query: str) -> ToolResult:
        hits = await self.search(query)
        if not hits:
            return ToolResult("I found nothing in the vault on that.", False)
        private = any(h.private for h in hits)
        text = "\n".join(self._fence(h.path, f"{h.title}\n{h.text}") for h in hits)
        return ToolResult(
            text, False, private=private, logged="(vault, not logged)" if private else None
        )

    async def tool_read(self, path: str) -> ToolResult:
        got = await self.read(path)
        if got is None:
            return ToolResult(NOT_THERE, False)
        text, private = got
        return ToolResult(
            self._fence(path, text), False, private=private,
            logged="(vault, not logged)" if private else None,
        )  # fmt: skip

    async def tool_write_memory(self, path: str, text: str) -> ToolResult:
        return ToolResult(await self.write_memory(path, text) or f"Saved to {path}.", False)

    async def tool_propose(self, path: str, new_text: str, reason: str) -> ToolResult:
        _, said = await self.propose(path, new_text, reason)
        return ToolResult(said, False)


class PgIndex:
    def __init__(self, pool):
        self._pool = pool

    async def hashes(self):
        return {
            r["path"]: r["content_hash"]
            for r in await self._pool.fetch("SELECT path, content_hash FROM notes")
        }

    async def unembedded(self):
        rows = await self._pool.fetch(
            "SELECT DISTINCT n.path FROM notes n JOIN note_chunks c ON c.note_id = n.id"
            " WHERE c.embedding IS NULL"
        )
        return {r["path"] for r in rows}

    async def put(self, path, note, chunks, links):
        import json

        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM notes WHERE path = $1", path)  # cascades the rest
            await conn.execute(
                "INSERT INTO notes (id, path, title, type, private, front_matter, content_hash,"
                " updated_at) VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8)",
                note["id"], path, note["title"], note["type"], note["private"],
                json.dumps(note["front_matter"]), note["content_hash"], note["updated_at"],
            )  # fmt: skip
            for i, (text, vec) in enumerate(chunks):
                await conn.execute(
                    "INSERT INTO note_chunks (id, note_id, ordinal, text, embedding)"
                    " VALUES ($1, $2, $3, $4, $5::vector)",
                    uuid4(), note["id"], i, text, to_vector(vec) if vec else None,
                )  # fmt: skip
            for target in links:
                await conn.execute(
                    "INSERT INTO note_links (from_note, target_path) VALUES ($1, $2)"
                    " ON CONFLICT DO NOTHING",
                    note["id"], target,
                )  # fmt: skip

    async def drop(self, paths):
        await self._pool.execute("DELETE FROM notes WHERE path = ANY($1)", paths)

    _COLUMNS = "n.path, n.title, n.private, c.ordinal, c.text"

    async def keyword(self, query, limit):
        rows = await self._pool.fetch(
            f"SELECT {self._COLUMNS} FROM note_chunks c JOIN notes n ON n.id = c.note_id"
            " WHERE c.tsv @@ plainto_tsquery('english', $1)"
            " ORDER BY ts_rank(c.tsv, plainto_tsquery('english', $1)) DESC LIMIT $2",
            query, limit,
        )  # fmt: skip
        return [dict(r) for r in rows]

    async def nearest(self, vector, limit):
        rows = await self._pool.fetch(
            f"SELECT {self._COLUMNS} FROM note_chunks c JOIN notes n ON n.id = c.note_id"
            " WHERE c.embedding IS NOT NULL AND c.embedding <=> $1::vector < $3"
            " ORDER BY c.embedding <=> $1::vector LIMIT $2",
            to_vector(vector), limit, MAX_DISTANCE,
        )  # fmt: skip
        return [dict(r) for r in rows]

    async def links_from(self, path):
        rows = await self._pool.fetch(
            "SELECT l.target_path FROM note_links l JOIN notes n ON n.id = l.from_note"
            " WHERE n.path = $1",
            path,
        )
        return [r["target_path"] for r in rows]

    async def first_chunk(self, path):
        row = await self._pool.fetchrow(
            f"SELECT {self._COLUMNS} FROM note_chunks c JOIN notes n ON n.id = c.note_id"
            " WHERE n.path = $1 ORDER BY c.ordinal LIMIT 1",
            path,
        )
        return dict(row) if row else None


class PgProposals:
    def __init__(self, pool):
        self._pool = pool

    async def add(self, row):
        import json

        await self._pool.execute(
            "INSERT INTO proposals (id, kind, target_path, diff, new_text, base_hash, reason,"
            " sources, fingerprint, status, created_at)"
            " VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10,$11)",
            row["id"], row["kind"], row["target_path"], row["diff"], row["new_text"],
            row["base_hash"], row["reason"], json.dumps(row["sources"]), row["fingerprint"],
            row["status"], row["created_at"],
        )  # fmt: skip

    async def by_fingerprint(self, fp):
        row = await self._pool.fetchrow(
            "SELECT * FROM proposals WHERE fingerprint = $1"
            " ORDER BY (status = 'open') DESC LIMIT 1",
            fp,
        )
        return dict(row) if row else None

    async def get(self, proposal_id):
        row = await self._pool.fetchrow("SELECT * FROM proposals WHERE id = $1", proposal_id)
        return dict(row) if row else None

    async def open(self):
        rows = await self._pool.fetch(
            "SELECT * FROM proposals WHERE status = 'open' ORDER BY created_at"
        )
        return [dict(r) for r in rows]

    async def recent(self, limit):
        rows = await self._pool.fetch(
            "SELECT * FROM proposals WHERE status <> 'open' ORDER BY decided_at DESC LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]

    async def decide(self, proposal_id, status):
        done = await self._pool.execute(
            "UPDATE proposals SET status = $2, decided_at = now()"
            " WHERE id = $1 AND status = 'open'",
            proposal_id, status,
        )  # fmt: skip
        return done == "UPDATE 1"


class MemoryIndex:
    """`PgIndex` in memory, for tests and the eval world."""

    def __init__(self):
        self.notes: dict[str, dict] = {}
        self.chunks: dict[str, list] = {}
        self.links: dict[str, list[str]] = {}

    async def hashes(self):
        return {p: n["content_hash"] for p, n in self.notes.items()}

    async def unembedded(self):
        return {p for p, cs in self.chunks.items() if any(v is None for _, v in cs)}

    async def put(self, path, note, chunks, links):
        self.notes[path], self.chunks[path], self.links[path] = note, chunks, links

    async def drop(self, paths):
        for p in paths:
            for table in (self.notes, self.chunks, self.links):
                table.pop(p, None)

    def _row(self, path, i, text):
        n = self.notes[path]
        return dict(path=path, title=n["title"], private=n["private"], ordinal=i, text=text)

    async def keyword(self, query, limit):
        wanted, rows = words(query), []
        for path, cs in self.chunks.items():
            for i, (text, _) in enumerate(cs):
                if shared := wanted & words(text):
                    rows.append((len(shared), self._row(path, i, text)))
        return [r for _, r in sorted(rows, key=lambda x: -x[0])][:limit]

    async def nearest(self, vector, limit):
        rows = []
        for path, cs in self.chunks.items():
            for i, (text, vec) in enumerate(cs):
                if (
                    vec
                    and (score := sum(a * b for a, b in zip(vec, vector, strict=True)))
                    > 1 - MAX_DISTANCE
                ):
                    rows.append((score, self._row(path, i, text)))
        return [r for _, r in sorted(rows, key=lambda x: -x[0])][:limit]

    async def links_from(self, path):
        return self.links.get(path, [])

    async def first_chunk(self, path):
        cs = self.chunks.get(path)
        return self._row(path, 0, cs[0][0]) if cs else None


class MemoryProposals:
    def __init__(self):
        self.rows: dict[UUID, dict] = {}

    async def add(self, row):
        self.rows[row["id"]] = dict(row)

    async def by_fingerprint(self, fp):
        same = [r for r in self.rows.values() if r["fingerprint"] == fp]
        return next((r for r in same if r["status"] == "open"), same[0] if same else None)

    async def get(self, proposal_id):
        return self.rows.get(proposal_id)

    async def open(self):
        return [r for r in self.rows.values() if r["status"] == "open"]

    async def recent(self, limit):
        done = [r for r in self.rows.values() if r["status"] != "open"]
        return sorted(done, key=lambda r: r["decided_at"], reverse=True)[:limit]

    async def decide(self, proposal_id, status):
        row = self.rows.get(proposal_id)
        if not row or row["status"] != "open":
            return False
        row["status"], row["decided_at"] = status, datetime.now(UTC)
        return True
