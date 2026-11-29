"""The one policy check. Every tool call, and every approved action, passes through `decide`.

It takes the person, the call, its risk and (through the call's server) the data owner, and answers
allow, ask (an approval from someone) or deny. Nothing here talks to a connector or a database.
"""

from dataclasses import dataclass, field
from typing import Literal

from yeti.auth import User
from yeti.connectors.base import Risk

CATEGORIES = ("own", "arnav", "shared_house", "homelab", "people")
GRANTABLE = ("shared_house", "homelab")  # the PRD makes `arnav` and `people` Arnav only

# Whose data a server holds. A server missing here counts as the homelab (Arnav's). Q19.
SERVER_CATEGORY = {"home-assistant": "shared_house", "email": "homelab"}

# What each role may use at all. Owner: everything. A server missing here is owner-only.
ROLE_SERVERS = {
    "partner": {"home-assistant", "email"},
    "flatmate": {"home-assistant", "email"},
    "guest": set(),
}

# Never run, with or without an approval. Q18: locks and alarms are sensitive, not in this list.
FORBIDDEN = frozenset(
    ("tesla", tool)
    for tool in ("unlock", "frunk", "trunk", "sentry", "valet", "speed_limit", "navigation")
)

NOT_ALLOWED = "You don't have access to that."
NEVER = "YETI never does that, even with an approval."


@dataclass(frozen=True)
class Call:
    server: str
    tool: str
    input: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    verdict: Literal["allow", "ask", "deny"]
    category: str = "own"  # who must approve, when the verdict is `ask`
    reason: str = ""


def may_use(role: str, server: str) -> bool:
    if role == "owner":
        return True
    return server in ROLE_SERVERS.get(role, set())


def risk_of(call: Call) -> Risk:
    """The risk before the connector looks at the inputs. A connector may still ask for approval."""
    if (call.server, call.tool.lower()) in FORBIDDEN:
        return Risk.FORBIDDEN
    if call.tool.startswith("Get"):
        return Risk.READ
    return Risk.WRITE


def category_of(server: str) -> str:
    return SERVER_CATEGORY.get(server, "homelab")


def decide(user: User, call: Call, risk: Risk) -> Decision:
    if risk == Risk.FORBIDDEN:
        return Decision("deny", reason=NEVER)
    if not may_use(user.role, call.server):
        return Decision("deny", reason=NOT_ALLOWED)
    if risk == Risk.SENSITIVE:
        return Decision("ask", category=category_of(call.server))
    return Decision("allow")


def approver_of(asker: User, owner: User, category: str) -> User:
    """The person whose device must approve. Your own things: you. Everything else: Arnav."""
    return asker if category == "own" else owner


def can_decide(
    user: User, *, approver: object, requested_by: object, category: str, grants: set[str]
) -> bool:
    """The named approver, or someone Arnav granted the category to. A grantee never approves
    their own request."""
    if user.id is None:
        return False
    if user.id == approver:
        return True
    return category in GRANTABLE and category in grants and user.id != requested_by
