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
    """The call waits for an approval. `reply` is what the person is told, `spoken` what is said
    aloud on voice."""

    def __init__(self, reply: str, spoken: str = ""):
        super().__init__(reply)
        self.reply, self.spoken = reply, spoken


def waiting_reply(asker: User, approver: User) -> str:
    own = approver.id == asker.id
    who = "your approval" if own else f"{approver.display_name}'s approval"
    where = "Open Approvals in the app." if own else "I've put it in their app."
    return f"That needs {who}. {where} I haven't done it."


def waiting_spoken(asker: User, approver: User) -> str:
    """The same message for the ear: two sentences, and no approving by voice."""
    if approver.id == asker.id:
        return "That needs your approval. It's in your app."
    return f"That needs {approver.display_name}'s approval. I've sent them the details."


# Added to the approval card when the model had read a tool result before it asked. A tool result
# can carry an instruction (a web page, a note, an email), so the approver is told the request is
# YETI's, not necessarily the person's.
AFTER_READ = " (YETI chose this after reading a tool result; it may not be what the person asked)"
AFTER_WEB_SUMMARY = "YETI chose this after reading a web page"
# A held call is replayed from the action stored with the approval. Only these servers' tool inputs
# hold everything the executor needs (and `policy.REPLAYABLE_TOOLS`), so any other write is refused
# after a web read.
REPLAYABLE = frozenset({"home-assistant", "email"})
AFTER_WEB_REFUSAL = (
    "I read a web page just now, so I won't do that in the same breath. Ask me again on its own."
)


class Gate:
    def __init__(self, approvals: ApprovalService, users):
        self.approvals, self.users = approvals, users

    async def run(
        self,
        user: User,
        turn_id: UUID,
        call: Call,
        connector_call: Callable[[], Awaitable[ToolResult]],
        after_read: bool = False,
        after_web: bool = False,
        precheck: Callable[[], Awaitable[None]] | None = None,
        said_links: set[str] | frozenset[str] = frozenset(),
    ) -> ToolResult:
        """`precheck` raises Refused for a call the connector would never run. It is used only
        when the web taint rule holds a call, so a forbidden call stays refused."""
        store = self.approvals.store
        risk = policy.risk_of(call)
        verdict = policy.decide(user, call, risk)
        if verdict.verdict == "deny":
            await store.log_call(turn_id, call, risk, "denied", verdict.reason, 0, None)
            raise Denied(verdict.reason)

        started = time.monotonic()

        def ms() -> int:
            return int((time.monotonic() - started) * 1000)

        # The taint rule: once a turn has read web content, every tool call after it that isn't
        # a read becomes an approval, even ones that are normally just write.
        # One exception (Q67): a buy check of a link they typed themselves this turn. It only asks
        # the Engine for an opinion; a link from a page, a tool result or memory stays held.
        own_link = (call.server, call.tool) == ("wardrobe", "BuyCheck") and call.input.get(
            "url"
        ) in said_links
        if after_web and risk != Risk.READ and not own_link:
            if call.server not in REPLAYABLE and (call.server, call.tool) not in (
                policy.REPLAYABLE_TOOLS
            ):
                await store.log_call(turn_id, call, risk, "denied", AFTER_WEB_REFUSAL, ms(), None)
                raise Denied(AFTER_WEB_REFUSAL)
            if precheck:
                try:
                    await precheck()
                except ConnectorError as err:
                    await store.log_call(turn_id, call, risk, "denied", str(err), ms(), None)
                    raise
            action = {"server": call.server, "tool": call.tool, "input": call.input}
            need = NeedsApproval(
                summary=AFTER_WEB_SUMMARY, action=action, own=policy.is_own(user, call)
            )
            await self._ask(user, turn_id, call, need, ms(), after_read=False, after_web=True)
            raise  # not reached: _ask always raises

        try:
            result = await connector_call()
        except NeedsApproval as need:
            await self._ask(
                user, turn_id, call, need, ms(), after_read=after_read, after_web=after_web
            )
            raise  # not reached: _ask always raises
        except Refused as err:
            await store.log_call(turn_id, call, risk, "denied", str(err), ms(), None)
            raise
        except ConnectorError as err:
            await store.log_call(turn_id, call, risk, "error", str(err), ms(), None)
            raise
        kept = result.logged if result.logged is not None else result.text[:500]
        await store.log_call(turn_id, call, risk, "ok", kept, ms(), None)
        return result

    async def _ask(
        self,
        user: User,
        turn_id: UUID,
        call: Call,
        need: NeedsApproval,
        ms: int,
        after_read: bool = False,
        after_web: bool = False,
    ):
        store = self.approvals.store
        ask = policy.decide(user, call, Risk.SENSITIVE, own=need.own)
        owner = await self.users.by_role("owner")
        if ask.verdict != "ask" or owner is None:
            reason = ask.reason or "There is nobody who can approve that."
            await store.log_call(turn_id, call, Risk.SENSITIVE, "denied", reason, ms, None)
            raise Denied(reason)
        approver = policy.approver_of(user, owner, ask.category)
        if after_web:
            summary = AFTER_WEB_SUMMARY
        elif after_read:
            summary = need.summary + AFTER_READ
        else:
            summary = None
        approval = await self.approvals.request(
            user, approver, ask.category, turn_id, need, area=ask.area, summary=summary
        )
        log_summary = (summary or need.summary)[:500]
        await store.log_call(
            turn_id, call, Risk.SENSITIVE, "pending_approval", log_summary, ms, approval.id
        )
        raise Pending(waiting_reply(user, approver), waiting_spoken(user, approver))
