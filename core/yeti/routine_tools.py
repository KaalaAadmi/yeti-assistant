"""The chat tool for home routines. `chat.py` only calls `register`. It can ask for a routine to be
saved; only the approver's own device saves it."""

from collections.abc import Callable
from typing import Literal

from pydantic_ai import Agent

from yeti.auth import User
from yeti.connectors.base import Refused, ToolResult
from yeti.daily import Through
from yeti.gate import AFTER_READ
from yeti.home_routines import HomeRoutines, RoutineDef, describe
from yeti.policy import Call

TOOLS = {
    "list": "GetRoutines",
    "save": "ProposeRoutine",
    "pause": "PauseRoutine",
    "resume": "ResumeRoutine",
    "run": "RunRoutine",
    "delete": "DeleteRoutine",
}


async def card_of(routines: HomeRoutines, user: User, approval) -> dict:
    """What Chat shows to be signed: read from the stored approval, never from the model's words."""
    approver = await routines.st.users.by_id(approval.approver_id)
    return {
        "kind": "routine",
        "approval_id": str(approval.id),
        "routine_id": approval.action["input"]["routine_id"],
        "mine": approval.approver_id == user.id,
        "approver": approver.called if approver else "",
        "summary": approval.summary,
        "definition": approval.action["input"]["definition"],
        "expires_at": approval.expires_at.isoformat(),
    }


async def act(
    routines: HomeRoutines,
    user: User,
    action: str,
    name: str,
    definition,
    turn_id,
    read: bool,
    show: Callable[[dict], None],
) -> ToolResult:
    mine = await routines.store.of(user.id)
    if action == "list":
        said = [f"{describe(RoutineDef.model_validate(r.definition))}"
                f"{'' if r.enabled else ' (off)'}" for r in mine]  # fmt: skip
        return ToolResult(" ".join(said) or "No routines yet.", False)
    wanted = (definition.name if definition else name or "").strip().lower()
    found = next((r for r in mine if r.definition["name"].lower() == wanted), None)
    if action == "save":
        if definition is None:
            raise Refused("Say when it runs and what it does.")
        approval, _ = await routines.propose(
            user,
            definition,
            found.id if found else await routines.waiting_id(user, wanted),
            turn_id,
            warning=AFTER_READ if read else "",
        )
        show(await card_of(routines, user, approval))
        own = approval.approver_id == user.id
        where = "a card here" if own else "the approver's approvals"
        return ToolResult(
            f"Not saved yet. It is waiting in {where} until it is signed there with Face ID or a "
            f"passkey: {approval.summary}",
            False,
        )
    if found is None:
        raise Refused("You have no routine called that.")
    fake = False
    if action == "run":
        fake = await routines.run_now(found)
    elif action == "delete":
        await routines.delete(found)
    else:
        await routines.set_enabled(found, action == "resume")
    done = {"run": "Ran", "delete": "Deleted", "pause": "Paused", "resume": "Switched on"}[action]
    return ToolResult(f"{done} “{found.definition['name']}”.", fake)


def register(
    agent: Agent,
    routines: HomeRoutines,
    user: User,
    through: Through,
    turn_id,
    read: Callable[[], bool],
    show: Callable[[dict], None],
) -> None:
    @agent.tool_plain(
        name="routines",
        description=(
            "Home routines: lights, switches and scenes on a trigger. action is list, save, pause, "
            "resume, run or delete. save needs `definition` with the exact device names; a later "
            "step takes `at` (HH:MM) and a fade takes `over_minutes`. pause, resume, run and "
            "delete need `name`. Saving only asks: you cannot approve it."
        ),
    )
    async def routine_tool(
        action: Literal["list", "save", "pause", "resume", "run", "delete"],
        name: str | None = None,
        definition: RoutineDef | None = None,
    ) -> str:
        call = Call(
            "routines",
            TOOLS[action],
            {"name": name, "definition": definition.model_dump() if definition else None},
        )
        return await through(
            call, lambda: act(routines, user, action, name, definition, turn_id, read(), show)
        )
