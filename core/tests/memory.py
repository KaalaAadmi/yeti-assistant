"""In-memory stand-ins for the Postgres stores, and a software passkey, for tests with no network.

`MemoryAccess` has the same methods as `yeti.access.PgAccess`. `claim` has no `await` inside, so it
is atomic on the event loop, as the SQL UPDATE is in Postgres.
"""

import base64
import hashlib
import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import cbor2
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from tests.conftest import MemoryCache, MemoryUsers
from tests.idp import Idp
from yeti.approvals import Approval
from yeti.auth import User
from yeti.connectors.registry import build_registry
from yeti.connectors.tfi import MemoryTimetable
from yeti.credentials import Credentials
from yeti.device_keys import parse as phone_parse
from yeti.discord_links import MemoryDiscordLinks
from yeti.google_store import MemoryGoogleStore
from yeti.home import MemoryRooms
from yeti.home_routines import MemoryHomeRoutines
from yeti.lists import MemoryLists
from yeti.live import MemoryBus
from yeti.location import MemoryLocation
from yeti.main import create_app
from yeti.office_days import MemoryOffice
from yeti.oidc import Verifier
from yeti.outbox import MemoryOutbox
from yeti.passkeys import Passkey
from yeti.reminders import MemoryReminders
from yeti.routines import MemoryRoutines
from yeti.runner import MemoryRuns
from yeti.timers import MemoryTimers
from yeti.wake import MemoryTransitions


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class MemoryAccess:
    def __init__(self, users: MemoryUsers | None = None):
        self.users = users
        self.approvals: dict[UUID, Approval] = {}
        self.calls: list[dict] = []
        self.invite_rows: dict[UUID, dict] = {}
        self.grants: dict[UUID, set[str]] = {}
        self.keys: dict[UUID, list[Passkey]] = {}
        self.unapproved: set[UUID] = set()  # passkeys with status `pending`
        self.owner_of_key: dict[UUID, UUID] = {}
        # device id -> user_id, platform, key, status, last_seen, created_at, push_token
        self.phone_rows: dict[UUID, dict] = {}
        self.notice_rows: dict[UUID, dict] = {}
        self.notice_action_rows: set[tuple[UUID, str]] = set()
        self.notice_setting_rows: dict[tuple[UUID, str], str] = {}
        self.settings: dict[str, object] = {}
        self.idem: dict[tuple, tuple] = {}
        self.emails: dict[UUID, str | None] = {}
        # removed, inside the 7 days; the user store reads it too, as both read `users` in Postgres
        self.waiting: dict[UUID, tuple[User, datetime]] = users.gone if users else {}
        self.purged: list[UUID] = []
        self.turns: dict[UUID, dict] = {}  # filled by MemoryChat in the route tests
        self.reminder_rows, self.list_rows = MemoryReminders(), MemoryLists()
        self.timer_rows = MemoryTimers()
        self.links = MemoryDiscordLinks()

    # approvals
    async def create_approval(self, a):
        self.approvals[a.id] = a

    async def get_approval(self, approval_id):
        return self.approvals.get(approval_id)

    async def claim(self, approval_id, status, decided_by, device_id, now):
        a = self.approvals.get(approval_id)
        if a is None or a.status != "pending" or a.expires_at <= now:
            return None
        self.approvals[approval_id] = won = replace(
            a, status=status, decided_by=decided_by, decided_at=now, decided_device=device_id
        )
        return won

    async def expire(self, approval_id):
        a = self.approvals[approval_id]
        if a.status == "pending":
            self.approvals[approval_id] = replace(a, status="expired")

    async def lapse(self, now):
        gone = [a for a in self.approvals.values() if a.status == "pending" and a.expires_at <= now]
        for a in gone:
            self.approvals[a.id] = replace(a, status="expired")
        return [self.approvals[a.id] for a in gone]

    async def set_outcome(self, approval_id, outcome, result):
        self.approvals[approval_id] = replace(
            self.approvals[approval_id], outcome=outcome, result=result
        )

    async def interrupt_unfinished(self):
        stuck = [a for a in self.approvals.values() if a.status == "approved" and not a.outcome]
        for a in stuck:
            self.approvals[a.id] = replace(a, outcome="interrupted")
        return len(stuck)

    async def announce(self, asker_id, now):
        told = []
        for a in list(self.approvals.values()):
            lapsed = a.status == "expired" or (a.status == "pending" and a.expires_at <= now)
            if (
                a.requested_by == asker_id
                and a.told_at is None
                and (a.outcome == "interrupted" or lapsed)
            ):
                status = "expired" if a.status == "pending" else a.status
                self.approvals[a.id] = replace(a, status=status, told_at=now)
                told.append(self.approvals[a.id])
        return told

    async def waiting_for(self, user, grants, now):
        return [
            a
            for a in self.approvals.values()
            if a.status == "pending"
            and a.expires_at > now
            and (a.approver_id == user.id or (a.category == "shared_house" and a.area in grants))
        ]

    async def asked_by(self, user_id, server, now):
        return [
            a
            for a in self.approvals.values()
            if a.status == "pending"
            and a.expires_at > now
            and a.requested_by == user_id
            and a.action["server"] == server
        ]

    async def grantees_of(self, area):
        return [u for u, areas in self.grants.items() if area in areas]

    async def grants_of(self, user_id):
        return set(self.grants.get(user_id, set()))

    # command log
    async def log_call(self, turn_id, call, risk, result, output_summary, duration_ms, approval_id):
        self.calls.append(
            dict(
                turn_id=turn_id,
                server=call.server,
                tool=call.tool,
                input=call.input,
                risk=str(risk),
                result=result,
                output_summary=output_summary,
                duration_ms=duration_ms,
                approval_id=approval_id,
                approval_status=self.approvals[approval_id].status if approval_id else None,
                created_at=datetime.now(UTC),
            )
        )

    async def history(self, viewer, *, user_id, status, limit):
        rows = []
        for tid, t in self.turns.items():
            if user_id is not None and t["user_id"] != user_id:
                continue
            if status is not None and t["status"] != status:
                continue
            calls = [
                {k: v for k, v in c.items() if k != "turn_id"}
                for c in self.calls
                if c["turn_id"] == tid
            ]
            for c in calls:
                if c["approval_id"]:
                    c["approval_status"] = self.approvals[c["approval_id"]].status
            name = self.users.users[t["user_id"]].display_name if t["user_id"] else None
            rows.append({**t, "id": tid, "user_name": name, "tool_calls": calls})
        return rows[:limit]

    # passkeys
    async def passkeys_of(self, user_id):
        return [k for k in self.keys.get(user_id, []) if k.device_id not in self.unapproved]

    async def activate_passkey(self, device_id, user_id):
        mine = any(k.device_id == device_id for k in self.keys.get(user_id, []))
        if not mine or device_id not in self.unapproved:
            return False
        self.unapproved.discard(device_id)
        return True

    async def add_passkey(self, user_id, stored, status="active"):
        device = uuid4()
        if status == "pending":
            waiting = self.unapproved
            self.keys[user_id] = [
                k for k in self.keys.get(user_id, []) if k.device_id not in waiting
            ]
            self.unapproved.add(device)
        self.keys.setdefault(user_id, []).append(Passkey.parse(device, stored))
        return device

    async def passkey_rows(self, user_id):
        return [
            {
                "id": k.device_id,
                "status": "pending" if k.device_id in self.unapproved else "active",
                "created_at": datetime.now(UTC),
            }
            for k in self.keys.get(user_id, [])
        ]

    async def passkey_owner(self, device_id):
        owners = (u for u, keys in self.keys.items() if any(k.device_id == device_id for k in keys))
        return next(owners, None)

    async def remove_passkey(self, device_id):
        for user_id, keys in self.keys.items():
            self.keys[user_id] = [k for k in keys if k.device_id != device_id]
        self.unapproved.discard(device_id)

    async def set_sign_count(self, device_id, count):
        for keys in self.keys.values():
            for i, k in enumerate(keys):
                if k.device_id == device_id:
                    keys[i] = replace(k, sign_count=count)

    # phone keys
    async def phone_keys_of(self, user_id):
        return [
            phone_parse(d, r["platform"], r["key"], r.get("status", "active"))
            for d, r in self.phone_rows.items()
            if r["user_id"] == user_id and r.get("status", "active") == "active"
        ]

    async def add_phone_key(self, user_id, platform, stored, status="active"):
        device = uuid4()
        self.phone_rows[device] = dict(
            user_id=user_id,
            platform=platform,
            key=stored,
            status=status,
            last_seen=datetime.now(UTC),
            created_at=datetime.now(UTC),
            push_token=None,
        )
        return device

    async def activate_phone_key(self, device_id, user_id):
        row = self.phone_rows.get(device_id)
        if not row:
            return
        platform = row["platform"]
        for d, r in self.phone_rows.items():
            is_match = (
                r["user_id"] == user_id
                and r["platform"] == platform
                and r.get("status") == "active"
                and d != device_id
            )
            if is_match:
                r["status"] = "removed"
        row["status"] = "active"
        row["last_seen"] = datetime.now(UTC)

    async def phones(self, user_id):
        return [
            {
                "id": d,
                "user_id": r["user_id"],
                "person": (
                    self.users.users[r["user_id"]].display_name
                    if self.users and r["user_id"] in self.users.users
                    else "Unknown"
                ),
                "platform": r["platform"],
                "status": r.get("status", "active"),
                "last_seen": r["last_seen"],
                "created_at": r.get("created_at", datetime.now(UTC)),
            }
            for d, r in self.phone_rows.items()
            if (user_id is None or r["user_id"] == user_id)
            and r.get("status", "active") != "removed"
        ]

    async def phone_owner(self, device_id):
        row = self.phone_rows.get(device_id)
        if not row or row.get("status") == "removed":
            return None
        return row["user_id"]

    async def remove_phone(self, device_id):
        if device_id in self.phone_rows:
            self.phone_rows[device_id]["status"] = "removed"
            self.phone_rows[device_id]["push_token"] = None

    async def touch_device(self, device_id):
        if device_id in self.phone_rows:
            self.phone_rows[device_id]["last_seen"] = datetime.now(UTC)

    async def set_push_token(self, device_id, token):
        if token:
            mine = self.phone_rows.get(device_id, {}).get("user_id")
            for row in self.phone_rows.values():
                if row.get("push_token") == token and row["user_id"] != mine:
                    row["push_token"] = None
        elif held := self.phone_rows.get(device_id, {}).get("push_token"):
            await self.clear_push_token(held)
        if device_id in self.phone_rows:
            self.phone_rows[device_id]["push_token"] = token

    async def clear_push_token(self, token):
        for r in self.phone_rows.values():
            if r.get("push_token") == token:
                r["push_token"] = None

    async def active_push_tokens(self, user_id):
        return [
            r["push_token"]
            for r in self.phone_rows.values()
            if r["user_id"] == user_id
            and r.get("status", "active") == "active"
            and r.get("push_token")
        ]

    # notices
    async def create_notice(self, notice_id, user_id, kind, summary=None, action_data=None):
        if notice_id not in self.notice_rows:
            self.notice_rows[notice_id] = {
                "id": notice_id,
                "user_id": user_id,
                "kind": kind,
                "summary": summary,
                "action_data": action_data,
                "status": "unread",
                "created_at": datetime.now(UTC),
            }

    async def get_notice(self, notice_id):
        return self.notice_rows.get(notice_id)

    async def record_notice_action(self, notice_id, action, acted_by):
        row = self.notice_rows.get(notice_id)
        if row is None or row["status"] == "acted":
            return False
        row["status"] = "acted"
        self.notice_action_rows.add((notice_id, action))
        return True

    async def get_notice_settings(self, user_id):
        return {k: c for (u, k), c in self.notice_setting_rows.items() if u == user_id}

    async def set_notice_setting(self, user_id, kind, channel):
        self.notice_setting_rows[(user_id, kind)] = channel

    # people and settings
    async def people(self):
        return [
            {
                "id": u.id,
                "display_name": u.display_name,
                "role": u.role,
                "email": self.emails.get(u.id),
                "discord_linked": any(v.id == u.id for v in self.users.linked.values()),
                "discord_name": next(
                    (
                        r.discord_name
                        for r in sorted(self.links.rows.values(), key=lambda r: r.created_at)[::-1]
                        if r.user_id == u.id
                        and r.status == "approved"
                        and self.users.linked.get(r.discord_id, None) is not None
                        and self.users.linked[r.discord_id].id == u.id
                    ),
                    None,
                ),
                "grants": sorted(self.grants.get(u.id, set())),
            }
            for u in await self.users.all()
        ]

    async def person(self, person_id):
        return next((p for p in await self.people() if p["id"] == person_id), None)

    async def add_person(self, user, email):
        self.users.users[user.id] = user
        self.emails[user.id] = email

    async def ping(self):
        return None

    async def turn_counts(self, since):
        seen: dict = {}
        for t in self.turns.values():
            if t["created_at"] >= since:
                k = (t.get("model_role"), t["data_class"])
                seen[k] = seen.get(k, 0) + 1
        return [(*k, n) for k, n in seen.items()]

    async def add_invite(self, name, role, grants, expires_at, by):
        invite_id = uuid4()
        self.invite_rows[invite_id] = dict(
            id=invite_id, display_name=name, role=role, grants=grants, expires_at=expires_at,
            token_hash=None, done=False,
        )  # fmt: skip
        return invite_id

    def _open(self, row, now):
        return not row["done"] and row["expires_at"] > now

    async def open_invites(self, now):
        keys = ("id", "display_name", "role", "grants", "expires_at")
        return [{k: r[k] for k in keys} for r in self.invite_rows.values() if self._open(r, now)]

    async def set_invite_token(self, invite_id, token_hash, now):
        row = self.invite_rows.get(invite_id)
        if row is None or not self._open(row, now):
            return False
        row["token_hash"] = token_hash
        return True

    async def cancel_invite(self, invite_id, now):
        row = self.invite_rows.get(invite_id)
        if row is None or not self._open(row, now):
            return False
        row["done"] = True
        return True

    async def redeem_invite(self, token_hash, personality, now, sub=None, email=None):
        for row in self.invite_rows.values():
            if row["token_hash"] == token_hash and self._open(row, now):
                if sub in self.users.subs:  # the unique index on `authentik_sub`
                    return None
                row["done"] = True
                person = User(uuid4(), row["display_name"], row["role"], personality)
                await self.add_person(person, email)
                if sub:
                    self.users.subs[sub] = person.id
                self.grants[person.id] = set(row["grants"])
                return {"display_name": row["display_name"], "role": row["role"]}
        return None

    async def update_person(self, person_id, fields, grants, by):
        u = self.users.users[person_id]
        if "role" in fields:
            self.users.users[person_id] = User(u.id, u.display_name, fields["role"])
        if "email" in fields:
            self.emails[person_id] = fields["email"]
        if grants is not None:
            self.grants[person_id] = set(grants)

    async def remove_person(self, person_id):
        self.waiting[person_id] = (self.users.users.pop(person_id), datetime.now(UTC))

    async def restore_person(self, person_id):
        if person_id not in self.waiting:
            return False
        self.users.users[person_id] = self.waiting.pop(person_id)[0]
        return True

    async def removed_people(self):
        return [
            {"id": u.id, "display_name": u.display_name, "role": u.role, "removed_at": at}
            for u, at in self.waiting.values()
        ]

    async def purge_person(self, person_id):
        self.waiting.pop(person_id, None)
        self.users.subs = {s: u for s, u in self.users.subs.items() if u != person_id}
        self.purged.append(person_id)
        self.grants.pop(person_id, None)
        self.keys.pop(person_id, None)
        self.phone_rows = {d: r for d, r in self.phone_rows.items() if r["user_id"] != person_id}

    async def setting(self, key, default):
        return self.settings.get(key, default)

    async def remembered(self, user_id, key):
        return self.idem.get((user_id, key))

    async def remember(self, user_id, key, status, body):
        self.idem.setdefault((user_id, key), (status, body))


class SoftwarePasskey:
    """A WebAuthn authenticator in software: ES256, user verification on, no attestation."""

    def __init__(self, rp_id="localhost", origin="http://localhost:3000"):
        self.rp_id, self.origin = rp_id, origin
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(16)
        self.count = 0

    def _cose_public_key(self) -> bytes:
        n = self.key.public_key().public_numbers()
        return cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        )

    def _client_data(self, kind: str, challenge: str) -> bytes:
        return json.dumps(
            {"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}
        ).encode()

    def register(self, options: dict) -> dict:
        client = self._client_data("webauthn.create", options["challenge"])
        attested = bytes(16) + len(self.id).to_bytes(2, "big") + self.id + self._cose_public_key()
        auth_data = hashlib.sha256(self.rp_id.encode()).digest() + bytes([0x45]) + bytes(4)
        auth_data += attested
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {
            "id": b64(self.id),
            "rawId": b64(self.id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64(client),
                "attestationObject": b64(attestation),
            },
        }

    def assert_(self, options: dict, *, user_verified=True, challenge=None) -> dict:
        self.count += 1
        client = self._client_data("webauthn.get", challenge or options["challenge"])
        flags = 0x05 if user_verified else 0x01
        auth_data = (
            hashlib.sha256(self.rp_id.encode()).digest()
            + bytes([flags])
            + self.count.to_bytes(4, "big")
        )
        signature = self.key.sign(
            auth_data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256())
        )
        return {
            "id": b64(self.id),
            "rawId": b64(self.id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64(client),
                "authenticatorData": b64(auth_data),
                "signature": b64(signature),
            },
        }


class SoftwarePhone:
    """A phone's approval key in software: P-256, ECDSA SHA-256, DER. The same shape as the
    Secure Enclave key, minus the Enclave. Tests only: the app refuses to do this."""

    def __init__(self, platform="ios"):
        self.platform = platform
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.device_id: str | None = None

    def public_key(self) -> str:
        point = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return b64(point)

    def sign(self, message: str, key=None) -> str:
        return b64((key or self.key).sign(message.encode(), ec.ECDSA(hashes.SHA256())))


class Clock:
    def __init__(self):
        self.now = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


SIGN_IN = "dev"  # or "token": set by the `sign_in` fixture


def with_sign_in(client, users):
    """In a `token` run, `X-Dev-User: role` leaves the test client as a real access token for that
    person, from the test issuer. The header never reaches core, so it can't be what passes."""
    if SIGN_IN != "token":
        return client
    idp = Idp()
    client.app.state.verifier = Verifier(idp.issuer, idp.client_id, client=idp.client())
    users.role_subs = True

    def swap(request):
        if role := request.headers.pop("x-dev-user", None):
            request.headers["authorization"] = f"Bearer {idp.mint(f'role:{role}')}"

    client.event_hooks = {"request": [swap]}
    return client


def boot(
    make_settings, monkeypatch, chat=None, models=None, idp=None, peer="100.64.0.1", **overrides
):
    """The real app and routes with in-memory stores. Returns (client, users, access)."""
    import tempfile

    from tests.test_chat import MemoryChat, Models, _say, _up  # late: test_chat imports this module
    from yeti.closing import MemoryClosing
    from yeti.memory import FakeBackend
    from yeti.memory_sync import MemoryLinks
    from yeti.notes import MemoryNotes
    from yeti.vault import MemoryIndex, MemoryProposals

    overrides.setdefault("obsidian_vault_path", tempfile.mkdtemp())
    overrides.setdefault("yeti_dev_login", True)
    if idp:  # real tokens, from the test issuer
        overrides.setdefault("oidc_issuer_url", idp.issuer)
        overrides.setdefault("oidc_client_id", idp.client_id)
    settings = make_settings(**overrides)
    users = MemoryUsers()
    chat = chat or MemoryChat()
    access = MemoryAccess(users)
    where = MemoryLocation()
    chat_turns = chat.turns
    access.turns = chat_turns

    async def pool():
        class Pool:
            async def close(self):
                return None

        return Pool()

    async def refresh(app):
        app.state.registry = await build_registry(
            settings, Credentials(settings, MemoryCache()), _up
        )
        app.state.chat.models = models or Models(lambda m, i: _say("ok"))

    async def migrated():
        return None

    monkeypatch.setattr("yeti.main.run_migrations", lambda s: migrated())
    monkeypatch.setattr("yeti.main.connect", lambda s: pool())
    monkeypatch.setattr("yeti.main.PgUserStore", lambda p: users)
    monkeypatch.setattr("yeti.main.PgChatStore", lambda p: chat)
    monkeypatch.setattr("yeti.main.PgCacheStore", lambda p: MemoryCache())
    monkeypatch.setattr("yeti.main.PgEmailStore", lambda p: MemoryEmail())
    monkeypatch.setattr("yeti.main.PgAccess", lambda p: access)
    monkeypatch.setattr("yeti.main.PgLocation", lambda p: where)
    monkeypatch.setattr("yeti.main.PgRooms", lambda p: MemoryRooms())
    stores = dict(
        PgIndex=MemoryIndex, PgProposals=MemoryProposals, PgNotes=MemoryNotes,
        PgClosing=MemoryClosing, PgLinks=MemoryLinks,
    )  # fmt: skip
    for name, fake in stores.items():
        monkeypatch.setattr(f"yeti.main.{name}", lambda p, fake=fake: fake())
    backend = FakeBackend()
    monkeypatch.setattr("yeti.main.HindsightBackend", lambda url, key=None: backend)
    monkeypatch.setattr("yeti.main.PgReminders", lambda p: access.reminder_rows)
    monkeypatch.setattr("yeti.main.PgLists", lambda p: access.list_rows)
    monkeypatch.setattr("yeti.main.ValkeyTimers", lambda url: access.timer_rows)
    monkeypatch.setattr("yeti.main.ValkeyBus", lambda url: MemoryBus())
    monkeypatch.setattr("yeti.main.PgRoutines", lambda p: MemoryRoutines())
    monkeypatch.setattr("yeti.main.PgOffice", lambda p: MemoryOffice())
    monkeypatch.setattr("yeti.main.PgTimetable", lambda p: MemoryTimetable())
    monkeypatch.setattr("yeti.main.PgRuns", lambda p: MemoryRuns())
    monkeypatch.setattr("yeti.main.PgOutbox", lambda p: MemoryOutbox())
    monkeypatch.setattr("yeti.main.PgDiscordLinks", lambda p: access.links)
    monkeypatch.setattr("yeti.main.PgGoogleStore", lambda p: MemoryGoogleStore())
    access.transitions = MemoryTransitions()
    monkeypatch.setattr("yeti.main.PgTransitions", lambda p: access.transitions)
    routines = MemoryHomeRoutines()
    monkeypatch.setattr("yeti.main.PgHomeRoutines", lambda p: routines)
    monkeypatch.setattr("yeti.main.refresh", refresh)
    access.where = where
    access.backend = backend
    app = create_app(settings)
    if idp:
        app.state.verifier.client = idp.client()
    # the default caller is on the tailnet
    return with_sign_in(TestClient(app, client=(peer, 50000)), users), users, access


class MemoryEmail:
    """People who can be emailed: everyone with a name, at example.test."""

    def __init__(self):
        self.log: list[dict] = []

    async def find_person(self, name):
        from yeti.connectors.email import Person

        return Person(uuid4(), name.title(), f"{name.lower()}@example.test")

    async def count_since(self, since):
        return len(self.log)

    async def record(self, to_user, subject, turn_id, approval_id, dev_redirected):
        self.log.append(dict(subject=subject, approval_id=approval_id))


# Setup only: a change to a person as if already approved. The approval itself is tested in
# test_permissions.py.
def set_person(client, person_id, fields: dict | None = None, grants: list[str] | None = None):
    person_id = UUID(str(person_id))
    access = client.app.state.access
    client.portal.call(access.update_person, person_id, fields or {}, grants, person_id)


def remove_person(client, person_id):
    client.portal.call(client.app.state.access.remove_person, UUID(str(person_id)))
