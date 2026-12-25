"""When the bot may act on a message. Pure rules: no discord.py, no network, no logging.

The allowlist is checked before anything else happens with a message, so a dropped message is never
read, logged or sent to core. `decide` is the only way in.
"""

import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum

MIN_WORDS = 4  # ponytail: same floor as core's triage, so short chatter never costs a call
TRIAGE_PER_HOUR = 30
HOUR = 3600
MUTE_PHRASE = "not now, yeti"
MUTE_REACTION = "\U0001f92b"


class Verdict(Enum):
    IGNORE = "ignore"
    LEAVE_GUILD = "leave_guild"
    MUTE = "mute"
    ANSWER = "answer"
    TRIAGE = "triage"  # ask core whether to speak; call `spoke` if it says yes


@dataclass(frozen=True)
class Config:
    guild_id: str | None
    owner_id: str | None
    allowed_channels: frozenset[str]
    always_answer_channels: frozenset[str]
    allow_dms: bool

    @classmethod
    def from_settings(cls, s) -> "Config":
        return cls(
            s.discord_guild_id,
            s.discord_owner_id,
            frozenset(s.discord_allowed_channel_ids),
            frozenset(s.discord_always_answer_channel_ids),
            s.discord_allow_dms,
        )


@dataclass(frozen=True)
class Seen:
    """A message already in the channel. `mine` is one YETI sent."""

    author_id: str
    name: str
    text: str
    mine: bool = False


@dataclass(frozen=True)
class Incoming:
    """What the glue reads off a Discord message. A thread's `channel_id` is its parent channel.
    `history` fetches the 10 messages before this one, oldest first. It is called only for a message
    that goes to triage, so ordinary messages cost no extra Discord calls."""

    author_id: str
    author_is_bot: bool
    text: str
    guild_id: str | None  # None means a direct message
    channel_id: str
    thread_id: str | None = None
    mentioned: bool = False
    replied_to_bot: bool = False
    channel_name: str = "unknown"
    message_id: str | None = None
    images: tuple[str, ...] = ()  # addresses of the photos sent with it
    history: Callable[[], Awaitable[list[Seen]]] | None = None


@dataclass
class Rules:
    config: Config
    is_linked: Callable[[str], Awaitable[bool]]  # a linked account, asked of core
    clock: Callable[[], float] = time.monotonic
    muted_until: dict[str, float] = field(default_factory=dict)
    spoken_threads: set[str] = field(default_factory=set)
    triage_calls: deque[float] = field(default_factory=deque)

    async def decide(self, m: Incoming) -> Verdict:
        if m.guild_id is None:
            return await self._direct_message(m)
        if m.guild_id != self.config.guild_id:
            return Verdict.LEAVE_GUILD
        if m.channel_id not in self.config.allowed_channels or m.author_is_bot:
            return Verdict.IGNORE
        if MUTE_PHRASE in m.text.lower():
            self.mute(m.channel_id)
            return Verdict.MUTE
        addressed = m.mentioned or m.replied_to_bot
        if self._muted(m.channel_id):
            return Verdict.ANSWER if addressed else Verdict.IGNORE
        if m.channel_id in self.config.always_answer_channels or addressed:
            return Verdict.ANSWER
        return self._maybe_speak(m)

    async def _direct_message(self, m: Incoming) -> Verdict:
        if not self.config.allow_dms or m.author_is_bot:
            return Verdict.IGNORE
        if m.author_id == self.config.owner_id or await self.is_linked(m.author_id):
            return Verdict.ANSWER
        return Verdict.IGNORE

    def _maybe_speak(self, m: Incoming) -> Verdict:
        if len(m.text.split()) < MIN_WORDS:
            return Verdict.IGNORE
        if m.thread_id and m.thread_id in self.spoken_threads:
            return Verdict.IGNORE
        now = self.clock()
        while self.triage_calls and now - self.triage_calls[0] >= HOUR:
            self.triage_calls.popleft()
        if len(self.triage_calls) >= TRIAGE_PER_HOUR:
            return Verdict.IGNORE
        self.triage_calls.append(now)
        return Verdict.TRIAGE

    def mute(self, channel_id: str) -> None:
        """The 🤫 reaction calls this too. Only an allowed channel can be muted."""
        if channel_id in self.config.allowed_channels:
            self.muted_until[channel_id] = self.clock() + HOUR

    def _muted(self, channel_id: str) -> bool:
        return self.muted_until.get(channel_id, 0) > self.clock()

    def spoke(self, thread_id: str | None) -> None:
        if thread_id:
            self.spoken_threads.add(thread_id)
