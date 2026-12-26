"""Postgres for milestone 2: approvals, the tool-call log, passkeys, people, history and settings.

The one subtle statement is `claim`. It is a single UPDATE that only matches a pending, unexpired
approval, so exactly one of any number of concurrent decisions gets the row back.
"""

import json
from datetime import datetime
from uuid import UUID, uuid4

import asyncpg

from yeti.approvals import Approval
from yeti.auth import User
from yeti.device_keys import PhoneKey
from yeti.device_keys import parse as phone_parse
from yeti.passkeys import Passkey
from yeti.policy import Call
from yeti.removal import without_name

APPROVAL_COLUMNS = (
    "id, turn_id, requested_by, approver_id, category, area, summary, action, status, expires_at,"
    " decided_by, decided_at, decided_device, outcome, result, told_at"
)

# unused, not cancelled, and still in time (the clock follows)
OPEN_INVITE = "used_at IS NULL AND cancelled_at IS NULL AND expires_at >"


def _approval(row: asyncpg.Record) -> Approval:
    return Approval(**{**dict(row), "action": json.loads(row["action"])})


async def _forget_name(conn, person_id: UUID) -> None:
    """Their name in approvals, the command log, notices and invites becomes "a former member". If
    someone else in the house, or invited to it, has a name with this one in it, only rows tied to
    this person's id change: the name alone can't say which of the two is meant.

    shortcut: whole words, as written. A name that is also an ordinary word ("Will") changes that
    word too, and a lower-case mention stays (Q73)."""
    name = await conn.fetchval(
        "SELECT display_name FROM users WHERE id = $1 AND purged_at IS NULL", person_id
    )
    if not name:
        return
    # An Undo still waiting is tied to their id, and is rewritten even when a namesake means the
    # name alone can't be trusted. It stays pending: running it says there is nothing to undo.
    undos = await conn.fetch(
        "UPDATE approvals SET summary = 'Undo removing a former member (their data is deleted)',"
        " action = jsonb_set(action, '{input,display_name}', '\"a former member\"')"
        " WHERE status = 'pending' AND action->>'tool' = 'restore_person'"
        " AND action->'input'->>'person_id' = $1 RETURNING id, summary",
        str(person_id),
    )
    for undo in undos:
        await conn.execute(
            "UPDATE tool_calls SET input = jsonb_set(input, '{display_name}',"
            " '\"a former member\"'), output_summary = $2 WHERE approval_id = $1",
            undo["id"],
            undo["summary"],
        )
    others = await conn.fetch(
        "SELECT display_name FROM users WHERE id <> $1 AND purged_at IS NULL"
        " UNION ALL SELECT display_name FROM invites"
        " WHERE used_at IS NULL AND cancelled_at IS NULL AND expires_at > now()",
        person_id,
    )
    shared = any(without_name(o["display_name"], name) != o["display_name"] for o in others)
    only = person_id if shared else None  # None: every row that has the name

    async def rewrite(
        table: str, columns: tuple[str, ...], where: str, only_if: str = "true"
    ) -> None:
        found = await conn.fetch(
            f"SELECT id, {', '.join(columns)} FROM {table}"
            f" WHERE ($1::uuid IS NULL OR {where}) AND {only_if}",
            only,
        )
        for row in found:
            old = {c: row[c] for c in columns}
            new = {}
            for column, value in old.items():
                if column in ("action", "input", "sources") and value is not None:  # jsonb
                    data = json.loads(value)
                    if column == "sources":  # a rewritten address is a dead one: drop that link
                        data = [
                            {**s, "title": without_name(s["title"], name)}
                            for s in data
                            if without_name(s["url"], name) == s["url"]
                        ]
                    elif column == "action":  # the server and tool names stay as they are
                        data["input"] = without_name(data.get("input"), name)
                    else:
                        data = without_name(data, name)
                    if data != json.loads(value):
                        new[column] = json.dumps(data)
                elif (changed := without_name(value, name)) != value:
                    new[column] = changed
            if new:
                sets = ", ".join(
                    f"{c} = ${n}" + ("::jsonb" if c in ("action", "input", "sources") else "")
                    for n, c in enumerate(new, 2)
                )
                await conn.execute(
                    f"UPDATE {table} SET {sets} WHERE id = $1", row["id"], *new.values()
                )

    # one still waiting runs exactly what its card showed, so it is left as it is
    await rewrite(
        "approvals",
        ("summary", "action", "result"),
        "$1 IN (requested_by, approver_id)",
        only_if="status <> 'pending'",
    )
    await rewrite("notices", ("summary",), "user_id = $1")
    await conn.execute("UPDATE turns SET sources = '[]' WHERE user_id = $1", person_id)
    await rewrite("turns", ("input_text", "reply_text", "sources"), "user_id = $1")
    await rewrite(
        "tool_calls",
        ("input", "output_summary"),
        "turn_id IN (SELECT id FROM turns WHERE user_id = $1)"
        " OR approval_id IN (SELECT id FROM approvals WHERE $1 IN (requested_by, approver_id))",
    )
    if not shared:  # their own used invite is deleted by the caller
        await rewrite("invites", ("display_name",), "false")


class PgAccess:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    # approvals -----------------------------------------------------------------------------
    async def create_approval(self, a: Approval) -> None:
        await self._pool.execute(
            "INSERT INTO approvals (id, turn_id, requested_by, approver_id, category, area,"
            " summary, action, status, expires_at)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10)",
            a.id,
            a.turn_id,
            a.requested_by,
            a.approver_id,
            a.category,
            a.area,
            a.summary,
            json.dumps(a.action),
            a.status,
            a.expires_at,
        )

    async def get_approval(self, approval_id: UUID) -> Approval | None:
        row = await self._pool.fetchrow(
            f"SELECT {APPROVAL_COLUMNS} FROM approvals WHERE id = $1", approval_id
        )
        return _approval(row) if row else None

    async def claim(
        self,
        approval_id: UUID,
        status: str,
        decided_by: UUID | None,
        device_id: UUID | None,
        now: datetime,
    ) -> Approval | None:
        row = await self._pool.fetchrow(
            "UPDATE approvals SET status = $2, decided_by = $3, decided_device = $4,"
            " decided_at = $5 WHERE id = $1 AND status = 'pending' AND expires_at > $5"
            f" RETURNING {APPROVAL_COLUMNS}",
            approval_id,
            status,
            decided_by,
            device_id,
            now,
        )
        return _approval(row) if row else None

    async def expire(self, approval_id: UUID) -> None:
        await self._pool.execute(
            "UPDATE approvals SET status = 'expired' WHERE id = $1 AND status = 'pending'",
            approval_id,
        )

    async def lapse(self, now: datetime) -> list[Approval]:
        rows = await self._pool.fetch(
            "UPDATE approvals SET status = 'expired' WHERE status = 'pending' AND expires_at <= $1"
            f" RETURNING {APPROVAL_COLUMNS}",
            now,
        )
        return [_approval(r) for r in rows]

    async def set_outcome(self, approval_id: UUID, outcome: str, result: str) -> None:
        await self._pool.execute(
            "UPDATE approvals SET outcome = $2, result = $3 WHERE id = $1",
            approval_id,
            outcome,
            result,
        )

    async def interrupt_unfinished(self) -> int:
        """Approved, claimed, but no outcome: the process died between the claim and the end."""
        done = await self._pool.execute(
            "UPDATE approvals SET outcome = 'interrupted'"
            " WHERE status = 'approved' AND outcome IS NULL"
        )
        return int(done.split()[-1])

    async def announce(self, asker_id: UUID, now: datetime) -> list[Approval]:
        rows = await self._pool.fetch(
            "UPDATE approvals SET told_at = $2,"
            " status = CASE WHEN status = 'pending' THEN 'expired' ELSE status END"
            " WHERE requested_by = $1 AND told_at IS NULL"
            " AND (outcome = 'interrupted' OR status = 'expired'"
            "      OR (status = 'pending' AND expires_at <= $2))"
            f" RETURNING {APPROVAL_COLUMNS}",
            asker_id,
            now,
        )
        return [_approval(r) for r in rows]

    async def waiting_for(self, user: User, grants: set[str], now: datetime) -> list[Approval]:
        rows = await self._pool.fetch(
            f"SELECT {APPROVAL_COLUMNS} FROM approvals WHERE status = 'pending' AND expires_at > $1"
            " AND (approver_id = $2 OR (category = 'shared_house' AND area = ANY($3::text[])))"
            " ORDER BY expires_at",
            now,
            user.id,
            list(grants),
        )
        return [_approval(r) for r in rows]

    async def asked_by(self, user_id: UUID, server: str, now: datetime) -> list[Approval]:
        rows = await self._pool.fetch(
            f"SELECT {APPROVAL_COLUMNS} FROM approvals WHERE status = 'pending' AND expires_at > $1"
            " AND requested_by = $2 AND action->>'server' = $3 ORDER BY expires_at",
            now,
            user_id,
            server,
        )
        return [_approval(r) for r in rows]

    async def grants_of(self, user_id: UUID) -> set[str]:
        rows = await self._pool.fetch(
            "SELECT category FROM approval_grants WHERE user_id = $1", user_id
        )
        return {r["category"] for r in rows}

    async def grantees_of(self, area: str) -> list[UUID]:
        rows = await self._pool.fetch(
            "SELECT user_id FROM approval_grants WHERE category = $1", area
        )
        return [r["user_id"] for r in rows]

    # the command log -----------------------------------------------------------------------
    async def log_call(
        self, turn_id, call: Call, risk, result, output_summary, duration_ms, approval_id
    ):
        await self._pool.execute(
            "INSERT INTO tool_calls (id, turn_id, server, tool, risk, input, result,"
            " output_summary, duration_ms, approval_id)"
            " VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $9, $10)",
            uuid4(),
            turn_id,
            call.server,
            call.tool,
            str(risk),
            json.dumps(call.input),
            result,
            output_summary,
            duration_ms,
            approval_id,
        )

    async def history(
        self, viewer: User, *, user_id: UUID | None, status: str | None, limit: int
    ) -> list[dict]:
        """Turns with their tool calls, newest first. The caller decides whose are visible."""
        rows = await self._pool.fetch(
            "SELECT t.id, t.user_id, u.display_name AS user_name, t.channel, t.input_text,"
            " t.reply_text, t.status, t.data_class, t.used_fake_data, t.created_at"
            " FROM turns t LEFT JOIN users u ON u.id = t.user_id"
            " WHERE ($1::uuid IS NULL OR t.user_id = $1) AND ($2::text IS NULL OR t.status = $2)"
            " ORDER BY t.created_at DESC LIMIT $3",
            user_id,
            status,
            limit,
        )
        turns = [dict(r) | {"tool_calls": []} for r in rows]
        by_id = {t["id"]: t for t in turns}
        calls = await self._pool.fetch(
            "SELECT c.turn_id, c.server, c.tool, c.risk, c.result, c.output_summary, c.duration_ms,"
            " c.approval_id, c.created_at,"
            " CASE WHEN a.status = 'pending' AND a.expires_at <= now() THEN 'expired'"
            "      ELSE a.status END AS approval_status"
            " FROM tool_calls c LEFT JOIN approvals a ON a.id = c.approval_id"
            " WHERE c.turn_id = ANY($1::uuid[]) ORDER BY c.created_at",
            list(by_id),
        )
        for c in calls:
            by_id[c["turn_id"]]["tool_calls"].append(
                {k: v for k, v in dict(c).items() if k != "turn_id"}
            )
        return turns

    async def ping(self) -> None:
        await self._pool.fetchval("SELECT 1")

    async def turn_counts(self, since: datetime) -> list[tuple[str | None, str | None, int]]:
        """Counts only: no words leave this query."""
        rows = await self._pool.fetch(
            "SELECT model_role, data_class, count(*) AS n FROM turns WHERE created_at >= $1"
            " GROUP BY model_role, data_class",
            since,
        )
        return [(r["model_role"], r["data_class"], r["n"]) for r in rows]

    # passkeys ------------------------------------------------------------------------------
    async def passkeys_of(self, user_id: UUID) -> list[Passkey]:
        rows = await self._pool.fetch(
            "SELECT id, approval_pubkey FROM devices"
            " WHERE user_id = $1 AND platform = 'web' AND approval_pubkey IS NOT NULL"
            " AND COALESCE(status, 'active') = 'active'",
            user_id,
        )
        return [Passkey.parse(r["id"], r["approval_pubkey"]) for r in rows]

    async def add_passkey(self, user_id: UUID, stored: str, status: str = "active") -> UUID:
        if status == "pending":  # one waiting at a time, as with phones
            await self._pool.execute(
                "DELETE FROM devices WHERE user_id = $1 AND platform = 'web'"
                " AND status = 'pending'",
                user_id,
            )
        return await self._pool.fetchval(
            "INSERT INTO devices (id, user_id, platform, approval_pubkey, status, last_seen)"
            " VALUES ($1, $2, 'web', $3, $4, now()) RETURNING id",
            uuid4(),
            user_id,
            stored,
            status,
        )

    async def activate_passkey(self, device_id: UUID, user_id: UUID) -> bool:
        """This one browser, leaving the person's others as they are."""
        done = await self._pool.execute(
            "UPDATE devices SET status = 'active', last_seen = now()"
            " WHERE id = $1 AND user_id = $2 AND platform = 'web' AND status = 'pending'",
            device_id,
            user_id,
        )
        return done == "UPDATE 1"

    async def passkey_rows(self, user_id: UUID) -> list[dict]:
        """This person's browsers, waiting ones too, for the list they remove from."""
        rows = await self._pool.fetch(
            "SELECT id, COALESCE(status, 'active') AS status, created_at FROM devices"
            " WHERE user_id = $1 AND platform = 'web' AND approval_pubkey IS NOT NULL"
            " AND COALESCE(status, 'active') != 'removed' ORDER BY created_at",
            user_id,
        )
        return [dict(r) for r in rows]

    async def passkey_owner(self, device_id: UUID) -> UUID | None:
        return await self._pool.fetchval(
            "SELECT user_id FROM devices WHERE id = $1 AND platform = 'web'"
            " AND COALESCE(status, 'active') != 'removed'",
            device_id,
        )

    async def remove_passkey(self, device_id: UUID) -> None:
        await self._pool.execute(
            "UPDATE devices SET status = 'removed' WHERE id = $1 AND platform = 'web'", device_id
        )

    async def set_sign_count(self, device_id: UUID, count: int) -> None:
        await self._pool.execute(
            "UPDATE devices SET last_seen = now(),"
            " approval_pubkey ="
            " (approval_pubkey::jsonb || jsonb_build_object('sign_count', $2::int))::text"
            " WHERE id = $1",
            device_id,
            count,
        )

    # phone keys ----------------------------------------------------------------------------
    async def phone_keys_of(self, user_id: UUID) -> list[PhoneKey]:
        q = (
            "SELECT id, platform, approval_pubkey, COALESCE(status, 'active') AS status "
            "FROM devices WHERE user_id = $1 AND platform IN ('ios','android') "
            "AND approval_pubkey IS NOT NULL AND COALESCE(status, 'active') = 'active'"
        )
        rows = await self._pool.fetch(q, user_id)
        return [
            phone_parse(r["id"], r["platform"], r["approval_pubkey"], r["status"]) for r in rows
        ]

    async def add_phone_key(
        self, user_id: UUID, platform: str, stored: str, status: str = "active"
    ) -> UUID:
        device_id = uuid4()
        q = (
            "INSERT INTO devices "
            "(id, user_id, platform, approval_pubkey, status, last_seen, created_at)"
            " VALUES ($1, $2, $3, $4, $5, now(), now())"
        )
        await self._pool.execute(q, device_id, user_id, platform, stored, status)
        return device_id

    async def activate_phone_key(self, device_id: UUID, user_id: UUID) -> None:
        row = await self._pool.fetchrow("SELECT platform FROM devices WHERE id = $1", device_id)
        if not row:
            return
        platform = row["platform"]
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "UPDATE devices SET status = 'removed' WHERE user_id = $1 AND platform = $2"
                " AND status = 'active' AND id != $3",
                user_id,
                platform,
                device_id,
            )
            await conn.execute(
                "UPDATE devices SET status = 'active', last_seen = now() WHERE id = $1",
                device_id,
            )

    async def phones(self, user_id: UUID | None) -> list[dict]:
        """Phones with a key. `None` is everyone's, for Arnav."""
        q = (
            "SELECT d.id, d.user_id, u.display_name AS person, d.platform, "
            "COALESCE(d.status, 'active') AS status, d.last_seen, d.created_at"
            " FROM devices d JOIN users u ON u.id = d.user_id"
            " WHERE d.platform IN ('ios','android') AND d.approval_pubkey IS NOT NULL"
            " AND COALESCE(d.status, 'active') != 'removed'"
            " AND ($1::uuid IS NULL OR d.user_id = $1) ORDER BY u.created_at, d.created_at"
        )
        rows = await self._pool.fetch(q, user_id)
        return [dict(r) for r in rows]

    async def phone_owner(self, device_id: UUID) -> UUID | None:
        q = (
            "SELECT user_id FROM devices WHERE id = $1 AND platform IN ('ios','android')"
            " AND COALESCE(status, 'active') != 'removed'"
        )
        return await self._pool.fetchval(q, device_id)

    async def remove_phone(self, device_id: UUID) -> None:
        q = (
            "UPDATE devices SET status = 'removed', push_token = NULL "
            "WHERE id = $1 AND platform IN ('ios','android')"
        )
        await self._pool.execute(q, device_id)

    async def touch_device(self, device_id: UUID) -> None:
        await self._pool.execute("UPDATE devices SET last_seen = now() WHERE id = $1", device_id)

    async def set_push_token(self, device_id: UUID, token: str | None) -> None:
        # one handset, one person: registering takes it from anyone else who had it. The same
        # person's older rows keep it, so a re-registered phone still hears meanwhile
        # taking the token off (sign-out) takes it off every row that had it, older ones included
        await self._pool.execute(
            "UPDATE devices SET push_token = CASE WHEN id = $1 THEN $2 END WHERE id = $1 OR"
            " (push_token = $2 AND user_id <> (SELECT user_id FROM devices WHERE id = $1)) OR"
            " ($2::text IS NULL AND push_token = (SELECT push_token FROM devices WHERE id = $1))",
            device_id,
            token,
        )

    async def clear_push_token(self, token: str) -> None:
        await self._pool.execute(
            "UPDATE devices SET push_token = NULL WHERE push_token = $1", token
        )

    async def active_push_tokens(self, user_id: UUID) -> list[str]:
        rows = await self._pool.fetch(
            "SELECT push_token FROM devices WHERE user_id = $1 AND platform IN ('ios','android')"
            " AND COALESCE(status, 'active') = 'active' AND push_token IS NOT NULL",
            user_id,
        )
        return [r["push_token"] for r in rows]

    # notices and settings ------------------------------------------------------------------
    async def create_notice(
        self,
        notice_id: UUID,
        user_id: UUID,
        kind: str,
        summary: str | None = None,
        action_data: dict | None = None,
    ) -> None:
        await self._pool.execute(
            "INSERT INTO notices (id, user_id, kind, summary, action_data, status, created_at)"
            " VALUES ($1, $2, $3, $4, $5::jsonb, 'unread', now()) ON CONFLICT (id) DO NOTHING",
            notice_id,
            user_id,
            kind,
            summary,
            json.dumps(action_data) if action_data else None,
        )

    async def get_notice(self, notice_id: UUID) -> dict | None:
        q = (
            "SELECT id, user_id, kind, summary, action_data, status, created_at "
            "FROM notices WHERE id = $1"
        )
        row = await self._pool.fetchrow(q, notice_id)
        if not row:
            return None
        d = dict(row)
        if d.get("action_data"):
            d["action_data"] = (
                json.loads(d["action_data"])
                if isinstance(d["action_data"], str)
                else d["action_data"]
            )
        return d

    async def record_notice_action(self, notice_id: UUID, action: str, acted_by: UUID) -> bool:
        """True for the one action that wins the notice, False for any later one (the same button
        or another). The claim is compare-and-set on the notice row."""
        async with self._pool.acquire() as conn, conn.transaction():
            won = await conn.fetchval(
                "UPDATE notices SET status = 'acted'"
                " WHERE id = $1 AND status != 'acted' RETURNING id",
                notice_id,
            )
            if won is None:
                return False
            await conn.execute(
                "INSERT INTO notice_actions (id, notice_id, action, acted_by, acted_at)"
                " VALUES ($1, $2, $3, $4, now())",
                uuid4(),
                notice_id,
                action,
                acted_by,
            )
            return True

    async def get_notice_settings(self, user_id: UUID) -> dict[str, str]:
        rows = await self._pool.fetch(
            "SELECT kind, channel FROM notice_settings WHERE user_id = $1", user_id
        )
        return {r["kind"]: r["channel"] for r in rows}

    async def set_notice_setting(self, user_id: UUID, kind: str, channel: str) -> None:
        await self._pool.execute(
            "INSERT INTO notice_settings (user_id, kind, channel)"
            " VALUES ($1, $2, $3)"
            " ON CONFLICT (user_id, kind) DO UPDATE SET channel = EXCLUDED.channel",
            user_id,
            kind,
            channel,
        )

    # people --------------------------------------------------------------------------------
    async def people(self) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT u.id, u.display_name, u.role, u.email,"
            " u.discord_id IS NOT NULL AS discord_linked,"
            " (SELECT r.discord_name FROM discord_link_requests r WHERE r.user_id = u.id"
            "   AND r.discord_id = u.discord_id AND r.status = 'approved'"
            "   ORDER BY r.decided_at DESC LIMIT 1) AS discord_name,"
            " COALESCE(array_agg(g.category ORDER BY g.category)"
            "          FILTER (WHERE g.category IS NOT NULL), '{}') AS grants"
            " FROM users u LEFT JOIN approval_grants g ON g.user_id = u.id"
            " WHERE u.removed_at IS NULL GROUP BY u.id ORDER BY u.created_at"
        )
        return [dict(r) for r in rows]

    async def person(self, person_id: UUID) -> dict | None:
        return next((p for p in await self.people() if p["id"] == person_id), None)

    async def add_person(self, user: User, email: str | None) -> None:
        await self._pool.execute(
            "INSERT INTO users (id, display_name, role, email, personality)"
            " VALUES ($1, $2, $3, $4, $5)",
            user.id,
            user.display_name,
            user.role,
            email,
            user.personality,
        )

    # invites -------------------------------------------------------------------------------
    async def add_invite(
        self, name: str, role: str, grants: list[str], expires_at: datetime, by: UUID
    ) -> UUID:
        return await self._pool.fetchval(
            "INSERT INTO invites (id, display_name, role, grants, expires_at, created_by)"
            " VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
            uuid4(),
            name,
            role,
            grants,
            expires_at,
            by,
        )

    async def open_invites(self, now: datetime) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT id, display_name, role, grants, expires_at FROM invites"
            f" WHERE {OPEN_INVITE} $1 ORDER BY created_at",
            now,
        )
        return [dict(r) for r in rows]

    async def set_invite_token(self, invite_id: UUID, token_hash: str, now: datetime) -> bool:
        """A new link replaces the old one. It never moves `expires_at`."""
        done = await self._pool.execute(
            f"UPDATE invites SET token_hash = $2 WHERE id = $1 AND {OPEN_INVITE} $3",
            invite_id,
            token_hash,
            now,
        )
        return done == "UPDATE 1"

    async def cancel_invite(self, invite_id: UUID, now: datetime) -> bool:
        done = await self._pool.execute(
            f"UPDATE invites SET cancelled_at = $2 WHERE id = $1 AND {OPEN_INVITE} $2",
            invite_id,
            now,
        )
        return done == "UPDATE 1"

    async def redeem_invite(
        self,
        token_hash: str,
        personality: str,
        now: datetime,
        sub: str | None = None,
        email: str | None = None,
    ) -> dict | None:
        """One UPDATE takes the invite, so of two joins at once one gets the row. The person is
        made in the same transaction: if that fails, the invite is still unused. A `sub` that is
        already somebody's fails it, on the unique index."""
        try:
            return await self._redeem(token_hash, personality, now, sub, email)
        except asyncpg.UniqueViolationError:
            return None

    async def _redeem(self, token_hash, personality, now, sub, email) -> dict | None:
        async with self._pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                "UPDATE invites SET used_at = $2 WHERE token_hash = $1"
                f" AND {OPEN_INVITE} $2 RETURNING id, display_name, role, grants, created_by",
                token_hash,
                now,
            )
            if row is None:
                return None
            person_id = uuid4()
            await conn.execute(
                "INSERT INTO users (id, display_name, role, personality, authentik_sub, email)"
                " VALUES ($1, $2, $3, $4, $5, $6)",
                person_id,
                row["display_name"],
                row["role"],
                personality,
                sub,
                email,
            )
            await conn.executemany(
                "INSERT INTO approval_grants (user_id, category, granted_by) VALUES ($1, $2, $3)",
                [(person_id, c, row["created_by"]) for c in row["grants"]],
            )
            await conn.execute(
                "UPDATE invites SET person_id = $2 WHERE id = $1", row["id"], person_id
            )
            return {"display_name": row["display_name"], "role": row["role"]}

    async def update_person(
        self, person_id: UUID, fields: dict, grants: list[str] | None, by: UUID
    ):
        async with self._pool.acquire() as conn, conn.transaction():
            if "role" in fields:
                await conn.execute(
                    "UPDATE users SET role = $2 WHERE id = $1", person_id, fields["role"]
                )
            if "email" in fields:
                await conn.execute(
                    "UPDATE users SET email = $2 WHERE id = $1", person_id, fields["email"]
                )
            if grants is not None:
                await conn.execute("DELETE FROM approval_grants WHERE user_id = $1", person_id)
                await conn.executemany(
                    "INSERT INTO approval_grants (user_id, category, granted_by)"
                    " VALUES ($1, $2, $3)",
                    [(person_id, c, by) for c in grants],
                )

    async def remove_person(self, person_id: UUID) -> None:
        """Moving out. Only the clock starts: every user query hides a removed person, so sign-in,
        chat and recall stop at once. `purge_person` does the deleting after the wait."""
        await self._pool.execute(
            "UPDATE users SET removed_at = now() WHERE id = $1 AND removed_at IS NULL", person_id
        )

    async def restore_person(self, person_id: UUID) -> bool:
        """Undo, while the wait is still running."""
        done = await self._pool.execute(
            "UPDATE users SET removed_at = NULL WHERE id = $1 AND removed_at IS NOT NULL"
            " AND purged_at IS NULL",
            person_id,
        )
        return done == "UPDATE 1"

    async def removed_people(self) -> list[dict]:
        rows = await self._pool.fetch(
            "SELECT id, display_name, role, removed_at FROM users"
            " WHERE removed_at IS NOT NULL AND purged_at IS NULL ORDER BY removed_at"
        )
        return [dict(r) for r in rows]

    async def purge_person(self, person_id: UUID) -> None:
        """The last step of the deletion: devices and grants go, the name is anonymised, and
        `purged_at` says it is done. Repeating it changes nothing."""
        async with self._pool.acquire() as conn, conn.transaction():
            await _forget_name(conn, person_id)  # before the row below loses it
            await conn.execute("DELETE FROM devices WHERE user_id = $1", person_id)
            await conn.execute("DELETE FROM approval_grants WHERE user_id = $1", person_id)
            await conn.execute("DELETE FROM invites WHERE person_id = $1", person_id)  # their name
            await conn.execute(
                "UPDATE users SET purged_at = now(), display_name = 'Former member', email = NULL,"
                " discord_id = NULL, authentik_sub = NULL WHERE id = $1 AND purged_at IS NULL",
                person_id,
            )

    # settings and idempotency --------------------------------------------------------------
    async def setting(self, key: str, default):
        row = await self._pool.fetchval("SELECT value FROM house_settings WHERE key = $1", key)
        return default if row is None else json.loads(row)

    async def remembered(self, user_id: UUID, key: str) -> tuple[int, dict] | None:
        row = await self._pool.fetchrow(
            "SELECT status, body FROM idempotency_keys"
            " WHERE user_id = $1 AND key = $2 AND created_at > now() - interval '24 hours'",
            user_id,
            key,
        )
        return (row["status"], json.loads(row["body"])) if row else None

    async def remember(self, user_id: UUID, key: str, status: int, body: dict) -> None:
        await self._pool.execute(
            "DELETE FROM idempotency_keys WHERE created_at < now() - interval '24 hours'"
        )
        await self._pool.execute(
            "INSERT INTO idempotency_keys (key, user_id, status, body)"
            " VALUES ($1, $2, $3, $4::jsonb) ON CONFLICT DO NOTHING",
            key,
            user_id,
            status,
            json.dumps(body),
        )
