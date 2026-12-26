"""Phone approval keys: how the phone app proves a decision came from the approver's own phone.

`DeviceKeys.verify` is the phone implementation of `approvals.Verifier`, registered next to the
passkey one under the proof kind `device_key`. `ApprovalService` and `DiscordLinks` do not change.

The key is a P-256 key made inside the Secure Enclave (iOS) or the Keystore (Android). It never
leaves the phone and every use asks for Face ID or a fingerprint. Core only keeps the public half.

A decision is signed in three steps:
1. The app asks for a challenge for one approval, one decision and one of its own device ids. Core
   makes a random nonce, keeps it in the bus for two minutes and returns the exact message to sign.
2. The phone shows Face ID and signs that message (ECDSA, SHA-256, DER).
3. The decision carries {kind, device_id, nonce, signature}. Core takes the nonce out of the bus,
   which spends it whether right or wrong, rebuilds the message itself and checks the
   signature against the stored public key of that device, which must be the decider's active key.

Every failure is one `BadProof`, so a caller learns nothing about which part was wrong.
"""

import asyncio
import base64
import hmac
import json
import secrets
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from yeti.approvals import BadProof
from yeti.auth import User
from yeti.live import Bus
from yeti.reach import reaches_others

CHALLENGE_SECONDS = 120
FIRST_METHOD_MINUTES = 10
PLATFORMS = ("ios", "android")


@dataclass(frozen=True)
class PhoneKey:
    device_id: UUID
    platform: str
    public_key: bytes  # X9.63 uncompressed point, 65 bytes
    status: str = "active"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def message_for(approval_id: UUID, decision: str, device_id: UUID, nonce: str) -> bytes:
    return f"yeti.approval.v1\n{approval_id}\n{decision}\n{device_id}\n{nonce}".encode()


def public_point(given: str) -> bytes:
    """The P-256 public key as a 65 byte point. iOS sends the point, Android sends the encoded
    key (SubjectPublicKeyInfo), so both are accepted. Anything else raises ValueError."""
    raw = unb64(given)
    if len(raw) == 65 and raw[0] == 4:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    else:
        key = serialization.load_der_public_key(raw)
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            raise ValueError("not a P-256 key")
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def stored(point: bytes) -> str:
    """What goes in `devices.approval_pubkey` for a phone."""
    return json.dumps({"alg": "p256", "public_key": b64(point)})


def parse(device_id: UUID, platform: str, text: str, status: str = "active") -> PhoneKey:
    return PhoneKey(device_id, platform, unb64(json.loads(text)["public_key"]), status=status)


SIGN_IN_DAYS = 7


ADD_STALE = "Sign out and in again, then add this within 10 minutes of signing in."
REMOVE_STALE = "Sign in again, then remove this within 10 minutes of signing in."


class StaleSignIn(Exception):
    """A change to approval methods that needs a sign-in in the last ten minutes."""

    def __init__(self, words: str = ADD_STALE):
        super().__init__(words)
        self.words = words


def code_of(device_id: UUID) -> str:
    """Shown on the approval card and on the device being added, so a key put in its place by
    someone else is told apart."""
    return str(device_id)[:4].upper()


class DeviceKeys:
    def __init__(self, store, bus: Bus, approvals=None, outbox=None, live=None, clock=None):
        self._store = store
        self._bus = bus
        self.approvals = approvals
        self.outbox = outbox
        self.live = live
        self.clock = clock or (lambda: datetime.now(UTC))
        # one registration at a time for a person, or two "first" methods both start active.
        # shortcut: in this process only, a database lock if core ever runs as two
        self.locks: defaultdict[UUID, asyncio.Lock] = defaultdict(asyncio.Lock)

    @staticmethod
    def _removed_slot(user_id: UUID) -> str:
        return f"device:removed:{user_id}"

    @staticmethod
    def _slot(approval_id: UUID, decision: str, device_id: UUID) -> str:
        return f"device:challenge:{approval_id}:{decision}:{device_id}"

    @staticmethod
    def _sign_in_slot(user_id: UUID) -> str:
        return f"device:signed-in:{user_id}"

    async def signed_in(self, user: User) -> None:
        """Note when this person signed in. The dev login keeps no session, so this is its login
        time. Authentik's `auth_time` replaces it."""
        await self._bus.set(
            self._sign_in_slot(user.id), self.clock().isoformat(), SIGN_IN_DAYS * 86400
        )

    def _fresh(self, auth_time: datetime | None) -> bool:
        if auth_time is None:
            return False
        age = self.clock() - auth_time
        return -timedelta(seconds=60) <= age <= timedelta(minutes=FIRST_METHOD_MINUTES)

    async def status_for(self, user: User, *, auth_time: datetime | None, token: bool) -> str:
        """What a new approval method starts as. The person's first is `active` if they signed in
        within the last 10 minutes; anything after it is `pending` until an approval. With a real
        token, a first one that is not fresh is refused: nothing could ever approve it. The dev
        login keeps no session, so its sign-in time is the one `signed_in` noted."""
        if token and user.role == "guest":
            raise BadProof
        if token and auth_time and (raw := await self._bus.get(self._removed_slot(user.id))):
            # a sign-in from before a removal can't start again: a stolen token could otherwise
            # delete the person's phone and put its own in as the first
            if auth_time <= datetime.fromisoformat(raw):
                auth_time = None
        if not token and auth_time is None:
            if raw := await self._bus.get(self._sign_in_slot(user.id)):
                auth_time = datetime.fromisoformat(raw)
        first = not (
            await self._store.passkeys_of(user.id) or await self._store.phone_keys_of(user.id)
        )
        if first and self._fresh(auth_time):
            return "active"
        if first and token:
            raise StaleSignIn
        return "pending"

    async def register(
        self,
        user: User,
        platform: str,
        public_key: str,
        *,
        auth_time: datetime | None = None,
        token: bool = False,
    ) -> tuple[UUID, str]:
        """Register a phone key. `token`: signed in with an access token, whose `auth_time` is
        then the only sign-in time there is. A pending key of the same platform that was never
        approved is dropped: one at a time. Returns (device_id, status).
        """
        if user.id is None or user.role == "guest" or platform not in PLATFORMS:
            raise BadProof
        try:
            point = public_point(public_key)
        except (ValueError, TypeError):
            raise BadProof from None

        async with self.locks[user.id]:
            status = await self.status_for(user, auth_time=auth_time, token=token)

            for p in await self._store.phones(user.id):
                if p["status"] == "pending" and p["platform"] == platform:
                    await self._store.remove_phone(p["id"])
            device_id = await self._store.add_phone_key(
                user.id, platform, stored(point), status=status
            )

        await self.added(user, device_id, platform, status)
        return device_id, status

    async def added(self, user: User, device_id: UUID, platform: str, status: str) -> None:
        """Ask for the approval a pending method needs, and tell the person either way."""
        dev_name = {"ios": "iPhone", "android": "Android phone", "web": "browser"}[platform]
        if status == "pending" and self.approvals:
            # the key this one replaced is gone, so its card goes too
            for old in await self.approvals.store.asked_by(user.id, "devices", self.clock()):
                if old.action["input"].get("platform") == platform:
                    await self.approvals.withdraw(user, old)
            summary = f"Use a new {dev_name} for approvals? Code {code_of(device_id)}."
            need = SimpleNamespace(
                summary=summary,
                action={
                    "server": "devices",
                    "tool": "AddDevice",
                    "input": {
                        "device_id": str(device_id),
                        "user_id": str(user.id),
                        "platform": platform,
                    },
                    "device": f"This {dev_name}",  # what the sheet's Device row says
                },
            )
            await self.approvals.request(user, user, "own", None, need, summary=summary)

        # Announcements
        if self.live:
            await self.live.emit(
                [user.id],
                {
                    "type": "device.registered",
                    "device_id": str(device_id),
                    "platform": platform,
                    "status": status,
                },
            )
        await self._announce(
            user.id,
            f"A new {dev_name} was added for approvals. Not you? Remove it in Settings.",
        )

    async def _announce(self, user_id: UUID, text: str) -> None:
        """Every add and removal is told on the web (a notice toast), to the person's other phones
        (a push) and on Discord when they have it linked."""
        if self.live:
            await self.live.emit(
                [user_id],
                {
                    "type": "routine.notice",
                    "kind": "device_announcement",
                    "day": self.clock().date().isoformat(),
                    "text": text,
                    "buttons": [],
                },
            )
        if self.outbox:
            await self.outbox.announce(user_id, text)

    async def challenge(
        self, user: User, approval_id: UUID, decision: str, device_id: UUID
    ) -> dict:
        """A fresh nonce and the message to sign. Only for one of the caller's own ACTIVE phones."""
        mine = {k.device_id for k in await self._store.phone_keys_of(user.id)}
        if device_id not in mine:
            raise BadProof
        nonce = secrets.token_urlsafe(32)
        await self._bus.set(self._slot(approval_id, decision, device_id), nonce, CHALLENGE_SECONDS)
        message = message_for(approval_id, decision, device_id, nonce)
        return {
            "device_id": str(device_id),
            "nonce": nonce,
            "message": message.decode(),
            "expires_in": CHALLENGE_SECONDS,
        }

    async def verify(self, decider: User, approval, decision: str, proof: dict) -> UUID | None:
        try:
            device_id = UUID(str(proof.get("device_id")))
            nonce, signature = str(proof["nonce"]), unb64(str(proof["signature"]))
        except (KeyError, ValueError, TypeError):
            raise BadProof from None
        # the nonce is spent first, so every try uses it up, right or wrong
        issued = await self._bus.take(self._slot(approval.id, decision, device_id))
        if issued is None or not hmac.compare_digest(issued.encode(), nonce.encode()):
            raise BadProof
        keys = {k.device_id: k for k in await self._store.phone_keys_of(decider.id)}
        key = keys.get(device_id)
        if key is None or key.status != "active":
            raise BadProof  # not this person's own active device, or it was removed/pending
        try:
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key.public_key).verify(
                signature,
                message_for(approval.id, decision, device_id, nonce),
                ec.ECDSA(hashes.SHA256()),
            )
        except (InvalidSignature, ValueError):
            raise BadProof from None
        await self._store.touch_device(device_id)
        return device_id

    async def activate(self, device_id: UUID, user_id: UUID) -> bool:
        """Activate a pending key, which then replaces the person's old active phone of that
        platform. A key that is not pending, or is someone else's, is left alone."""
        async with self.locks[user_id]:  # a removal can't land between the check and the write
            if not await self._store.activate_passkey(device_id, user_id):
                mine = await self._store.phones(user_id)
                if not any(p["id"] == device_id and p["status"] == "pending" for p in mine):
                    return False
                await self._store.activate_phone_key(device_id, user_id)
        if self.live:
            await self.live.emit(
                [user_id],
                {"type": "device.activated", "device_id": str(device_id)},
            )
        return True

    async def remove(
        self,
        device_id: UUID,
        by: User,
        *,
        auth_time: datetime | None = None,
        token: bool = False,
        web: bool = False,
    ) -> bool:
        """Remove a phone key, or with `web` a passkey: your own, or anyone's for Arnav. With a
        token it needs a fresh sign-in, so an old stolen one can't strip devices. False: no such
        device for this person."""
        find = self._store.passkey_owner if web else self._store.phone_owner
        owner = await find(device_id)
        if owner is None or (owner != by.id and not reaches_others(by)):
            return False
        if token and not self._fresh(auth_time):
            raise StaleSignIn(REMOVE_STALE)
        ttl = (FIRST_METHOD_MINUTES + 2) * 60  # as long as an older sign-in could count as fresh
        # never between a registration's "may this start active?" and its insert
        async with self.locks[owner]:
            # noted first: if this fails, the device stays
            await self._bus.set(self._removed_slot(owner), self.clock().isoformat(), ttl)
            await (self._store.remove_passkey if web else self._store.remove_phone)(device_id)
        if self.live:
            await self.live.emit(
                [owner],
                {"type": "device.removed", "device_id": str(device_id)},
            )
        what = "browser" if web else "phone"
        await self._announce(
            owner, f"A {what} was removed from approvals. Not you? Check Settings."
        )
        return True
