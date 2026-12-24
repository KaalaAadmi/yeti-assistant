"""Shared vocabulary for connectors. Messages on these exceptions are safe to show a user."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Risk(StrEnum):
    READ = "read"
    WRITE = "write"
    SENSITIVE = "sensitive"
    FORBIDDEN = "forbidden"


class ConnectorError(Exception):
    """A connector could not do what was asked (unreachable, refused by the app)."""


class Refused(ConnectorError):
    """YETI's own rules say no. The message is what the user is told."""


class NeedsApproval(Exception):
    """A sensitive call. The gate turns this into an approval on the right person's device. The
    stored action runs after approval, with `approved` or the approval id. `own` says the call
    touches only the asker's own things, so the asker approves it (Q19, email to yourself)."""

    def __init__(self, summary: str, action: dict, own: bool = False):
        super().__init__(summary)
        self.summary = summary
        self.action = action
        self.own = own


@dataclass(frozen=True)
class ToolResult:
    text: str
    fake: bool  # built from fake data: shown as "(demo data)" and logged as fake
    private: bool = False  # the text holds `private` data: the turn moves to yeti-private first
    logged: str | None = None  # what the command log keeps instead of the text (private results)
    outside: bool = False  # the text holds words someone outside the house wrote (an invite)
    sources: tuple[tuple[str, str], ...] = ()  # (title, url) of the web pages in `text`

    def render(self) -> str:
        return f"{self.text} (demo data)" if self.fake else self.text


@dataclass(frozen=True)
class TurnContext:
    """What a tool needs to know about the turn calling it."""

    turn_id: UUID | None
    touched_private: bool  # private data has entered this turn (health, money, private notes)
    user_id: UUID | None = None  # who is asking
