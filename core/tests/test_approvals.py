"""The exactly-once rule at the service level, where the race can be forced.

Every caller reads the approval as "pending" before anyone claims it, so only the atomic claim
stands between a double tap and a double run. Postgres does that with one UPDATE ... WHERE
status = 'pending' (see access.PgAccess.claim); here MemoryAccess.claim has no await inside.
"""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.conftest import MemoryUsers
from tests.memory import Clock, MemoryAccess
from yeti.approvals import APPROVAL_MINUTES, ApprovalError, ApprovalService, BadProof
from yeti.auth import User
from yeti.connectors.base import NeedsApproval, ToolResult

OWNER = User(uuid4(), "Arnav", "owner")
MARCO = User(uuid4(), "Marco", "flatmate")
NEED = NeedsApproval(
    "Home Assistant: HassTurnOn garage lights",
    {"server": "home-assistant", "tool": "HassTurnOn", "input": {"name": "garage lights"}},
)


class SlowReads(MemoryAccess):
    """Every read yields to the loop, so concurrent callers all see the same stale 'pending'."""

    async def get_approval(self, approval_id):
        await asyncio.sleep(0)
        return await super().get_approval(approval_id)


class AlwaysValid:
    async def verify(self, decider, approval, decision, proof):
        await asyncio.sleep(0)
        return uuid4()


class Refuses:
    async def verify(self, decider, approval, decision, proof):
        raise BadProof


def service(clock=None, verifier=None):
    users = MemoryUsers()
    users.users = {OWNER.id: OWNER, MARCO.id: MARCO}
    access = SlowReads(users)
    ran: list = []

    async def execute(action, approval_id, turn_id):
        await asyncio.sleep(0)
        ran.append((action, approval_id))
        return ToolResult("done", fake=False)

    svc = ApprovalService(
        access, users, execute, {"passkey": verifier or AlwaysValid()}, clock or Clock()
    )
    return svc, access, ran


async def asked(svc):
    return await svc.request(MARCO, OWNER, "shared_house", uuid4(), NEED)


PROOF = {"kind": "passkey"}


async def test_ten_taps_at_once_run_the_stored_action_exactly_once():
    svc, access, ran = service()
    approval = await asked(svc)
    results = await asyncio.gather(
        *[svc.decide(OWNER, approval.id, "approve", PROOF) for _ in range(10)]
    )
    assert [r.ran for r in results].count(True) == 1
    assert len(ran) == 1 and ran[0][0] == NEED.action  # exactly what was stored
    assert {r.approval.status for r in results} == {"approved"}
    assert [c["result"] for c in access.calls] == ["ok"]


async def test_approve_and_reject_at_once_one_wins_and_a_reject_never_runs():
    svc, _, ran = service()
    approval = await asked(svc)
    results = await asyncio.gather(
        svc.decide(OWNER, approval.id, "reject", PROOF),
        svc.decide(OWNER, approval.id, "approve", PROOF),
    )
    assert len({r.approval.status for r in results}) == 1  # both see the winner's decision
    assert len(ran) == (1 if results[0].approval.status == "approved" else 0)


async def test_a_restart_changes_nothing_because_the_state_is_in_the_store():
    svc, access, ran = service()
    approval = await asked(svc)
    await svc.decide(OWNER, approval.id, "approve", PROOF)
    reborn = ApprovalService(
        access, access.users, svc._execute, {"passkey": AlwaysValid()}, Clock()
    )
    again = await reborn.decide(OWNER, approval.id, "approve", PROOF)
    assert again.ran is False and len(ran) == 1


async def test_an_approval_expires_after_ten_minutes_and_then_never_runs():
    clock = Clock()
    svc, access, ran = service(clock)
    approval = await asked(svc)
    assert approval.expires_at == clock() + timedelta(minutes=APPROVAL_MINUTES)
    clock.advance(minutes=APPROVAL_MINUTES, seconds=1)
    assert await svc.waiting(OWNER) == []
    late = await svc.decide(OWNER, approval.id, "approve", PROOF)
    assert late.approval.status == "expired" and late.ran is False and ran == []


async def test_it_expires_while_the_signature_is_being_checked():
    clock = Clock()

    class Slow:
        async def verify(self, decider, approval, decision, proof):
            clock.advance(minutes=APPROVAL_MINUTES, seconds=1)  # the tap came in at the last second
            return uuid4()

    svc, _, ran = service(clock, Slow())
    approval = await asked(svc)
    late = await svc.decide(OWNER, approval.id, "approve", PROOF)
    assert late.ran is False and ran == []
    assert late.approval.status in ("pending", "expired")  # never "approved"


async def test_a_bad_signature_changes_nothing():
    svc, access, ran = service(verifier=Refuses())
    approval = await asked(svc)
    with pytest.raises(ApprovalError) as err:
        await svc.decide(OWNER, approval.id, "approve", PROOF)
    assert err.value.status == 403 and ran == []
    assert access.approvals[approval.id].status == "pending"  # it can still be approved properly


async def test_an_unknown_kind_of_proof_is_refused():
    svc, _, ran = service()
    approval = await asked(svc)
    with pytest.raises(ApprovalError) as err:
        await svc.decide(OWNER, approval.id, "approve", {"kind": "voice"})
    assert err.value.status == 400 and ran == []


async def test_the_asker_cannot_decide_and_neither_can_a_stranger_or_a_guest():
    svc, _, ran = service()
    approval = await asked(svc)
    for who in (MARCO, User(uuid4(), "Pat", "partner"), User(None, "Jess", "guest")):
        with pytest.raises(ApprovalError) as err:
            await svc.decide(who, approval.id, "approve", PROOF)
        assert err.value.status == 403
    assert ran == []


async def test_an_action_that_became_forbidden_or_not_allowed_is_not_run_after_approval():
    svc, access, ran = service()
    stored = NeedsApproval("x", {"server": "tesla", "tool": "unlock", "input": {}})
    approval = await svc.request(OWNER, OWNER, "own", uuid4(), stored)
    done = await svc.decide(OWNER, approval.id, "approve", PROOF)
    assert ran == [] and done.approval.outcome == "failed" and "never" in done.approval.result
    # and a person who has since lost access can't have an old approval run on their behalf
    flat = await svc.request(
        MARCO,
        OWNER,
        "homelab",
        uuid4(),
        NeedsApproval("y", {"server": "homelab-ops", "tool": "restart", "input": {}}),
    )
    again = await svc.decide(OWNER, flat.id, "approve", PROOF)
    assert ran == [] and again.approval.result == "You don't have access to that."
    assert [c["result"] for c in access.calls] == ["denied", "denied"]


async def test_a_grant_covers_its_own_area_and_nothing_else():
    svc, access, _ = service()
    priya = User(uuid4(), "Priya", "partner")
    access.users.users[priya.id] = priya
    approval = await svc.request(MARCO, OWNER, "shared_house", uuid4(), NEED, area="house_devices")
    assert approval.area == "house_devices"
    for area, sees in (("house_devices", True), ("shared_calendar", False), ("homelab", False)):
        access.grants[priya.id] = {area}
        assert (await svc.waiting(priya) != []) is sees


async def test_a_start_up_sweep_interrupts_an_unfinished_action_and_never_reruns_it():
    svc, access, ran = service()
    approval = await asked(svc)
    await access.claim(approval.id, "approved", OWNER.id, None, svc.now())  # died before it ran
    assert await svc.sweep() == 1
    assert access.approvals[approval.id].outcome == "interrupted"
    assert await svc.sweep() == 0 and ran == []
    again = await svc.decide(OWNER, approval.id, "approve", PROOF)
    assert again.ran is False and ran == []


async def test_the_asker_is_told_once_about_what_did_not_run_or_expired():
    clock = Clock()
    svc, access, _ = service(clock)
    stuck = await asked(svc)
    await access.claim(stuck.id, "approved", OWNER.id, None, clock())
    await svc.sweep()
    lapsed = await asked(svc)
    clock.advance(minutes=APPROVAL_MINUTES, seconds=1)
    told = await svc.notices(MARCO)
    assert "That didn't run; ask again if you still want it." in told
    assert f"The approval for “{lapsed.summary}” expired" in told
    assert await svc.notices(MARCO) == ""  # said once
    assert await svc.notices(OWNER) == ""  # and only to the asker
