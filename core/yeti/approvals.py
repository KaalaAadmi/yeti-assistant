"""Approvals: a sensitive call becomes a stored action that one person approves on their own device.

Exactly once. `ApprovalStore.claim` is one atomic "pending to decided" step. Only the call that wins
it runs the stored action, so a double tap, a retry or a restart finds the approval already decided
and returns the first result. The approval id is the idempotency key (TRD "Safe retries").
"""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, Refused, Risk, ToolResult
from yeti.live import Live, MemoryBus
from yeti.policy import Call

log = logging.getLogger(__name__)

APPROVAL_MINUTES = 10
Decision = Literal["approve", "reject"]
# (stored action, approval id, turn id) -> the connector's result
Executor = Callable[[dict, UUID, UUID | None], Awaitable[ToolResult]]


@dataclass(frozen=True)
class Approval:
    id: UUID
    turn_id: UUID | None
    requested_by: UUID | None
    approver_id: UUID | None
    category: str
    summary: str
    action: dict  # exactly {server, tool, input}
    status: str  # pending | approved | rejected | expired
    expires_at: datetime
    area: str | None = None  # the shared-house area, when category is shared_house
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    decided_device: UUID | None = None  # the key that signed the decision (a phone or a passkey)
    outcome: str | None = None  # ran | failed | interrupted, once an approved action has finished
    result: str | None = None  # what the action answered, in words
    told_at: datetime | None = None  # when its asker was told it expired or didn't run


class ApprovalStore(Protocol):
    async def create_approval(self, approval: Approval) -> None: ...
    async def get_approval(self, approval_id: UUID) -> Approval | None: ...
    async def claim(
        self,
        approval_id: UUID,
        status: str,
        decided_by: UUID | None,
        device_id: UUID | None,
        now: datetime,
    ) -> Approval | None:
        """Pending and not expired to `status`, atomically. None when someone else got there."""
        ...

    async def expire(self, approval_id: UUID) -> None: ...
    async def lapse(self, now: datetime) -> list[Approval]:
        """Pending approvals past their time, settled as expired. Each is returned once."""
        ...

    async def set_outcome(self, approval_id: UUID, outcome: str, result: str) -> None: ...
    async def interrupt_unfinished(self) -> int:
        """Approved but never finished, so never to run again. Returns how many."""
        ...

    async def announce(self, asker_id: UUID, now: datetime) -> list[Approval]:
        """This person's approvals that expired or were interrupted and that they haven't been told
        about. Marks them told, once, and settles any lapsed pending one as expired."""
        ...

    async def waiting_for(self, user: User, grants: set[str], now: datetime) -> list[Approval]: ...
    async def grants_of(self, user_id: UUID) -> set[str]: ...
    async def asked_by(self, user_id: UUID, server: str, now: datetime) -> list[Approval]: ...
    async def grantees_of(self, area: str) -> list[UUID]: ...
    async def log_call(
        self,
        turn_id: UUID | None,
        call: Call,
        risk: Risk,
        result: str,
        output_summary: str | None,
        duration_ms: int,
        approval_id: UUID | None,
    ) -> None: ...


class UserLookup(Protocol):
    async def by_id(self, user_id: UUID) -> User | None: ...


class BadProof(Exception):
    """The proof of a decision did not check out."""


class Verifier(Protocol):
    """Checks that the decision was signed by the decider's own registered device. Returns the
    device id. Milestone 12 adds a phone device-key verifier next to the passkey one."""

    async def verify(
        self, decider: User, approval: Approval, decision: str, proof: dict
    ) -> UUID | None: ...


class ApprovalError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class Decided:
    approval: Approval
    ran: bool  # True only for the one call that ran the action


class ApprovalService:
    def __init__(
        self,
        store: ApprovalStore,
        users: UserLookup,
        execute: Executor,
        verifiers: dict[str, Verifier],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        live: Live | None = None,
        outbox=None,
    ):
        self.store, self.users, self._execute = store, users, execute
        self.verifiers, self.now = verifiers, now
        self.live = live or Live(MemoryBus())
        self.outbox = outbox
        # told when an approval ends, whoever ended it (`discord_out.Outcomes.closed`)
        self.on_closed: Callable[[Approval], Awaitable] | None = None

    async def request(
        self,
        asker: User,
        approver: User,
        category: str,
        turn_id: UUID | None,
        need,
        area: str | None = None,
        summary: str | None = None,
        minutes: int = APPROVAL_MINUTES,
    ) -> Approval:
        summary = summary or need.summary
        approval = Approval(
            id=uuid4(),
            turn_id=turn_id,
            requested_by=asker.id,
            approver_id=approver.id,
            category=category,
            area=area,
            summary=summary,
            action=need.action,
            status="pending",
            expires_at=self.now() + timedelta(minutes=minutes),
        )
        await self.store.create_approval(approval)
        grantees = await self.store.grantees_of(area) if area else []
        await self.live.emit(
            [approver.id, *(g for g in grantees if g != asker.id)],  # the asker has the reply
            {
                "type": "approval.created",
                "approval_id": str(approval.id),
                "turn_id": str(turn_id) if turn_id else None,
                "category": category,
                "area": area,
                "summary": summary,
                "expires_at": approval.expires_at.isoformat(),
            },
        )
        if self.outbox and approver.id:
            try:
                await self.outbox.notify(
                    approver.id,
                    "approval",
                    approval.id,
                    f"Approval needed: {summary}",
                    action_data={"approval_id": str(approval.id)},
                )
            except Exception:
                log.exception("Could not send approval notice")
        return approval

    async def withdraw(self, asker: User, approval: Approval) -> None:
        """The asker replaced what they asked for. Settled as rejected, so nobody can sign it and
        no "expired" notice follows."""
        won = await self.store.claim(approval.id, "rejected", asker.id, None, self.now())
        if won:
            await self._decided(won, asker)

    async def sweep(self) -> int:
        """At start-up: an approved action that never finished is marked interrupted, and no one
        runs it again."""
        count = await self.store.interrupt_unfinished()
        if count:
            log.warning("%d approved action(s) were interrupted and will not run", count)
        return count

    async def notices(self, asker: User) -> str:
        """What this person is owed the next time they talk to YETI: their approvals that expired
        or never ran. Said once."""
        if asker.id is None:
            return ""
        lines = []
        for a in await self.store.announce(asker.id, self.now()):
            await self._closed(a)
            if a.outcome == "interrupted":
                lines.append(f"That didn't run; ask again if you still want it. ({a.summary})")
            else:
                lines.append(f"The approval for “{a.summary}” expired, so I didn't do it.")
        return "\n".join(lines)

    async def expire_lapsed(self) -> int:
        """The worker, every minute: approvals nobody decided in time end as expired, and the
        place they were asked from is told."""
        done = await self.store.lapse(self.now())
        for a in done:
            await self._closed(a)
        return len(done)

    async def _closed(self, a: Approval) -> None:
        if self.on_closed:
            await self.on_closed(a)

    async def waiting(self, user: User) -> list[Approval]:
        if user.id is None:
            return []
        grants = await self.store.grants_of(user.id)
        rows = await self.store.waiting_for(user, grants, self.now())
        return [a for a in rows if self._may_decide(user, a, grants)]

    async def waiting_count(self, user_id: UUID) -> int:
        """The badge: how many approvals are waiting for this person."""
        user = await self.users.by_id(user_id)
        return len(await self.waiting(user)) if user else 0

    @staticmethod
    def _may_decide(user: User, a: Approval, grants: set[str]) -> bool:
        return policy.can_decide(
            user,
            approver=a.approver_id,
            requested_by=a.requested_by,
            category=a.category,
            area=a.area,
            grants=grants,
        )

    async def yours(self, decider: User, approval_id: UUID) -> Approval:
        """The approval, if this person may decide it (pending or not). Else a 403."""
        approval = await self.store.get_approval(approval_id)
        grants = await self.store.grants_of(decider.id) if decider.id else set()
        if approval is None or not self._may_decide(decider, approval, grants):
            raise ApprovalError(403, "That isn't yours to approve.")
        return approval

    async def decide(
        self, decider: User, approval_id: UUID, decision: Decision, proof: dict
    ) -> Decided:
        approval = await self.yours(decider, approval_id)
        if approval.status == "pending" and approval.expires_at <= self.now():
            await self.store.expire(approval.id)
            approval = replace(approval, status="expired")
            await self._closed(approval)
        if approval.status != "pending":
            return Decided(approval, ran=False)  # decided already: the first result stands

        verifier = self.verifiers.get(str(proof.get("kind")))
        if verifier is None:
            raise ApprovalError(400, "That kind of proof isn't accepted.")
        try:
            device = await verifier.verify(decider, approval, decision, proof)
        except BadProof:
            raise ApprovalError(403, "Your device's signature didn't check out.") from None

        status = "approved" if decision == "approve" else "rejected"
        won = await self.store.claim(approval.id, status, decider.id, device, self.now())
        if won is None:  # lost the race, or it expired while we were checking the signature
            return Decided(await self.store.get_approval(approval.id) or approval, ran=False)
        if status == "rejected":
            await self._decided(won, decider)
            await self._closed(won)
            return Decided(won, ran=False)
        outcome, text = await self._run(won)
        await self.store.set_outcome(won.id, outcome, text)
        won = replace(won, outcome=outcome, result=text)
        await self._decided(won, decider)
        await self._closed(won)
        return Decided(won, ran=True)

    async def _decided(self, a: Approval, decider: User) -> None:
        await self.live.emit(
            [a.requested_by, a.approver_id, decider.id],
            {
                "type": "approval.decided",
                "approval_id": str(a.id),
                "turn_id": str(a.turn_id) if a.turn_id else None,
                "status": a.status,
                "outcome": a.outcome,
            },
        )

    async def _run(self, approval: Approval) -> tuple[str, str]:
        """Run the stored action as stored, after the same policy check every call gets. Returns
        the outcome (`ran` or `failed`) and what to tell people."""
        call = Call(approval.action["server"], approval.action["tool"], approval.action["input"])
        requester = await self.users.by_id(approval.requested_by) if approval.requested_by else None
        verdict = (
            policy.decide(requester, call, policy.risk_of(call))
            if requester
            else policy.Decision("deny", reason=policy.NOT_ALLOWED)
        )
        started = time.monotonic()
        result, text = "ok", ""
        if verdict.verdict == "deny":
            result, text = "denied", verdict.reason
        else:
            try:
                done = await self._execute(approval.action, approval.id, approval.turn_id)
                text = done.render()
            except Refused as err:
                result, text = "denied", str(err)
            except ConnectorError as err:
                result, text = "error", str(err)
        await self.store.log_call(
            approval.turn_id,
            call,
            Risk.SENSITIVE,
            result,
            text[:500],
            int((time.monotonic() - started) * 1000),
            approval.id,
        )
        return ("ran" if result == "ok" else "failed"), text
