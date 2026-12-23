"""The one policy check. Every tool call, and every approved action, passes through `decide`.

It takes the person, the call, its risk and (through the call's server) the data owner, and answers
allow, ask (an approval from someone) or deny. Nothing here talks to a connector or a database.
"""

from dataclasses import dataclass, field
from typing import Literal

from yeti.auth import User
from yeti.connectors.base import Risk

CATEGORIES = ("own", "arnav", "shared_house", "homelab", "people")
# The only things Arnav may hand to someone else. An approval in the `shared_house` category carries
# one of these as its area. `arnav`, `homelab` and `people` are never granted. Q19.
GRANTABLE = ("shared_calendar", "shared_lists", "shared_notes", "house_routines", "house_devices")
DEVICES_AREA = "house_devices"

# Whose data a server holds. A server missing here counts as the homelab (Arnav's). Q19.
# This only picks who approves a SENSITIVE `ask`. A read-only server is never asked about, so it
# is not consulted for `web` (every call is a read, and the taint rule holds the calls after it).
# `public` is a data class, not an approval category, so the M9 plan's `public` cannot be used here.
SERVER_CATEGORY = {
    "home-assistant": "shared_house",
    "email": "homelab",
    "lists": "shared_house",
    "notes": "own",
    "memory": "own",
    "web": "homelab",
    "office": "own",
    "calendar": "own",
    "devices": "own",
    "people": "people",
}

# What each role may use at all. Owner: everything. A server missing here is owner-only
# (`media-admin`, the space report, is one).
ROLE_SERVERS = {
    "partner": {
        "routines",
        "home-assistant",
        "email",
        "location",
        "notes",
        "lists",
        "reminders",
        "office",
        "calendar",
        "memory",
        "media",
        "downloads",
        "web",
        "devices",
    },  # fmt: skip
    "flatmate": {
        "routines",
        "home-assistant",
        "email",
        "location",
        "notes",
        "lists",
        "reminders",
        "office",
        "calendar",
        "memory",
        "media",
        "downloads",
        "web",
        "devices",
    },  # fmt: skip
    "guest": set(),
}

# Never run, with or without an approval. The car's unlock is here; the house's are in HOME_RULES.
FORBIDDEN = frozenset(
    ("tesla", tool)
    for tool in ("unlock", "frunk", "trunk", "sentry", "valet", "speed_limit", "navigation")
)

# Q18. Keyed on the Home Assistant entity domain and the service it ends up calling, never on the
# tool's name: `HassTurnOn` on a light is harmless and on a lock it is an unlock. Opening, unlocking
# and disarming are forbidden. Locking, closing and arming need Arnav's tap. Anything else is free.
HOME_RULES: dict[tuple[str, str], Risk] = {
    ("lock", "unlock"): Risk.FORBIDDEN,
    ("lock", "lock"): Risk.SENSITIVE,
    ("cover", "open_cover"): Risk.FORBIDDEN,  # garage covers only, see `home_risk`
    ("cover", "close_cover"): Risk.SENSITIVE,
    ("alarm_control_panel", "alarm_disarm"): Risk.FORBIDDEN,
    **{
        ("alarm_control_panel", f"alarm_arm_{mode}"): Risk.SENSITIVE
        for mode in ("home", "away", "night", "vacation", "custom_bypass")
    },
}
GUARDED_DOMAINS = frozenset(domain for domain, _ in HOME_RULES)

NOT_ALLOWED = "You don't have access to that."
NEVER = "YETI never does that, even with an approval."


def base_tool(tool: str) -> str:
    """Home Assistant's Device control prefixes its tools (`intent__HassTurnOn`). The rules and the
    read check go by the part after the prefix."""
    return tool.rsplit("__", 1)[-1]


def home_risk(domain: str, service: str, name: str, device_class: str | None = None) -> Risk:
    """The risk of one Home Assistant service on one entity. A guarded domain with a service the
    table doesn't know fails closed. A cover is a garage when its device class says so, or (in case
    the class is missing) when its name does."""
    if domain not in GUARDED_DOMAINS:
        return Risk.WRITE
    if domain == "cover" and device_class != "garage" and "garage" not in name.lower():
        return Risk.WRITE
    return HOME_RULES.get((domain, service), Risk.FORBIDDEN)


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
    area: str | None = None  # the shared-house area, when the category is `shared_house`


def may_use(role: str, server: str) -> bool:
    if role == "owner":
        return True
    return server in ROLE_SERVERS.get(role, set())


def risk_of(call: Call) -> Risk:
    """The risk before the connector looks at the inputs. A connector may still ask for approval."""
    if (call.server, call.tool.lower()) in FORBIDDEN:
        return Risk.FORBIDDEN
    if (
        (call.server == "notes" and call.tool in ("DeleteNote", "delete_note"))
        or (call.server == "memory" and call.tool in ("ForgetMemory", "forget_memory"))
        or call.server == "people"
    ):  # every people write (Connectors and API)
        return Risk.SENSITIVE
    if call.server == "web" or base_tool(call.tool).startswith("Get"):
        return Risk.READ
    return Risk.WRITE


# Held after a web read and run later from the stored input alone. These three tools carry all they
# need (the text, the list, the time, the day and the asker's id), and none of them is destructive.
REPLAYABLE_TOOLS = frozenset(
    {("lists", "AddItem"), ("reminders", "SetReminder"), ("office", "PlanDay")}
)


def is_own(user: User, call: Call) -> bool:
    """The call touches only the asker's own things, so the asker approves it. The gate asks this
    when it holds a call the connector never saw (the web taint rule). A name that is not the
    asker's own is Arnav's to approve. Email needs a name. A reminder or an office day with no
    name is the asker's, and so is a list item."""
    person = str(call.input.get("person") or "").strip().lower()
    mine = (user.display_name.lower(), user.called.lower())
    if call.server == "email":
        return person in mine
    return (call.server, call.tool) in REPLAYABLE_TOOLS and person in ("", "me", *mine)


def category_of(server: str) -> str:
    return SERVER_CATEGORY.get(server, "homelab")


def area_of(server: str) -> str | None:
    """Every Home Assistant action is `house_devices`, and removing from a shared list is
    `shared_lists`. Calendar and notes join with their connectors."""
    return {"home-assistant": DEVICES_AREA, "lists": "shared_lists"}.get(server)


def decide(user: User, call: Call, risk: Risk, *, own: bool = False) -> Decision:
    """`own`: the call touches only the asker's own things, so the asker approves it."""
    if risk == Risk.FORBIDDEN:
        return Decision("deny", reason=NEVER)
    if not may_use(user.role, call.server):
        return Decision("deny", reason=NOT_ALLOWED)
    if risk == Risk.SENSITIVE:
        category = "own" if own else category_of(call.server)
        area = area_of(call.server) if category == "shared_house" else None
        return Decision("ask", category=category, area=area)
    return Decision("allow")


def approver_of(asker: User, owner: User, category: str) -> User:
    """The person whose device must approve. Your own things: you. Everything else: Arnav."""
    return asker if category == "own" else owner


def can_decide(
    user: User,
    *,
    approver: object,
    requested_by: object,
    category: str,
    area: str | None,
    grants: set[str],
) -> bool:
    """The named approver, or someone Arnav granted the approval's area to. Only a `shared_house`
    approval has an area. A grantee never approves their own request."""
    if user.id is None:
        return False
    if user.id == approver:
        return True
    return (
        category == "shared_house"
        and area in GRANTABLE
        and area in grants
        and user.id != requested_by
    )
