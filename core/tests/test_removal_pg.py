"""The purge's last step on real Postgres: the name leaves approvals, the command log and invites.

Skipped without DATABASE_TEST_URL (a migrated scratch database). It deletes what it makes.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from yeti.access import PgAccess
from yeti.removal import without_name

URL = os.environ.get("DATABASE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set DATABASE_TEST_URL to run against Postgres")


@pytest.fixture
async def house():
    asyncpg = pytest.importorskip("asyncpg")
    pool = await asyncpg.create_pool(URL, min_size=1, max_size=2)
    made: list = []

    async def person(name):
        made.append(uuid4())
        await pool.execute(
            "INSERT INTO users (id, display_name, role) VALUES ($1, $2, 'flatmate')", made[-1], name
        )
        return made[-1]

    async def said(user_id, text):
        """A turn with a tool call and an approval, all naming somebody in `text`."""
        conversation, turn, card = uuid4(), uuid4(), uuid4()
        await pool.execute(
            "INSERT INTO conversations (id, user_id, channel) VALUES ($1, $2, 'web')",
            conversation,
            user_id,
        )
        await pool.execute(
            "INSERT INTO turns (id, conversation_id, user_id, channel, input_text, reply_text,"
            " status) VALUES ($1, $2, $3, 'web', $4, $4, 'ok')",
            turn,
            conversation,
            user_id,
            text,
        )
        await pool.execute(
            "INSERT INTO approvals (id, turn_id, requested_by, approver_id, summary, action,"
            " status, expires_at) VALUES ($1, $2, $3, $3, $4, $5::jsonb, 'expired', $6)",
            card,
            turn,
            user_id,
            text,
            json.dumps({"server": "email", "tool": "SendEmail", "input": {"body": text}}),
            datetime.now(UTC) + timedelta(hours=1),
        )
        await pool.execute(
            "INSERT INTO tool_calls (id, turn_id, server, tool, risk, input, result,"
            " output_summary, approval_id)"
            " VALUES ($1, $2, 'email', 'SendEmail', 'sensitive', $3::jsonb, 'ok', $4, $5)",
            uuid4(),
            turn,
            json.dumps({"body": text}),
            text,
            card,
        )
        return turn

    async def read(turn):
        return await pool.fetchrow(
            "SELECT t.input_text, t.reply_text, a.summary, a.action::text, c.input::text,"
            " c.output_summary FROM turns t JOIN approvals a ON a.turn_id = t.id"
            " JOIN tool_calls c ON c.turn_id = t.id WHERE t.id = $1",
            turn,
        )

    yield pool, PgAccess(pool), person, said, read
    await pool.execute(
        "DELETE FROM tool_calls WHERE turn_id IN (SELECT id FROM turns WHERE user_id = ANY($1))",
        made,
    )
    await pool.execute("DELETE FROM approvals WHERE requested_by = ANY($1)", made)
    await pool.execute("DELETE FROM conversations WHERE user_id = ANY($1)", made)
    await pool.execute("DELETE FROM invites WHERE created_by = ANY($1)", made)
    await pool.execute("DELETE FROM users WHERE id = ANY($1)", made)
    await pool.close()


async def test_a_purged_persons_name_leaves_approvals_the_command_log_and_invites(house):
    pool, access, person, said, read = house
    name = f"Zed{uuid4().hex[:6]}"
    gone, other = await person(name), await person("Someone else")
    theirs = await said(gone, f"email {name} about {name}'s keys")
    about = await said(other, f"tell {name} the bins are out, not {name}ko")
    cancelled = await access.add_invite(
        name, "guest", [], datetime.now(UTC) + timedelta(hours=1), other
    )
    assert await access.cancel_invite(cancelled, datetime.now(UTC))
    await pool.execute(
        "INSERT INTO notices (id, user_id, kind, summary) VALUES ($1, $2, 'approval', $3)",
        uuid4(),
        other,
        f"Approval needed: remove {name}",
    )
    await access.purge_person(gone)
    assert (
        await pool.fetchval("SELECT summary FROM notices WHERE user_id = $1", other)
        == "Approval needed: remove a former member"
    )
    for turn in (theirs, about):
        row = await read(turn)
        assert all("a former member" in value for value in row), row
        assert not any(f"{name} " in value or f"{name}'" in value for value in row), row
        assert json.loads(row["action"])["tool"] == "SendEmail"
    assert f"{name}ko" in (await read(about))["input_text"]  # a whole word only
    assert (
        await pool.fetchval("SELECT display_name FROM invites WHERE id = $1", cancelled)
        == "a former member"
    )


async def test_a_name_someone_else_has_is_changed_only_on_the_removed_persons_own_rows(house):
    _, access, person, said, read = house
    name = f"Sam{uuid4().hex[:6]}"
    gone, namesake = await person(name), await person(name)
    theirs, others = await said(gone, f"I am {name}"), await said(namesake, f"I am {name}")
    await access.purge_person(gone)
    assert (await read(theirs))["input_text"] == "I am a former member"
    assert (await read(others))["input_text"] == f"I am {name}"


async def test_an_open_invite_with_the_name_keeps_it(house):
    pool, access, person, said, read = house
    name = f"Kim{uuid4().hex[:6]}"
    gone, other = await person(name), await person("Someone else")
    about = await said(other, f"ask {name}")
    later = datetime.now(UTC) + timedelta(hours=1)
    waiting = await access.add_invite(name, "guest", [], later, other)
    await access.purge_person(gone)
    kept = await pool.fetchval("SELECT display_name FROM invites WHERE id = $1", waiting)
    assert kept == name and (await read(about))["input_text"] == f"ask {name}"


def test_without_name_touches_values_not_keys():
    given = {"Marco": "Marco, marcos", "list": ["ask Marco"]}
    assert without_name(given, "Marco") == {
        "Marco": "a former member, marcos",
        "list": ["ask a former member"],
    }


@pytest.mark.parametrize("namesake", [False, True])
async def test_an_undo_still_waiting_loses_the_name_when_the_purge_runs(house, namesake):
    pool, access, person, _, _ = house
    name = f"Ari{uuid4().hex[:6]}"
    gone, owner = await person(name), await person(name if namesake else "Someone else")
    card = uuid4()
    given = json.dumps({"person_id": str(gone), "user_id": str(owner), "display_name": name})
    summary = f"Undo removing {name} (they get their access back)"
    await pool.execute(
        "INSERT INTO approvals (id, requested_by, approver_id, summary, action, status, expires_at)"
        " VALUES ($1, $2, $2, $3, $4::jsonb, 'pending', $5)",
        card,
        owner,
        summary,
        f'{{"server": "people", "tool": "restore_person", "input": {given}}}',
        datetime.now(UTC) + timedelta(hours=1),
    )
    await pool.execute(
        "INSERT INTO tool_calls (id, server, tool, risk, input, result, output_summary,"
        " approval_id) VALUES ($1, 'people', 'restore_person', 'sensitive', $2::jsonb,"
        " 'pending_approval', $3, $4)",
        uuid4(),
        given,
        summary,
        card,
    )
    await access.purge_person(gone)
    row = await pool.fetchrow(
        "SELECT a.summary, a.action::text, a.status, c.input::text, c.output_summary"
        " FROM approvals a JOIN tool_calls c ON c.approval_id = a.id WHERE a.id = $1",
        card,
    )
    await pool.execute("DELETE FROM tool_calls WHERE approval_id = $1", card)
    assert not any(name in value for value in row.values()), row
    assert row["status"] == "pending"  # running it says there is nothing to undo
    assert json.loads(row["action"])["input"]["person_id"] == str(gone)


async def test_a_purge_clears_the_pages_under_their_turns_and_the_name_under_others(house):
    pool, access, person, said, _ = house
    name = f"Ari{uuid4().hex[:6]}"
    gone, other = await person(name), await person("Someone else")
    theirs, others = await said(gone, f"search {name}"), await said(other, f"about {name}")
    page = json.dumps([{"title": f"{name} at work", "url": "https://example.com/a"}])
    for turn in (theirs, others):
        await pool.execute("UPDATE turns SET sources = $2::jsonb WHERE id = $1", turn, page)
    mixed = json.dumps([
        {"title": "fine", "url": "https://example.com/fine"},
        {"title": "a page", "url": f"https://example.com/{name}-Polo"},
    ])  # fmt: skip
    third = await said(other, "a link")
    await pool.execute("UPDATE turns SET sources = $2::jsonb WHERE id = $1", third, mixed)
    await access.purge_person(gone)
    read = "SELECT sources::text FROM turns WHERE id = $1"
    assert await pool.fetchval(read, theirs) == "[]"
    assert name not in await pool.fetchval(read, others)
    # an address is not rewritten into a dead one: the link that holds the name goes
    assert json.loads(await pool.fetchval(read, third)) == [
        {"title": "fine", "url": "https://example.com/fine"}
    ]
