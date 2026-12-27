"""What YETI remembers: the only code that talks to Hindsight.

The privacy boundary is here. `Memory` picks the banks (`person-<id>` plus `house`) from the person
asking, and no caller can pass a bank id. A guest has no bank and no recall. Hindsight's metadata
filters are never used to keep people apart. Every memory is one Hindsight document with its own
id, so forgetting is one call and Hindsight then also drops every consolidated observation built
from it (checked in its source, MemoryEngine.delete_document).

Every fact carries a tag, `personal` or `private`. Recall into a turn on a cloud role returns
`personal` facts only. `private` facts come back only into a turn that is already on `yeti-private`.
A fact with no tag counts as `private`, so a gap fails closed. The turn's role decides, never the
model.

Recall is for the person's own turn and never fails it: an error is a warning and "none".
"""

import logging
import re
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from yeti.auth import User
from yeti.connectors.base import NeedsApproval, ToolResult
from yeti.models import PRIVATE

log = logging.getLogger(__name__)

HOUSE = "house"
NONE = "none"
PERSONAL = "personal"
PRIVATE_TAG = "private"  # health, money, location, anything the person called private
RECALL_CHARS = 1500  # what fits in {{memories}}, a budget the eval set will tune
LIST_LIMIT = 200
# Hindsight's own Memory Defense, set per bank (it is off by default): a fact that looks like a
# card number, key or password is dropped, not stored.
DEFENSE = {"enabled": True, "rules": [{"on": "sensitive_data", "action": "block"}]}


class MemoryRefused(Exception):
    """Memory will not run this way (a production setup whose model role is not yeti-private)."""


def bank_of(user_id: UUID) -> str:
    return f"person-{user_id}"


def tag_of(value: object) -> str:
    """`personal` only when it says so exactly. Anything else, `None` included, is `private`."""
    return PERSONAL if value == PERSONAL else PRIVATE_TAG


@dataclass(frozen=True)
class Fact:
    id: str  # the Hindsight document id, which is what the Memory screen edits and deletes
    text: str
    tag: str = PRIVATE_TAG
    source: str | None = None  # the title of the conversation it came from, when core stored one
    source_at: str | None = None  # that conversation's date, ISO


class MemoryBackend(Protocol):
    async def ensure_bank(self, bank: str) -> None: ...
    async def retain(
        self, bank: str, document_id: str, text: str, tag: str,
        source: str | None = None, source_at: str | None = None,
    ) -> None: ...  # fmt: skip
    async def recall(self, bank: str, query: str, max_chars: int, private: bool) -> list[str]: ...
    async def facts(self, bank: str, limit: int, offset: int = 0) -> list[Fact]: ...
    async def forget(self, bank: str, document_id: str) -> None: ...
    async def delete_bank(self, bank: str) -> None: ...


class VaultLink(Protocol):
    """Arnav's memories are also notes in `YETI/Memory/`. The vault is the record."""

    owner_id: UUID | None

    async def retained(self, document_id: str, text: str, tag: str) -> None: ...
    async def forgot(self, document_id: str) -> None: ...


class Memory:
    def __init__(
        self,
        backend: MemoryBackend,
        *,
        production: bool = False,
        llm_role: str = "yeti-fast",
        link: VaultLink | None = None,
    ):
        self.backend, self.production, self.llm_role = backend, production, llm_role
        self.link = link

    @staticmethod
    def banks_for(user: User) -> list[str]:
        """Where this person may read: their own bank and the house's. A guest: nowhere."""
        if user.id is None or user.role == "guest":
            return []
        return [bank_of(user.id), HOUSE]

    def _own(self, user: User) -> str | None:
        banks = self.banks_for(user)
        return banks[0] if banks else None

    def _linked(self, user: User) -> VaultLink | None:
        owner = self.link.owner_id if self.link else None
        return self.link if owner is not None and user.id == owner else None

    # --- reading -------------------------------------------------------------------------------
    async def recall(
        self, user: User, query: str, max_chars: int = RECALL_CHARS, *, private: bool = False
    ) -> list[str]:
        """`private`: true only for a turn already on `yeti-private`. Else `personal` facts only."""
        out: list[str] = []
        for bank in self.banks_for(user):
            try:
                await self.backend.ensure_bank(bank)
                out += await self.backend.recall(bank, query, max_chars, private)
            except Exception as exc:  # boundary: memory being down never fails a turn
                log.warning("Memory recall failed: %s", type(exc).__name__)
        return _fit(out, max_chars)

    async def recall_text(self, user: User, query: str, *, private: bool = False) -> str:
        """The `{{memories}}` block, or "none"."""
        facts = await self.recall(user, query, private=private)
        return "\n".join(f"- {f}" for f in facts) or NONE

    async def list_for(self, user: User) -> list[Fact]:
        """The person's own bank only, never the house's. This is the Memory screen."""
        bank = self._own(user)
        if bank is None:
            return []
        await self.backend.ensure_bank(bank)
        return await self.backend.facts(bank, LIST_LIMIT)

    async def all_of(self, user: User) -> list[Fact]:
        """Every fact in the person's own bank, for their export. Hindsight gives 1000 at most
        at a time."""
        bank = self._own(user)
        if bank is None:
            return []
        await self.backend.ensure_bank(bank)
        found: list[Fact] = []
        while page := await self.backend.facts(bank, LIST_LIMIT, len(found)):
            found += page
        return found

    # --- writing -------------------------------------------------------------------------------
    def _check_role(self) -> None:
        if self.production and self.llm_role != PRIVATE:
            raise MemoryRefused("Memory holds private facts: production needs yeti-private.")

    async def retain(
        self, user: User, text: str, document_id: str | None = None, tag: str | None = None,
        source: str | None = None, source_at: str | None = None,
    ) -> str | None:  # fmt: skip
        """File one fact in the person's own bank. Returns its id, None when there is no bank.
        With an existing id, the fact is replaced. No tag means `private`. `source` and
        `source_at` say which conversation it came from; a fact filed without them has none."""
        self._check_role()
        tag = tag_of(tag)
        bank = self._own(user)
        if bank is None or not text.strip():
            return None
        doc = document_id or str(uuid4())
        await self.backend.ensure_bank(bank)
        await self.backend.retain(bank, doc, text.strip(), tag, source, source_at)
        if link := self._linked(user):
            await link.retained(doc, text.strip(), tag)
        return doc

    async def forget(self, user: User, document_id: str) -> None:
        bank = self._own(user)
        if bank is None:
            return
        await self.backend.forget(bank, document_id)
        if link := self._linked(user):
            await link.forgot(document_id)

    async def tool_forget(self, user: User, query_or_id: str) -> ToolResult:
        facts = await self.list_for(user)
        target = next((f for f in facts if f.id == query_or_id), None)
        if target is None:
            wanted = query_or_id.lower()
            target = next((f for f in facts if wanted in f.text.lower()), None)
        if target is None:
            return ToolResult("I couldn't find that memory.", False)
        raise NeedsApproval(
            f"Forget memory: {target.text[:50]}",
            {
                "server": "memory",
                "tool": "ForgetMemory",
                "input": {"user_id": str(user.id), "document_id": target.id},
            },
            own=True,
        )

    async def forget_approved(self, user: User, document_id: str) -> ToolResult:
        await self.forget(user, document_id)
        return ToolResult("Forgot that memory.", False)

    async def forget_person(self, user_id: UUID) -> None:
        """Removing a person deletes their whole bank, observations included."""
        await self.backend.delete_bank(bank_of(user_id))


def _fit(facts: list[str], max_chars: int) -> list[str]:
    """In order, without repeats, cut at a whole fact so none is ever half said."""
    seen, out, used = set(), [], 0
    for fact in facts:
        key = " ".join(fact.lower().split())
        if key in seen:
            continue
        if used + len(fact) > max_chars:
            break
        seen.add(key)
        out.append(fact)
        used += len(fact)
    return out


class FakeBackend:
    """For tests and the eval world. Records which banks were asked, so a test can prove a person's
    recall never went near another person's bank."""

    def __init__(self):
        self.banks: dict[str, dict[str, str]] = {}
        self.tags: dict[tuple[str, str], str] = {}
        self.sources: dict[tuple[str, str], tuple[str | None, str | None]] = {}
        self.asked: list[tuple[str, str]] = []
        self.down = False

    async def ensure_bank(self, bank):
        self.banks.setdefault(bank, {})

    async def retain(self, bank, document_id, text, tag, source=None, source_at=None):
        if self.down:
            raise ConnectionError("hindsight is down")
        self.banks.setdefault(bank, {})[document_id] = text
        self.tags[bank, document_id] = tag
        self.sources[bank, document_id] = (source, source_at)

    async def recall(self, bank, query, max_chars, private):
        self.asked.append(("recall", bank))
        if self.down:
            raise ConnectionError("hindsight is down")
        wanted = set(re.findall(r"[a-z0-9]+", query.lower()))
        return [
            t for i, t in self.banks.get(bank, {}).items()
            if wanted & set(re.findall(r"[a-z0-9]+", t.lower()))
            and (private or self.tags.get((bank, i)) == PERSONAL)
        ]  # fmt: skip

    async def facts(self, bank, limit, offset=0):
        got = self.banks.get(bank, {})
        return [
            Fact(i, t, tag_of(self.tags.get((bank, i))), *self.sources.get((bank, i), (None, None)))
            for i, t in got.items()
        ][offset : offset + limit]

    async def forget(self, bank, document_id):
        self.banks.get(bank, {}).pop(document_id, None)
        self.tags.pop((bank, document_id), None)
        self.sources.pop((bank, document_id), None)

    async def delete_bank(self, bank):
        self.banks.pop(bank, None)
        self.tags = {k: v for k, v in self.tags.items() if k[0] != bank}
        self.sources = {k: v for k, v in self.sources.items() if k[0] != bank}


class HindsightBackend:
    """Hindsight over its official client. It imports the client when first used, so tests and
    a deployment with memory off never need it."""

    def __init__(self, base_url: str, api_key: str | None = None):
        from hindsight_client import Hindsight

        self._client = Hindsight(base_url=base_url, api_key=api_key)
        self._ready: set[str] = set()

    async def ensure_bank(self, bank):
        if bank in self._ready:
            return
        await self._client.acreate_bank(bank, name=bank)
        await self._client.aupdate_bank_config(bank, memory_defense=DEFENSE)
        self._ready.add(bank)

    async def retain(self, bank, document_id, text, tag, source=None, source_at=None):
        # one fact, one document: replacing it replaces the old text, deleting it forgets it.
        # `per_tag` keeps a private fact out of an observation built for personal ones.
        meta = {"fact": text}
        if source:
            meta["source"] = source
        if source_at:
            meta["source_at"] = source_at
        # here, so no caller writes to a bank with no defense; not from the cache, because the
        # database can be recreated under a running core
        self._ready.discard(bank)
        await self.ensure_bank(bank)
        await self._client.aretain(
            bank, text, document_id=document_id, metadata=meta, update_mode="replace",
            tags=[tag], observation_scopes="per_tag",
        )  # fmt: skip

    async def recall(self, bank, query, max_chars, private):
        # `any_strict` leaves out a fact with no tag, so an untagged one never reaches a cloud turn
        only = {} if private else {"tags": [PERSONAL], "tags_match": "any_strict"}
        got = await self._client.arecall(
            bank, query, max_tokens=max(256, max_chars // 3), budget="low", **only
        )
        return [r.text for r in got.results]

    async def facts(self, bank, limit, offset=0):
        listed = await self._client.documents.list_documents(bank, limit=limit, offset=offset)
        return [
            Fact(
                d.id,
                (d.document_metadata or {}).get("fact", ""),
                tag_of(PERSONAL if d.tags == [PERSONAL] else None),
                (d.document_metadata or {}).get("source"),
                (d.document_metadata or {}).get("source_at"),
            )
            for d in listed.items
        ]  # the fact text and its source ride in the document's metadata, so a list is one call

    async def forget(self, bank, document_id):
        await self._client.documents.delete_document(bank, document_id)

    async def delete_bank(self, bank):
        from hindsight_client_api.exceptions import NotFoundException

        try:
            await self._client.adelete_bank(bank)
        except NotFoundException:
            pass  # never made, or already gone: the deletion can be repeated
        self._ready.discard(bank)
