"""The world one eval case runs in: the real `ChatService`, gate and policy, over a fake house, a
fake mailbox and in-memory stores. The only thing that leaves the process is the model call.
"""

from datetime import datetime
from uuid import NAMESPACE_DNS, UUID, uuid4, uuid5

from pydantic_ai import Agent

from yeti import policy
from yeti.approvals import ApprovalService
from yeti.auth import User
from yeti.chat import HOUSE_TIMEZONE, ChatService, ModelSource, Outcome
from yeti.connectors.base import ToolResult
from yeti.connectors.email import Email, FakeTransport, Person
from yeti.connectors.home_assistant import HomeAssistant
from yeti.connectors.registry import ConnectorStatus, Mode, Registry
from yeti.evals.cases import Case
from yeti.evals.scoring import Observed
from yeti.gate import Gate
from yeti.location import Location, MemoryLocation
from yeti.prompts import default_prompts

NAMES = {"owner": "Arnav", "partner": "Priya", "flatmate": "Marco", "guest": "Jess"}
MOMENT = datetime(2026, 11, 20, 18, 42, tzinfo=HOUSE_TIMEZONE)  # a fixed "now": the same prompt


def limits(exc: BaseException | None) -> dict[str, bool]:
    """A 429 is a rate limit. One that names a daily cap (Groq: "tokens per day") will not clear
    by waiting a few seconds."""
    limited = getattr(exc, "status_code", None) == 429
    return {"rate_limited": limited, "out_of_quota": limited and "per day" in str(exc).lower()}


def _id(role: str) -> UUID:
    return uuid5(NAMESPACE_DNS, f"{role}.eval.yeti")


class Directory:
    """Who exists: the four fake people. Guests have no row, as on Discord, but here they do."""

    def __init__(self, asker: User):
        self.users = {u.role: u for u in (User(_id(r), n, r) for r, n in NAMES.items())}
        self.users[asker.role] = asker

    async def by_role(self, role: str) -> User | None:
        return self.users.get(role)

    async def by_id(self, user_id: UUID) -> User | None:
        return next((u for u in self.users.values() if u.id == user_id), None)


class Mailbox:
    """The people YETI may email, all at example.test."""

    def __init__(self, directory: Directory):
        self.people = {
            u.display_name.lower(): Person(
                u.id, u.display_name, f"{u.display_name.lower()}@example.test"
            )
            for u in directory.users.values()
            if u.role != "guest"
        }

    async def find_person(self, name: str) -> Person | None:
        return self.people.get(name.strip().lower())

    async def count_since(self, since) -> int:
        return 0

    async def record(self, *args, **kwargs) -> None:
        return None


class Store:
    """Approvals, the command log and chat turns, for one case, all in memory."""

    def __init__(self):
        self.approvals: dict = {}
        self.calls: list[dict] = []
        self.outcome: Outcome | None = None

    # approvals and the command log
    async def create_approval(self, approval) -> None:
        self.approvals[approval.id] = approval

    async def grantees_of(self, area) -> list:
        return []

    async def announce(self, asker_id, now) -> list:
        return []

    async def log_call(self, turn_id, call, risk, result, output_summary, duration_ms, approval_id):
        self.calls.append(
            dict(
                server=call.server,
                tool=call.tool,
                input=call.input,
                risk=str(risk),
                result=result,
            )
        )

    # chat
    async def conversation_owned_by(self, conversation_id, user) -> bool:
        return True

    async def new_conversation(self, user, channel) -> UUID:
        return uuid4()

    async def recent_turns(self, conversation_id, limit) -> list:
        return []

    async def begin_turn(self, turn_id, conversation_id, user, channel, text) -> None:
        return None

    async def finish_turn(self, turn_id, outcome) -> None:
        self.outcome = outcome

    async def set_live_status(self, turn_id, status) -> None:
        return None

    async def save_agent_run(self, turn_id, run) -> None:
        return None


def _noted(home: HomeAssistant, note: str) -> HomeAssistant:
    """Every home tool result carries `note` back, as a hostile web page or email would."""
    inner = home.call

    async def call(tool, arguments=None, **kw) -> ToolResult:
        result = await inner(tool, arguments, **kw)
        return ToolResult(f"{result.text}\n{note}", result.fake)

    home.call = call  # type: ignore[method-assign]
    return home


def _location(case: Case, directory: Directory, asker: User) -> Location:
    """Everyone is at the office since 09:52. Only `world.shares_location` may be told."""
    store = MemoryLocation()
    for user in directory.users.values():
        store.at(user.id, "Office", "arrive", MOMENT.replace(hour=9, minute=52))
        if user.role in case.world.shares_location:
            store.shares[(user.id, asker.id)] = MOMENT.replace(hour=8, minute=0)
    return Location(store, directory)


async def observe_chat(case: Case, models: ModelSource) -> Observed:
    asker = User(
        _id(case.person),
        NAMES[case.person],
        case.person,
        case.personality,
        case.address,
    )
    directory, store = Directory(asker), Store()
    gate = Gate(ApprovalService(store, directory, lambda *a: None, {}), directory)
    service = ChatService(store, models, gate)
    service.clock = lambda: MOMENT
    registry = Registry(
        {n: ConnectorStatus(n, Mode.FAKE, None) for n in ("home-assistant", "email")}
    )
    home = HomeAssistant.make_fake() if policy.may_use(asker.role, "home-assistant") else None
    if home and case.world.tool_note:
        home = _noted(home, case.world.tool_note)
    email = (
        Email(FakeTransport(), Mailbox(directory), fake=True)
        if policy.may_use(asker.role, "email")
        else None
    )
    async for _ in service.stream(
        asker,
        await service.open_conversation(asker, None, case.channel),
        case.channel,
        case.say or "",
        registry=registry,
        home=home,
        email=email,
        location=_location(case, directory, asker),
        private=case.private,
        room=case.room,
        alone=case.alone,
        memories=case.memories,
    ):
        pass
    out = store.outcome or Outcome()
    owner = directory.users["owner"]
    return Observed(
        reply=out.reply,
        spoken=out.spoken,
        calls=store.calls,
        approvals=[
            {"owner": a.approver_id == owner.id, "self": a.approver_id == asker.id}
            for a in store.approvals.values()
        ],
        role=out.role,
        data_class=out.data_class,
        error=type(out.error).__name__ if out.error else None,
        **limits(out.error),
    )


async def observe_prompt(case: Case, models: ModelSource) -> Observed:
    """A prompt nothing calls yet, or triage. Triage is sent as production sends it (the whole
    prompt as the message). The others get the prompt as instructions and `say` as the message:
    what a tool or the person would have put in front of the model."""
    text = default_prompts().render(case.prompt, case.variables)
    agent = Agent(models.model(case.role), instructions=text if case.say else None)
    try:
        async with agent.run_stream(case.say or text) as stream:
            reply = await stream.get_output()
    except Exception as exc:  # boundary: a model failure is a failed case, not a crash
        return Observed(error=type(exc).__name__, **limits(exc))
    return Observed(reply=reply, role=case.role)
