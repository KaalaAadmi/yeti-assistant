"""Arnav's memories are also notes in the vault, in `YETI/Memory/`, and the vault is the record.

Retaining a fact for him writes (or updates) a note and remembers which Hindsight document it
matches (`memory_notes`). When the indexer then sees that note edited, the document is replaced with
the new text. When it sees the note gone, or empty, the document is forgotten. The sync talks to
the memory backend directly, so it never writes the note back and cannot loop.
"""

import re
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from yeti.memory import LIST_LIMIT, Memory, bank_of, tag_of
from yeti.vault import Scan, Vault, split

FOLDER = "YETI/Memory/"


class LinkStore(Protocol):
    async def path_of(self, document_id: str) -> str | None: ...
    async def doc_of(self, path: str) -> str | None: ...
    async def set(self, path: str, document_id: str) -> None: ...
    async def unset(self, path: str) -> None: ...


def slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower())[:6]) or "memory"


class VaultMemory:
    """Implements `memory.VaultLink` for the owner, and applies the vault's edits back."""

    def __init__(self, vault: Vault, store: LinkStore, memory: Memory, owner_id: UUID):
        self.vault, self.store, self.memory, self.owner_id = vault, store, memory, owner_id

    async def retained(self, document_id: str, text: str, tag: str) -> None:
        path = await self.store.path_of(document_id) or f"{FOLDER}{slug(text)}-{document_id[:8]}.md"
        note = (
            f"---\ntype: memory\nsource: yeti\ntag: {tag}\n"
            f"updated: {datetime.now(UTC):%Y-%m-%d}\n---\n{text}\n"
        )
        if await self.vault.write_memory(path, note) is None:
            await self.store.set(path, document_id)

    async def forgot(self, document_id: str) -> None:
        if path := await self.store.path_of(document_id):
            await self.vault.remove_memory(path)
            await self.store.unset(path)

    async def sync(self, scan: Scan) -> None:
        """The vault wins: apply what the indexer just saw."""
        bank = bank_of(self.owner_id)
        for path in scan.removed:
            if path.startswith(FOLDER) and (doc := await self.store.doc_of(path)):
                await self.memory.backend.forget(bank, doc)
                await self.store.unset(path)
        for path in scan.changed:
            doc = await self.store.doc_of(path) if path.startswith(FOLDER) else None
            got = await self.vault.read(path) if doc else None
            if not got:
                continue
            front, body = split(got[0])
            if body.strip():  # a note whose tag was removed or mangled is `private`
                old = next((f for f in await self.memory.backend.facts(bank, LIST_LIMIT)
                            if f.id == doc), None)  # fmt: skip
                await self.memory.backend.retain(
                    bank,
                    doc,
                    body.strip(),
                    tag_of(front.get("tag")),
                    old.source if old else None,
                    old.source_at if old else None,
                )
            else:  # emptied: the person meant "forget this"
                await self.memory.backend.forget(bank, doc)
                await self.vault.remove_memory(path)
                await self.store.unset(path)


class PgLinks:
    def __init__(self, pool):
        self._pool = pool

    async def path_of(self, document_id):
        return await self._pool.fetchval(
            "SELECT path FROM memory_notes WHERE document_id = $1", UUID(document_id)
        )

    async def doc_of(self, path):
        doc = await self._pool.fetchval(
            "SELECT document_id FROM memory_notes WHERE path = $1", path
        )
        return str(doc) if doc else None

    async def set(self, path, document_id):
        await self._pool.execute(
            "INSERT INTO memory_notes (path, document_id) VALUES ($1, $2)"
            " ON CONFLICT (path) DO UPDATE SET document_id = EXCLUDED.document_id",
            path, UUID(document_id),
        )  # fmt: skip

    async def unset(self, path):
        await self._pool.execute("DELETE FROM memory_notes WHERE path = $1", path)


class MemoryLinks:
    def __init__(self):
        self.rows: dict[str, str] = {}

    async def path_of(self, document_id):
        return next((p for p, d in self.rows.items() if d == document_id), None)

    async def doc_of(self, path):
        return self.rows.get(path)

    async def set(self, path, document_id):
        self.rows[path] = document_id

    async def unset(self, path):
        self.rows.pop(path, None)
