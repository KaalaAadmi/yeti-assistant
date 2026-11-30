"""The gate: every tool call in a chat turn goes through `Gate.run`. Nothing calls a connector
around it. It checks the policy, runs the call, turns NeedsApproval into an approval, and writes
the call to the command log whatever happens."""

import time
from collections.abc import Awaitable, Callable
from uuid import UUID

from yeti import policy
from yeti.approvals import ApprovalService
from yeti.auth import User
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, Risk, ToolResult
from yeti.policy import Call


class Denied(Refused):
    """The policy said no. The message is what the person is told."""


class Pending(Exception):
    """The call waits for an approval. `reply` is what the person is told."""

    def __init__(self, reply: str):
        super().__init__(reply)
        self.reply = reply


def waiting_reply(asker: User, approver: User) -> str:
    own = approver.id == asker.id
    who = "your approval" if own else f"{approver.display_name}'s approval"
    where = "Open Approvals in the app." if own else "I've put it in their app."
    return f"That needs {who}. {where} I haven't done it."


class Gate:
    def __init__(self, approvals: ApprovalService, users):
        self.approvals, self.users = approvals, users

    async def run(
        self,
        user: User,
        turn_id: UUID,
        call: Call,
        connector_call: Callable[[], Awaitable[ToolResult]],
    ) -> ToolResult:
        store = self.approvals.store
        risk = policy.risk_of(call)
        verdict = policy.decide(user, call, risk)
        if verdict.verdict == "deny":
            await store.log_call(turn_id, call, risk, "denied", verdict.reason, 0, None)
            raise Denied(verdict.reason)
        started = time.monotonic()

        def ms() -> int:
            return int((time.monotonic() - started) * 1000)

        try:
            result = await connector_call()
        except NeedsApproval as need:
            await self._ask(user, turn_id, call, need, ms())
            raise  # not reached: _ask always raises
        except Refused as err:
            await store.log_call(turn_id, call, risk, "denied", str(err), ms(), None)
            raise
        except ConnectorError as err:
            await store.log_call(turn_id, call, risk, "error", str(err), ms(), None)
            raise
        await store.log_call(turn_id, call, risk, "ok", result.text[:500], ms(), None)
        return result

    async def _ask(self, user: User, turn_id: UUID, call: Call, need: NeedsApproval, ms: int):
        store = self.approvals.store
        ask = policy.decide(user, call, Risk.SENSITIVE, own=need.own)
        owner = await self.users.by_role("owner")
        if ask.verdict != "ask" or owner is None:
            reason = ask.reason or "There is nobody who can approve that."
            await store.log_call(turn_id, call, Risk.SENSITIVE, "denied", reason, ms, None)
            raise Denied(reason)
        approver = policy.approver_of(user, owner, ask.category)
        approval = await self.approvals.request(
            user, approver, ask.category, turn_id, need, area=ask.area
        )
        await store.log_call(
            turn_id, call, Risk.SENSITIVE, "pending_approval", need.summary[:500], ms, approval.id
        )
        raise Pending(waiting_reply(user, approver))
