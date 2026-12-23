"""Closing conversations: the `summarise` job.

An idle conversation is closed, summarised for the list, and its new facts are filed in the
person's own memory. This never runs during a turn. Voice closes after 5 minutes of silence, any
other channel after 6 hours (TRD). The TRD names Procrastinate for this. Core has no job runner
yet, so `workers.py` calls `run_once` from one asyncio loop (Q27).

Facts are filtered in code as well as in the prompt: a fact that names another person in the house
is dropped, and a health detail is kept only if the person said "remember". Each fact's document id
comes from the conversation and the text, so a retry replaces a fact and never doubles it.
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid5

from pydantic_ai import Agent

from yeti.auth import User
from yeti.memory import PERSONAL, PRIVATE_TAG, Memory
from yeti.models import FAST, PRIVATE
from yeti.prompts import Prompts, first_json

log = logging.getLogger(__name__)

VOICE_IDLE = timedelta(minutes=5)
TEXT_IDLE = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=10)  # a conversation whose summary failed waits before the next try
BATCH = 20
MAX_FACTS = 10
MAX_TRANSCRIPT = 6000
# ponytail: a word list, not a classifier. The prompt already says never keep these, this is the
# backstop for the "unless they said remember" rule.
# A body or a size: stays on the local role. Narrow on purpose (in development a false match means
# "I can't do that"), so it misses oblique wording.
BODY = re.compile(
    r"\b(?:my|your|his|her|their)\s+(?:waist|chest|hips?|inseam|collar|neck|weight|height|bmi|body)"
    r"\b(?!\s+of\b)"
    r"|\b(?:shoe|waist|chest|collar|ring|bra|dress|trouser|shirt)\s+size\b"
    r"|(?<!font )(?<!file )(?<!page )\bsize\s+(?:\d{1,2}|x{0,3}[sl]|small|medium|large|m)\b"
    r"|\bi(?:\s+am|'m|’m|\s+weigh|\s+measure)\s+(?:an?\s+)?\d+(?:\.\d+)?\s*"
    r"(?:kg|kilos?|lbs?|pounds|stone|cm|feet|foot|ft|inch(?:es)?\s+waist|waist)\b"
    r"|\bbody\s+(?:fat|type|shape)\b"
    r"|\b(?:jeans|trousers|chinos|shorts)\b[^.\n]{0,20}\bw\d{2}\b|\bw\d{2}\s*[/x]?\s*l\d{2}\b",
    re.I,
)
SENSITIVE = re.compile(
    r"\b(diagnos\w*|medicat\w*|prescri\w*|therap\w*|depress\w*|anxiety|cancer|pregnan\w*|"
    r"salary|debt|mortgage|religio\w*|politic\w*|sexual\w*|immigration)\b",
    re.I,
)


@dataclass(frozen=True)
class Idle:
    id: UUID
    user_id: UUID
    channel: str


class ClosingStore(Protocol):
    async def idle(self, voice_before: datetime, text_before: datetime) -> list[Idle]: ...
    async def turns(self, conversation_id: UUID) -> list[dict]: ...  # input, reply, data_class
    async def close(
        self, conversation_id: UUID, title: str | None, summary: str | None
    ) -> None: ...


HISTORY_TURNS = 10  # the chat window: a reply this close after a web read may carry page text


def transcript(turns: list[dict], name: str) -> str:
    """What the summariser reads. After a turn that read the web, YETI's replies are left out for as
    long as that turn is in the model's window: they may repeat a page, and a page is not the
    person. Facts come from what the person said."""
    lines = []
    last_web = None
    for i, t in enumerate(turns):
        if t.get("read_web"):
            last_web = i
        lines.append(f"{name}: {t['input_text']}")
        near_web = last_web is not None and i - last_web < HISTORY_TURNS
        if t.get("reply_text") and not near_web:
            lines.append(f"YETI: {t['reply_text']}")
    return "\n".join(lines)[-MAX_TRANSCRIPT:]


def keep(fact: str, *, others: list[str], said_remember: bool) -> bool:
    """False for a fact about someone else, or a sensitive one the person did not ask to keep."""
    if any(re.search(rf"\b{re.escape(n)}\b", fact, re.I) for n in others if n):
        return False
    return said_remember or not SENSITIVE.search(fact)


def tag_for(item: dict, fact: str) -> str:
    """The summariser's tag, but `private` whenever it is missing, odd or the fact looks sensitive.
    The word list is only a backstop that can make a fact more private, never less."""
    if item.get("tag") != PERSONAL or SENSITIVE.search(fact) or BODY.search(fact):
        return PRIVATE_TAG
    return PERSONAL


class Closer:
    def __init__(self, store: ClosingStore, users, memory: Memory | None, prompts: Prompts, models):
        """`models` is a function giving the current model source, or None while not set up."""
        self.store, self.users, self.memory = store, users, memory
        self.prompts, self.models = prompts, models
        self._wait: dict[UUID, datetime] = {}

    async def run_once(self, now: datetime) -> int:
        """Closes what is idle. Returns how many were closed. Never raises."""
        models = self.models()
        if models is None:
            return 0
        done = 0
        for conv in await self.store.idle(now - VOICE_IDLE, now - TEXT_IDLE):
            if self._wait.get(conv.id, now) > now:
                continue
            try:
                await self._close(conv, models, now)
                done += 1
            except Exception as exc:  # boundary: one bad conversation never stops the others
                log.warning("Closing a conversation failed, will retry: %s", type(exc).__name__)
                self._wait[conv.id] = now + RETRY_AFTER
        return done

    async def _close(self, conv: Idle, models, now: datetime) -> None:
        user = await self.users.by_id(conv.user_id)
        turns = await self.store.turns(conv.id)
        if user is None or user.role == "guest" or not turns:
            await self.store.close(conv.id, None, None)
            return
        private = any(t["data_class"] == "private" for t in turns)
        role = PRIVATE if private else FAST
        text = transcript(turns, user.display_name)
        known = (
            await self.memory.recall_text(user, text[:300], private=private)
            if self.memory
            else "none"
        )
        prompt = self.prompts.render(
            "summariser",
            {"person.name": user.display_name, "conversation": text, "memories": known},
        )
        answer = (await Agent(models.model(role)).run(prompt)).output
        data = first_json(answer)
        if not isinstance(data, dict):
            await self.store.close(conv.id, None, None)  # unreadable: close it, no facts
            return
        title, summary = data.get("title"), data.get("summary")
        if self.memory:
            source = title.strip()[:80] if isinstance(title, str) and title.strip() else None
            day = now.date().isoformat()
            await self._retain(conv, user, data.get("facts"), text, source, day, private=private)
        await self.store.close(
            conv.id,
            title[:200] if isinstance(title, str) else None,
            summary[:2000] if isinstance(summary, str) else None,
        )

    async def _retain(
        self, conv: Idle, user: User, facts, text: str, source: str | None, source_at: str,
        *, private: bool,
    ) -> None:  # fmt: skip
        if not isinstance(facts, list):
            return
        others = [u.display_name for u in await self.users.all() if u.id != user.id]
        others += [u.called for u in await self.users.all() if u.id != user.id]
        said_remember = bool(re.search(r"\bremember\b", text, re.I))
        existing = {f.text.strip().lower(): f.id for f in await self.memory.list_for(user)}
        for item in facts[:MAX_FACTS]:
            fact = item.get("fact") if isinstance(item, dict) else None
            if not isinstance(fact, str) or not fact.strip():
                continue
            if not keep(fact, others=others, said_remember=said_remember):
                continue
            old = item.get("replaces")
            doc = (
                existing.get(old.strip().lower())
                if item.get("kind") == "update" and isinstance(old, str)
                else None
            ) or str(uuid5(conv.id, fact.strip().lower()))
            await self.memory.retain(
                user, fact, document_id=doc,
                # from a private conversation, whatever the summariser suggests (Q68)
                tag=PRIVATE_TAG if private else tag_for(item, fact),
                source=source, source_at=source_at,
            )  # fmt: skip


class PgClosing:
    def __init__(self, pool):
        self._pool = pool

    async def idle(self, voice_before, text_before):
        rows = await self._pool.fetch(
            "SELECT id, user_id, channel FROM conversations"
            " WHERE closed_at IS NULL AND user_id IS NOT NULL AND channel <> 'routine'"
            " AND ((channel = 'voice' AND last_at < $1) OR (channel <> 'voice' AND last_at < $2))"
            " ORDER BY last_at LIMIT $3",
            voice_before, text_before, BATCH,
        )  # fmt: skip
        return [Idle(r["id"], r["user_id"], r["channel"]) for r in rows]

    async def turns(self, conversation_id):
        rows = await self._pool.fetch(
            "SELECT input_text, reply_text, data_class, read_web FROM turns"
            " WHERE conversation_id = $1 ORDER BY created_at",
            conversation_id,
        )
        return [dict(r) for r in rows]

    async def close(self, conversation_id, title, summary):
        await self._pool.execute(
            "UPDATE conversations SET closed_at = now(), summary = $2, rolling_summary = $3"
            " WHERE id = $1",
            conversation_id, title, summary,
        )  # fmt: skip


class MemoryClosing:
    """`PgClosing` in memory, for tests."""

    def __init__(self):
        self.convs: dict[UUID, dict] = {}

    def add(self, conv_id, user_id, channel, last_at, turns):
        self.convs[conv_id] = dict(
            id=conv_id, user_id=user_id, channel=channel, last_at=last_at, turns=turns,
            closed=False, title=None, summary=None,
        )  # fmt: skip

    async def idle(self, voice_before, text_before):
        return [
            Idle(c["id"], c["user_id"], c["channel"])
            for c in self.convs.values()
            if not c["closed"] and c["user_id"] and c["channel"] != "routine"
            and c["last_at"] < (voice_before if c["channel"] == "voice" else text_before)
        ]  # fmt: skip

    async def turns(self, conversation_id):
        return self.convs[conversation_id]["turns"]

    async def close(self, conversation_id, title, summary):
        self.convs[conversation_id].update(closed=True, title=title, summary=summary)
