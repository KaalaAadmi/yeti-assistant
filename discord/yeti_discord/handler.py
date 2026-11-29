"""What the bot does with a message once the rules say yes. No discord.py in here: tested on fakes.

Private answers go by DM only. If the DM fails, the channel hears that it failed and why, never
the answer itself. Discord never approves anything: it shows "waiting", then the result.
"""

import logging
from contextlib import AbstractAsyncContextManager
from typing import Protocol

import httpx2

from yeti_discord.client import CoreClient
from yeti_discord.rules import Incoming, Rules, Verdict

log = logging.getLogger(__name__)

LIMIT = 2000  # Discord's message length
MUTED_REPLY = "Okay, I'll stay quiet here for an hour. Mention me if you need me."
CORE_DOWN = "I can't reach YETI's core right now. Try again in a minute."
DM_FAILED = (
    "That answer is private, so I won't post it here, and I couldn't DM it to you "
    "(your DMs from this server are closed). Open them and ask again."
)
WAITING = "\u23f3 Waiting for your approval in the app."
NOTHING = "I have nothing to say to that."


class DmClosed(Exception):
    """Discord refused the DM (error 50007: the user does not take DMs from this server)."""


class Sender(Protocol):
    async def reply(self, text: str) -> None: ...
    async def dm(self, text: str) -> None: ...  # raises DmClosed
    async def leave_guild(self) -> None: ...
    def typing(self) -> AbstractAsyncContextManager: ...


def pieces(text: str, limit: int = LIMIT) -> list[str]:
    """Split on line breaks where possible so no piece goes over Discord's limit."""
    out: list[str] = []
    for line in text.split("\n"):
        while len(line) > limit:
            out.append(line[:limit])
            line = line[limit:]
        if out and len(out[-1]) + 1 + len(line) <= limit:
            out[-1] += "\n" + line
        else:
            out.append(line)
    return [p for p in out if p.strip()]


class Handler:
    def __init__(self, rules: Rules, core: CoreClient):
        self.rules, self.core = rules, core
        self.conversations: dict[str, str] = {}  # ponytail: in memory; a restart starts fresh

    async def handle(self, m: Incoming, send: Sender) -> None:
        verdict = await self.rules.decide(m)
        if verdict is Verdict.IGNORE:
            return
        if verdict is Verdict.LEAVE_GUILD:
            await send.leave_guild()
        elif verdict is Verdict.MUTE:
            await send.reply(MUTED_REPLY)
        else:
            await self._answer(m, send, triaged=verdict is Verdict.TRIAGE)

    async def _answer(self, m: Incoming, send: Sender, triaged: bool) -> None:
        try:
            if triaged:
                if not await self.core.triage(m.author_id, m.text):
                    return
                self.rules.spoke(m.thread_id)
            async with send.typing():
                text, data_class, waiting = await self._ask(m)
        except httpx2.HTTPError:
            log.warning("core unreachable or refused")  # no message text in the log
            if not triaged:  # an unasked-for reply that failed stays silent
                await send.reply(CORE_DOWN)
            return
        if waiting:
            text = f"{WAITING}\n{text}"
        if data_class == "private" and m.guild_id is not None:
            await self._by_dm(text, send)
        else:
            for piece in pieces(text or NOTHING):
                await send.reply(piece)

    async def _ask(self, m: Incoming) -> tuple[str, str, bool]:
        key = m.thread_id or m.channel_id
        text, data_class, waiting = "", "public", False
        async for event in self.core.chat(m.author_id, m.text, self.conversations.get(key)):
            if event.name == "text":
                text += event.data["text"]
            elif event.name == "error":
                text = event.data["message"]
            elif event.name == "done":
                data_class = event.data["data_class"]
                waiting = event.data["status"] == "awaiting_approval"
                self.conversations[key] = event.data["conversation_id"]
        return text, data_class, waiting

    async def _by_dm(self, text: str, send: Sender) -> None:
        try:
            for piece in pieces(text or NOTHING):
                await send.dm(piece)
        except DmClosed:
            await send.reply(DM_FAILED)
