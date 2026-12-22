"""An approval asked for in Discord ends where it was asked: a fixed phrase in the channel, or the
words by DM when the request was private or made in a DM. Nothing else ever goes to a channel."""

from uuid import uuid4

from tests.conftest import MemoryUsers
from tests.memory import Clock, MemoryAccess
from yeti.approvals import APPROVAL_MINUTES, ApprovalService, BadProof
from yeti.auth import User
from yeti.connectors.base import NeedsApproval, Refused, ToolResult
from yeti.discord_out import PHRASES, MemoryOrigins, Outcomes
from yeti.outbox import REPLY, MemoryOutbox, Outbox

OWNER = User(uuid4(), "Arnav", "owner")
MARCO = User(uuid4(), "Marco", "flatmate", discord_id="222")
SUMMARY = "Home Assistant: HassTurnOn garage lights"
NEED = NeedsApproval(
    SUMMARY, {"server": "home-assistant", "tool": "HassTurnOn", "input": {"name": "garage lights"}}
)
PROOF = {"kind": "passkey"}
CHANNEL, MESSAGE = "9001", "7001"


class Signs:
    async def verify(self, decider, approval, decision, proof):
        return uuid4()


def world(execute=None):
    clock = Clock()
    users = MemoryUsers()
    users.users = {OWNER.id: OWNER, MARCO.id: MARCO}

    async def run(action, approval_id, turn_id):
        return ToolResult("The garage lights are on.", fake=False)

    svc = ApprovalService(MemoryAccess(users), users, execute or run, {"passkey": Signs()}, clock)
    outbox = Outbox(MemoryOutbox(), users, clock, owner_discord_id="111")
    outcomes = Outcomes(MemoryOrigins(), outbox, clock)
    svc.on_closed = outcomes.closed
    return svc, outcomes, outbox, clock


async def asked(svc, outcomes, *, dm=False, turn=None, user=MARCO):
    turn = turn or uuid4()
    approval = await svc.request(user, OWNER, "shared_house", turn, NEED)
    await outcomes.remember(turn, user.id, CHANNEL, MESSAGE, dm)
    return approval


def rows(outbox):
    return outbox.store.rows


async def test_an_approved_action_posts_a_fixed_phrase_under_the_request_in_the_channel():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    (row,) = rows(outbox)
    assert row["kind"] == REPLY and row["body"] == PHRASES["ran"]
    assert (row["channel_id"], row["reply_to_id"]) == (CHANNEL, MESSAGE)


async def test_a_channel_outcome_never_has_the_summary_a_tool_the_result_or_a_name():
    svc, outcomes, outbox, _ = world()
    for decision in ("approve", "reject"):
        a = await asked(svc, outcomes)
        await svc.decide(OWNER, a.id, decision, PROOF)
    for row in rows(outbox):
        said = row["body"].lower()
        for secret in ("garage", "hass", "home assistant", "lights", "marco", "arnav"):
            assert secret not in said


async def test_a_rejected_approval_says_so_in_the_channel():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "reject", PROOF)
    assert [r["body"] for r in rows(outbox)] == [PHRASES["rejected"]]


async def test_an_approved_action_that_fails_says_it_failed():
    async def broken(action, approval_id, turn_id):
        raise Refused("The garage door is jammed.")

    svc, outcomes, outbox, _ = world(broken)
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    (row,) = rows(outbox)
    assert row["body"] == PHRASES["failed"] and "jammed" not in row["body"]


async def test_an_approval_nobody_decides_expires_and_the_worker_tells_the_channel():
    svc, outcomes, outbox, clock = world()
    await asked(svc, outcomes)
    assert await svc.expire_lapsed() == 0 and rows(outbox) == []  # not yet
    clock.advance(minutes=APPROVAL_MINUTES, seconds=1)
    assert await svc.expire_lapsed() == 1
    assert [r["body"] for r in rows(outbox)] == [PHRASES["expired"]]
    assert await svc.expire_lapsed() == 0  # told once


async def test_a_late_tap_on_a_stale_approval_expires_it_once_and_tells_the_channel_once():
    svc, outcomes, outbox, clock = world()
    a = await asked(svc, outcomes)
    clock.advance(minutes=APPROVAL_MINUTES, seconds=1)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    await svc.expire_lapsed()
    assert [r["body"] for r in rows(outbox)] == [PHRASES["expired"]]


async def test_a_request_made_in_a_dm_gets_its_outcome_by_dm_with_the_words():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes, dm=True)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    (row,) = rows(outbox)
    assert row["kind"] == "discord_dm" and row["channel_id"] is None
    assert SUMMARY in row["body"] and "The garage lights are on." in row["body"]
    (sent,) = await outbox.pending("111")
    assert sent["discord_id"] == "222" and sent["channel_id"] is None


async def test_the_channel_and_message_ids_are_deleted_with_the_outbox_row():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    assert outcomes.origins.rows == {}  # taken when the row was made
    (sent,) = await outbox.pending("111")
    assert (sent["channel_id"], sent["reply_to_id"]) == (CHANNEL, MESSAGE)
    assert await outbox.ack(rows(outbox)[0]["id"])
    assert (rows(outbox)[0]["channel_id"], rows(outbox)[0]["reply_to_id"]) == (None, None)


async def test_a_reply_discord_cannot_post_is_failed_and_loses_its_ids_too():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    (sent,) = await outbox.pending("111")
    failed = await outbox.fail(rows(outbox)[0]["id"])
    assert failed["kind"] == REPLY and sent["id"] == str(failed["id"])
    assert rows(outbox)[0]["channel_id"] is None


async def test_a_reply_goes_to_the_bot_with_no_person_attached():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    await svc.decide(OWNER, a.id, "approve", PROOF)
    (sent,) = await outbox.pending(None)  # even with no owner Discord id set
    assert sent["kind"] == REPLY and sent["discord_id"] is None


async def test_an_approval_that_did_not_come_from_discord_queues_nothing():
    svc, outcomes, outbox, _ = world()
    a = await svc.request(MARCO, OWNER, "shared_house", uuid4(), NEED)  # no origin recorded
    await svc.decide(OWNER, a.id, "approve", PROOF)
    assert rows(outbox) == []


async def test_an_origin_recorded_for_someone_else_is_ignored():
    svc, outcomes, outbox, _ = world()
    turn = uuid4()
    a = await svc.request(MARCO, OWNER, "shared_house", turn, NEED)
    await outcomes.remember(turn, OWNER.id, CHANNEL, MESSAGE, False)  # not the asker's
    await svc.decide(OWNER, a.id, "approve", PROOF)
    assert rows(outbox) == []


async def test_double_taps_queue_one_outcome():
    svc, outcomes, outbox, _ = world()
    a = await asked(svc, outcomes)
    for _ in range(3):
        await svc.decide(OWNER, a.id, "approve", PROOF)
    assert len(rows(outbox)) == 1


async def test_a_wrong_signature_queues_nothing_and_the_approval_can_still_be_decided():
    class Refuses:
        async def verify(self, *a):
            raise BadProof

    svc, outcomes, outbox, _ = world()
    svc.verifiers["passkey"] = Refuses()
    a = await asked(svc, outcomes)
    try:
        await svc.decide(OWNER, a.id, "approve", PROOF)
    except Exception:  # noqa: BLE001
        pass
    assert rows(outbox) == [] and len(outcomes.origins.rows) == 1


async def test_a_discord_that_is_down_does_not_undo_the_decision():
    svc, outcomes, outbox, _ = world()

    async def broken(*a, **k):
        raise OSError("outbox down")

    outbox.reply = broken
    a = await asked(svc, outcomes)
    done = await svc.decide(OWNER, a.id, "approve", PROOF)
    assert done.ran and done.approval.status == "approved"


async def test_origins_older_than_two_days_are_purged():
    svc, outcomes, _, clock = world()
    await asked(svc, outcomes)
    clock.advance(hours=25)
    assert await outcomes.purge(clock()) == 0  # a routine can wait a day
    clock.advance(hours=24)
    assert await outcomes.purge(clock()) == 1 and outcomes.origins.rows == {}


def test_every_phrase_is_short_and_fixed():
    for words in PHRASES.values():
        assert "{" not in words and len(words) < 60
