"""Household notes: personal (author only, Arnav included) and shared (everyone). Not for guests.

Two walls. Postgres row-level security is the real one (`db.as_user` sets `yeti.user_id` and the
policy hides other people's personal rows, the table owner too). `Notes` also filters by author in
code, so a store without RLS (the in-memory one) behaves the same. A personal note is `private`
data: reading one moves the turn to `yeti-private`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from yeti.auth import User
from yeti.connectors.base import NeedsApproval, ToolResult
from yeti.db import as_user
from yeti.embed import Embedder, to_vector
from yeti.textsearch import MAX_DISTANCE, chunk_text, merge_ranks, words

SCOPES = ("personal", "shared")
NO_NOTES = "Notes are for people in the house. I can't keep notes for a guest."
NONE_FOUND = "I found no notes on that."


class NotAllowed(Exception):
    """A guest, or a note that is not the caller's to change."""


class NoteStore(Protocol):
    async def insert(self, user_id: UUID, note: dict, chunks: list) -> None: ...
    async def replace(self, user_id: UUID, note: dict, chunks: list | None) -> bool: ...
    async def delete_shared(self, user_id: UUID, note_id: UUID, at: datetime) -> bool: ...
    async def visible(self, user_id: UUID) -> list[dict]: ...
    async def get(self, user_id: UUID, note_id: UUID) -> dict | None: ...
    async def keyword(self, user_id: UUID, query: str, limit: int) -> list[dict]: ...
    async def nearest(self, user_id: UUID, vector: list[float], limit: int) -> list[dict]: ...
    async def delete_personal_of(self, user_id: UUID) -> None: ...


@dataclass(frozen=True)
class Hit:
    note: dict
    snippet: str


def _check(user: User) -> UUID:
    if user.id is None or user.role == "guest":
        raise NotAllowed(NO_NOTES)
    return user.id


class Notes:
    def __init__(self, store: NoteStore, embedder: Embedder):
        self.store, self.embedder = store, embedder

    async def _chunks(self, body: str) -> list[tuple[str, list[float] | None]]:
        texts = chunk_text(body) or [body]
        vectors = await self.embedder.embed(texts)
        return [(t, vectors[i] if vectors else None) for i, t in enumerate(texts)]

    async def add(self, user: User, body: str, title: str | None = None, scope: str = "personal"):
        uid = _check(user)
        if scope not in SCOPES or not body.strip():
            raise ValueError("A note needs text and a scope of personal or shared.")
        now = datetime.now(UTC)
        note = dict(
            id=uuid4(), author_id=uid, scope=scope, title=title, body=body,
            created_at=now, updated_at=now, deleted_at=None,
        )  # fmt: skip
        await self.store.insert(uid, note, await self._chunks(body))
        return note

    async def edit(
        self, user: User, note_id: UUID, *, title=None, body=None, scope=None, deleted=False
    ) -> dict | None:
        """Only the author edits, shared notes included. None when it is not theirs or not there."""
        uid = _check(user)
        note = await self.store.get(uid, note_id)
        if note is None or note["author_id"] != uid or note["deleted_at"]:
            return None
        if scope is not None and scope not in SCOPES:
            raise ValueError("Scope is personal or shared.")
        note = dict(
            note,
            title=note["title"] if title is None else title or None,  # "" removes it
            body=note["body"] if body is None else body,
            scope=scope or note["scope"],
            updated_at=datetime.now(UTC),
            deleted_at=datetime.now(UTC) if deleted else None,
        )
        chunks = await self._chunks(note["body"]) if (body is not None or scope) else None
        return note if await self.store.replace(uid, note, chunks) else None

    async def delete_shared(self, user: User, note_id: UUID) -> bool:
        """Arnav or a `shared_notes` grantee deleting a shared note they did not write. The route
        decides who may; a personal note is never reachable here."""
        uid = _check(user)
        note = await self.read(user, note_id)
        if note is None or note["scope"] != "shared":
            return False
        return await self.store.delete_shared(uid, note_id, datetime.now(UTC))

    async def read(self, user: User, note_id: UUID) -> dict | None:
        """One note: a personal one only for its author, a shared one for the household."""
        uid = _check(user)
        note = await self.store.get(uid, note_id)
        if note is None or note["deleted_at"]:
            return None
        return note if note["scope"] == "shared" or note["author_id"] == uid else None

    async def visible_to(self, user: User, scope: str | None = None) -> list[dict]:
        uid = _check(user)
        notes = [n for n in await self.store.visible(uid) if scope in (None, n["scope"])]
        return [n for n in notes if n["scope"] == "shared" or n["author_id"] == uid]

    async def search(self, user: User, query: str, limit: int = 5) -> list[Hit]:
        uid = _check(user)
        by_keyword = await self.store.keyword(uid, query, 20)
        vectors = await self.embedder.embed([query])
        by_vector = await self.store.nearest(uid, vectors[0], 20) if vectors else []
        rows = {r["note_id"]: r for r in by_keyword + by_vector}
        best = merge_ranks(
            [r["note_id"] for r in by_keyword], [r["note_id"] for r in by_vector], limit=limit
        )
        hits = [Hit(rows[i]["note"], rows[i]["text"]) for i in best]
        # the second wall: even if a store forgot to filter, another person's note stops here
        return [h for h in hits if h.note["scope"] == "shared" or h.note["author_id"] == uid]

    # --- the tools ------------------------------------------------------------------------
    async def tool_add(self, user: User, body: str, title: str | None, scope: str) -> ToolResult:
        try:
            note = await self.add(user, body, title, scope)
        except (NotAllowed, ValueError) as exc:
            return ToolResult(str(exc), False)
        where = "for the house" if note["scope"] == "shared" else "just for you"
        return ToolResult(f"Saved the note {where}.", False)

    async def tool_search(self, user: User, query: str) -> ToolResult:
        try:
            hits = await self.search(user, query)
        except NotAllowed as exc:
            return ToolResult(str(exc), False)
        return self._show(hits)

    async def tool_list_shared(self, user: User) -> ToolResult:
        try:
            notes = await self.visible_to(user, "shared")
        except NotAllowed as exc:
            return ToolResult(str(exc), False)
        if not notes:
            return ToolResult("There are no shared notes yet.", False)
        return ToolResult("\n".join(f"- {n['title'] or n['body'][:60]}" for n in notes), False)

    async def tool_delete(self, user: User, note_id_or_title: str) -> ToolResult:
        uid = _check(user)
        notes = [n for n in await self.visible_to(user, "personal") if n["author_id"] == uid]
        target = None
        try:
            nid = UUID(note_id_or_title)
            target = next((n for n in notes if n["id"] == nid), None)
        except ValueError:
            pass
        if target is None:
            wanted = note_id_or_title.lower()
            target = next(
                (
                    n
                    for n in notes
                    if wanted in (n["title"] or "").lower() or wanted in n["body"].lower()
                ),
                None,
            )
        if target is None:
            return ToolResult("I couldn't find that personal note.", False)
        title = target["title"] or target["body"][:40]
        raise NeedsApproval(
            f"Delete personal note: {title}",
            {
                "server": "notes",
                "tool": "DeleteNote",
                "input": {"user_id": str(uid), "note_id": str(target["id"])},
            },
            own=True,
        )

    async def delete_approved(self, user_id: UUID, note_id: UUID) -> ToolResult:
        note = await self.store.get(user_id, note_id)
        if note and note["author_id"] == user_id:
            await self.store.replace(
                user_id,
                dict(note, deleted_at=datetime.now(UTC), updated_at=datetime.now(UTC)),
                None,
            )
        return ToolResult("Deleted your note.", False)

    @staticmethod
    def _show(hits: list[Hit]) -> ToolResult:
        if not hits:
            return ToolResult(NONE_FOUND, False)
        text = "\n\n".join(
            f"[{h.note['scope']}] {h.note['title'] or 'Untitled'}\n{h.snippet}" for h in hits
        )
        private = any(h.note["scope"] == "personal" for h in hits)
        return ToolResult(
            text, False, private=private, logged="(notes, not logged)" if private else None
        )


class PgNotes:
    def __init__(self, pool):
        self._pool = pool

    async def insert(self, user_id, note, chunks):
        async with as_user(self._pool, user_id) as conn:
            await conn.execute(
                "INSERT INTO household_notes (id, author_id, scope, title, body)"
                " VALUES ($1, $2, $3, $4, $5)",
                note["id"], note["author_id"], note["scope"], note["title"], note["body"],
            )  # fmt: skip
            await self._write_chunks(conn, note, chunks)

    @staticmethod
    async def _write_chunks(conn, note, chunks):
        await conn.execute("DELETE FROM household_note_chunks WHERE note_id = $1", note["id"])
        for text, vec in chunks:
            await conn.execute(
                "INSERT INTO household_note_chunks"
                " (id, note_id, author_id, scope, content, embedding)"
                " VALUES ($1, $2, $3, $4, $5, $6::vector)",
                uuid4(), note["id"], note["author_id"], note["scope"], text,
                to_vector(vec) if vec else None,
            )  # fmt: skip

    async def replace(self, user_id, note, chunks):
        async with as_user(self._pool, user_id) as conn:
            done = await conn.execute(
                "UPDATE household_notes SET title = $3, body = $4, scope = $5, updated_at = $6,"
                " deleted_at = $7 WHERE id = $1 AND author_id = $2",
                note["id"], user_id, note["title"], note["body"], note["scope"],
                note["updated_at"], note["deleted_at"],
            )  # fmt: skip
            if done != "UPDATE 1":
                return False
            if note["deleted_at"]:
                await conn.execute(
                    "DELETE FROM household_note_chunks WHERE note_id = $1", note["id"]
                )
            elif chunks is not None:
                await self._write_chunks(conn, note, chunks)
            return True

    async def delete_shared(self, user_id, note_id, at):
        async with as_user(self._pool, user_id) as conn:
            done = await conn.execute(
                "UPDATE household_notes SET deleted_at = $2, updated_at = $2"
                " WHERE id = $1 AND scope = 'shared' AND deleted_at IS NULL",
                note_id, at,
            )  # fmt: skip
            if done != "UPDATE 1":
                return False
            await conn.execute("DELETE FROM household_note_chunks WHERE note_id = $1", note_id)
            return True

    async def delete_personal_of(self, user_id):
        """Their personal notes and chunks. Shared notes stay: they are the house's."""
        async with as_user(self._pool, user_id) as conn:
            await conn.execute(
                "DELETE FROM household_notes WHERE author_id = $1 AND scope = 'personal'", user_id
            )

    async def visible(self, user_id):
        async with as_user(self._pool, user_id) as conn:
            rows = await conn.fetch(
                "SELECT * FROM household_notes WHERE deleted_at IS NULL ORDER BY updated_at DESC"
            )
        return [dict(r) for r in rows]

    async def get(self, user_id, note_id):
        async with as_user(self._pool, user_id) as conn:
            row = await conn.fetchrow("SELECT * FROM household_notes WHERE id = $1", note_id)
        return dict(row) if row else None

    async def keyword(self, user_id, query, limit):
        async with as_user(self._pool, user_id) as conn:
            rows = await conn.fetch(
                "SELECT n.*, c.content AS text FROM household_note_chunks c"
                " JOIN household_notes n ON n.id = c.note_id"
                " WHERE n.deleted_at IS NULL AND c.tsv @@ plainto_tsquery('english', $1)"
                " ORDER BY ts_rank(c.tsv, plainto_tsquery('english', $1)) DESC LIMIT $2",
                query, limit,
            )  # fmt: skip
        return [self._hit(r) for r in rows]

    async def nearest(self, user_id, vector, limit):
        async with as_user(self._pool, user_id) as conn:
            rows = await conn.fetch(
                "SELECT n.*, c.content AS text FROM household_note_chunks c"
                " JOIN household_notes n ON n.id = c.note_id"
                " WHERE n.deleted_at IS NULL AND c.embedding IS NOT NULL"
                " AND c.embedding <=> $1::vector < $3"
                " ORDER BY c.embedding <=> $1::vector LIMIT $2",
                to_vector(vector), limit, MAX_DISTANCE,
            )  # fmt: skip
        return [self._hit(r) for r in rows]

    @staticmethod
    def _hit(row) -> dict:
        note = {k: v for k, v in dict(row).items() if k != "text"}
        return dict(note_id=note["id"], note=note, text=row["text"])


class MemoryNotes:
    """`PgNotes` in memory, for tests and the eval world. It does not hide anything itself: the
    wall under test is the one in `Notes`. `RlsMemoryNotes` below is the strict version."""

    def __init__(self):
        self.notes: dict[UUID, dict] = {}
        self.chunks: dict[UUID, list[tuple[str, list[float] | None]]] = {}

    async def insert(self, user_id, note, chunks):
        self.notes[note["id"]], self.chunks[note["id"]] = note, chunks

    async def replace(self, user_id, note, chunks):
        if self.notes.get(note["id"], {}).get("author_id") != user_id:
            return False
        self.notes[note["id"]] = note
        if note["deleted_at"]:
            self.chunks.pop(note["id"], None)
        elif chunks is not None:
            self.chunks[note["id"]] = chunks
        return True

    async def delete_shared(self, user_id, note_id, at):
        note = self.notes.get(note_id)
        if note is None or note["scope"] != "shared" or note["deleted_at"]:
            return False
        self.notes[note_id] = dict(note, deleted_at=at, updated_at=at)
        self.chunks.pop(note_id, None)
        return True

    async def delete_personal_of(self, user_id):
        gone = [
            i
            for i, n in self.notes.items()
            if n["author_id"] == user_id and n["scope"] == "personal"
        ]
        for i in gone:
            self.notes.pop(i)
            self.chunks.pop(i, None)

    def _seen(self, user_id):
        return [
            n for n in self.notes.values()
            if not n["deleted_at"] and (n["scope"] == "shared" or n["author_id"] == user_id)
        ]  # fmt: skip

    async def visible(self, user_id):
        return sorted(self._seen(user_id), key=lambda n: n["updated_at"], reverse=True)

    async def get(self, user_id, note_id):
        return next((n for n in self._seen(user_id) if n["id"] == note_id), None)

    async def keyword(self, user_id, query, limit):
        wanted = words(query)
        rows = []
        for n in self._seen(user_id):
            for text, _ in self.chunks.get(n["id"], []):
                if wanted & words(text):
                    rows.append(
                        (len(wanted & words(text)), dict(note_id=n["id"], note=n, text=text))
                    )
        return [r for _, r in sorted(rows, key=lambda x: -x[0])][:limit]

    async def nearest(self, user_id, vector, limit):
        rows = []
        for n in self._seen(user_id):
            for text, vec in self.chunks.get(n["id"], []):
                if vec:
                    score = sum(a * b for a, b in zip(vec, vector, strict=True))
                    if 1 - score < MAX_DISTANCE:
                        rows.append((score, dict(note_id=n["id"], note=n, text=text)))
        return [r for _, r in sorted(rows, key=lambda x: -x[0])][:limit]
