"""What the bot does with a message once the rules say yes. No discord.py in here: tested on fakes.

Private answers go by DM only. If the DM fails, the channel hears that it failed and why, never
the answer itself. Discord never approves anything: it shows "waiting", then the result.

One message per request shows its live status and is then replaced by the answer. It holds status
words only: no tool names, task text or model names, so it can never leak what a private request is.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Protocol
from uuid import uuid4

import httpx2

from yeti_discord.client import CoreClient
from yeti_discord.rules import Incoming, Rules, Verdict

log = logging.getLogger(__name__)

LIMIT = 2000  # Discord's message length
RECENT = 10  # channel messages sent to triage
MUTED_REPLY = "Okay, I'll stay quiet here for an hour. Mention me if you need me."
CORE_DOWN = "I can't reach YETI's core right now. Try again in a minute."
DM_FAILED = (
    "That answer is private, so I won't post it here, and I couldn't DM it to you "
    "(your DMs from this server are closed). Open them and ask again."
)
WAITING = "\u23f3 Waiting for your approval in the app."
NOTHING = "I have nothing to say to that."
DM_SENT = "I've sent that to you by DM."
EDIT_EVERY = 1.0  # seconds: Discord rate-limits edits, and a faster status is not readable anyway
READY_WAIT = 2.0  # how long to wait for the stream before asking anyway

STATUS_WORDS = {
    "queued": "Waiting its turn",
    "thinking": "Thinking",
    "searching": "Searching",
    "using_tools": "Using tools",
    "waiting_approval": "Waiting for your approval",
    "writing": "Writing",
}


class Undeliverable(Exception):
    """Discord can't take this message: a closed DM, or a message or channel that is gone."""


class DmClosed(Undeliverable):
    """Discord refused the DM (error 50007: the user does not take DMs from this server)."""


class Posted(Protocol):
    async def edit(self, text: str) -> None: ...
    async def delete(self) -> None: ...


class Sender(Protocol):
    async def reply(self, text: str) -> None: ...
    async def post(self, text: str) -> Posted: ...  # a reply that can be edited
    async def dm(self, text: str) -> None: ...  # raises DmClosed
    async def offer(self, text: str, options: list[tuple[str, str]]) -> None: ...  # a DM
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


class StatusMessage:
    """One message for one request. Edits are at most one per `every` seconds, and the newest status
    is never lost: it goes out when the wait is over. `finish` replaces the status with the answer."""

    def __init__(
        self,
        send: Sender,
        clock: Callable[[], float] = time.monotonic,
        sleep=asyncio.sleep,
        every: float = EDIT_EVERY,
    ):
        self.send, self.clock, self.sleep, self.every = send, clock, sleep, every
        self.message: Posted | None = None
        self.shown = ""
        self.last = 0.0
        self.waiting: str | None = None  # the newest status that has not been shown yet
        self.flusher: asyncio.Task | None = None
        self.closed = False

    @property
    def posted(self) -> bool:
        return self.message is not None

    async def show(self, text: str) -> None:
        if self.closed or text == self.shown:
            return
        if self.message is None:
            self.message = await self.send.post(text)
            self.shown, self.last = text, self.clock()
        elif self.clock() - self.last >= self.every:
            await self._edit(text)
        else:
            self.waiting = text
            if self.flusher is None:
                self.flusher = asyncio.create_task(self._flush())

    async def settle(self) -> None:
        """Wait for a pending edit to go out. For tests."""
        if self.flusher:
            await self.flusher

    async def finish(self, text: str) -> None:
        """Replace the status with the answer: the first piece in the status message, the rest after."""
        self._stop()
        first, *rest = pieces(text) or [NOTHING]
        try:
            if self.message is None:
                raise LookupError
            await self.message.edit(first)
        except Exception:  # noqa: BLE001  boundary: Discord refused the edit; reply instead
            await self.send.reply(first)
        for piece in rest:
            await self.send.reply(piece)

    async def discard(self) -> None:
        """The request was not answered: take the status away."""
        self._stop()
        if self.message:
            with contextlib.suppress(Exception):  # boundary: already gone is fine
                await self.message.delete()

    def _stop(self) -> None:
        self.closed = True
        if self.flusher:
            self.flusher.cancel()

    async def _edit(self, text: str) -> None:
        try:
            await self.message.edit(text)
        except Exception:  # noqa: BLE001  boundary: a failed edit costs a status, not the answer
            log.warning("status edit failed")
        self.shown, self.last = text, self.clock()

    async def _flush(self) -> None:
        await self.sleep(max(0.0, self.every - (self.clock() - self.last)))
        text, self.waiting, self.flusher = self.waiting, None, None
        if text and not self.closed and text != self.shown:
            await self._edit(text)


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

    async def _channel_context(self, m: Incoming) -> tuple[list[tuple[str, str]], bool]:
        """The last messages in the channel for triage, and whether YETI already spoke among them.
        Only the owner and linked people are passed on: what anyone else wrote never leaves the bot."""
        seen = await m.history() if m.history else []
        allowed: dict[str, bool] = {}
        recent = []
        for s in seen[-RECENT:]:
            if s.mine:
                continue
            if s.author_id not in allowed:
                allowed[s.author_id] = s.author_id == self.rules.config.owner_id or bool(
                    await self.rules.is_linked(s.author_id)
                )
            if allowed[s.author_id]:
                recent.append((s.name, s.text))
        return recent, any(s.mine for s in seen)

    async def _answer(self, m: Incoming, send: Sender, triaged: bool) -> None:
        status = StatusMessage(send)
        request_id = str(uuid4())
        try:
            if triaged:
                recent, already = await self._channel_context(m)
                if not await self.core.triage(m.author_id, m.text, m.channel_name, recent, already):
                    return
                self.rules.spoke(m.thread_id)
            async with self._following(m.author_id, request_id, status), send.typing():
                text, data_class, waiting, notice, verdict = await self._ask(m, request_id)
        except httpx2.HTTPError:
            log.warning("core unreachable or refused")  # no message text in the log
            if triaged:  # an unasked-for reply that failed stays silent
                await status.discard()
            else:
                await status.finish(CORE_DOWN)
            return
        if notice:  # it may sum up something private, so never in a channel
            try:
                for piece in pieces(notice):
                    await send.dm(piece)
            except Exception:  # noqa: BLE001  boundary: a lost notice must not lose the answer
                log.warning("could not DM a notice")
        if verdict and m.guild_id is None:  # the buttons exist only in a DM
            try:
                await send.offer(*verdict_offer(verdict))
            except Exception:  # noqa: BLE001  boundary: lost buttons must not lose the answer
                log.warning("could not DM a buy check")
        if waiting:
            text = f"{WAITING}\n{text}"
            await self._remember(m, request_id, private=data_class == "private")
        if data_class == "private" and m.guild_id is not None:
            await self._by_dm(text, send, status)
        else:
            await status.finish(text or NOTHING)

    @asynccontextmanager
    async def _following(self, user_id: str, request_id: str, status: StatusMessage):
        """Show this request's status while it runs. Once the stream is ready, nothing is missed."""
        ready = asyncio.Event()

        async def follow() -> None:
            try:
                async for event in self.core.watch(user_id):
                    if event.get("type") == "ready":
                        ready.set()
                    elif event.get("type") == "request.status" and event["turn_id"] == request_id:
                        word = STATUS_WORDS.get(event["status"])
                        if word:
                            await status.show(f"\u23f3 {word}\u2026")
            except Exception:  # noqa: BLE001  boundary: the status is cosmetic
                log.warning("live status stopped")
            finally:
                ready.set()  # no stream: carry on without a status message

        task = asyncio.create_task(follow())
        try:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(ready.wait(), READY_WAIT)
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _remember(self, m: Incoming, request_id: str, private: bool) -> None:
        """Tell core where this request was made, so its approval outcome comes back to the same
        place. A private request or a DM gets the outcome by DM, never in a channel.
        ponytail: if it is decided before this call lands, the outcome is simply not posted."""
        if m.message_id is None:
            return
        try:
            await self.core.origin(
                m.author_id,
                request_id,
                m.thread_id or m.channel_id,
                m.message_id,
                dm=m.guild_id is None or private,
            )
        except httpx2.HTTPError:
            log.warning("could not tell core where the request was made")

    async def _ask(self, m: Incoming, request_id: str) -> tuple[str, str, bool, str, dict | None]:
        key = m.thread_id or m.channel_id
        text, data_class, waiting, notice = "", "public", False, ""
        dm = m.guild_id is None
        images = m.images if dm else ()
        # only Arnav's photos are judged; anyone else's alone is never turned into a question
        if images and not m.text and m.author_id != self.rules.config.owner_id:
            return NO_PHOTOS, "public", False, "", None
        asked = m.text or ("Should I buy this?" if images else m.text)
        verdict = None
        chat = self.core.chat(
            m.author_id, asked, self.conversations.get(key), request_id, dm=dm, images=images
        )
        async for event in chat:
            if event.name == "text":
                text += event.data["text"]
            elif event.name == "error":
                text = event.data["message"]
            elif event.name == "card" and event.data.get("kind") == "verdict":
                verdict = event.data
            elif event.name == "notice":
                notice = event.data["text"]
            elif event.name == "done":
                data_class = event.data["data_class"]
                waiting = event.data["status"] == "awaiting_approval"
                self.conversations[key] = event.data["conversation_id"]
        return text, data_class, waiting, notice, verdict

    async def _by_dm(self, text: str, send: Sender, status: StatusMessage) -> None:
        try:
            for piece in pieces(text or NOTHING):
                await send.dm(piece)
        except DmClosed:
            await status.finish(DM_FAILED)
        else:
            if status.posted:  # the status message must not stay "working" or show the answer
                await status.finish(DM_SENT)


BUTTON_PREFIX = "office"
PRESSED = "Got it."
PRESS_FAILED_HERE = "That didn't work. Try again from the app."
PRESS_FAILED = "That didn't save. Reply with what you meant, like office or home."


def button_id(says: str, day: str, value: str) -> str:
    """`office:<says>:<day>:<value>`: all a press needs, and under Discord's 100 characters."""
    return f"{BUTTON_PREFIX}:{says}:{day}:{value}"


def split_button_id(custom_id: str) -> tuple[str, str, str] | None:
    parts = custom_id.split(":")
    return (parts[1], parts[2], parts[3]) if len(parts) == 4 and parts[0] == BUTTON_PREFIX else None


async def press(core, presser_id: str, recipient_id: str | None, custom_id: str) -> str | None:
    """Someone pressed a button. It counts only in a DM, and only from the person the DM is with
    (`recipient_id`, None outside a DM): anyone else gets no answer and core hears nothing.
    Returns the words to show, or None to ignore."""
    parsed = split_button_id(custom_id)
    if parsed is None or recipient_id is None or presser_id != recipient_id:
        return None
    try:
        saved = await core.office_day(presser_id, *parsed)
    except httpx2.HTTPError:
        return PRESS_FAILED
    return PRESSED if saved else PRESS_FAILED


NO_PHOTOS = "I can't look at photos here."
VERDICT_PREFIX = "verdict"
SENDS = "Second opinion sends your profile and these photos to a cloud model."
VERDICT_BUTTONS = (
    ("bought", "Bought"),
    ("skipped", "Skipped"),
    ("second_opinion", "Second opinion"),
)


def verdict_offer(card: dict) -> tuple[str, list[tuple[str, str]]]:
    """A buy check's words and buttons. `verdict:<action>:<id>` is all a press needs."""
    text = f"{card['name']}: {card['verdict']}. {card['reason']}\n{SENDS}"
    return text, [(f"{VERDICT_PREFIX}:{a}:{card['id']}", label) for a, label in VERDICT_BUTTONS]


def decides(custom_id: str) -> bool:
    """Bought or Skipped: the two that are pressed once."""
    return custom_id.split(":")[:2] in (
        [VERDICT_PREFIX, "bought"],
        [VERDICT_PREFIX, "skipped"],
    )


async def press_verdict(
    core, presser_id: str, recipient_id: str | None, custom_id: str
) -> tuple[str, bool] | None:
    """Like `press`: it counts only in a DM, from the person the DM is with. Core then lets only
    Arnav's account through. (What to say, whether core did it), or None to ignore the press."""
    parts = custom_id.split(":")
    if recipient_id is None or presser_id != recipient_id or len(parts) != 3:
        return None
    if parts[0] != VERDICT_PREFIX or not parts[2].isdigit():
        return None
    try:
        done, words = await core.buy_check_button(presser_id, int(parts[2]), parts[1])
    except (httpx2.HTTPError, ValueError, KeyError):  # an unreadable answer is a failure too
        return PRESS_FAILED_HERE, False
    return words or PRESS_FAILED_HERE, done


async def deliver_outbox(core, send_dm, send_reply=None) -> int:
    """Send what core has queued: a direct message to one person, or a short reply under the
    message a request was made in (the outcome of an approval). Never a channel post.
    Core hands a message to one bot at a time: it is acked after it was sent, and a message that
    could not be sent (DMs closed, message gone) is reported failed so core can tell the person
    another way. Returns how many were sent."""
    sent = 0
    for row in await core.outbox():
        try:
            if row.get("kind") == "discord_reply":
                if send_reply is None:
                    raise Undeliverable
                await send_reply(row["channel_id"], row["reply_to_id"], row["body"])
            else:
                await send_dm(row["discord_id"], row["body"], row.get("buttons"))
        except Undeliverable:
            log.warning("Outbox: a message could not be delivered, reporting it failed")
            await core.fail(row["id"])
            continue
        if await core.ack(row["id"]):
            sent += 1
    return sent
