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
   which spends it whether the rest is right or wrong, rebuilds the message itself and checks the
   signature against the stored public key of that device, which must be the decider's own active device.

Every failure is one `BadProof`, so a caller learns nothing about which part was wrong.
"""

import base64
from datetime import UTC, datetime, timedelta
import hmac
import json
import secrets
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from yeti.approvals import BadProof
from yeti.auth import User
from yeti.live import Bus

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


class DeviceKeys:
    def __init__(self, store, bus: Bus, approvals=None, outbox=None, live=None, clock=None):
        self._store = store
        self._bus = bus
        self.approvals = approvals
        self.outbox = outbox
        self.live = live
        self.clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _slot(approval_id: UUID, decision: str, device_id: UUID) -> str:
        return f"device:challenge:{approval_id}:{decision}:{device_id}"

    async def register(
        self,
        user: User,
        platform: str,
        public_key: str,
        *,
        auth_time: datetime | None = None,
        now: datetime | None = None,
    ) -> tuple[UUID, str]:
        """Register a phone key.
        - First method: a person with no passkey and no active phone activates immediately if within 10 min.
        - Otherwise starts as pending and an `add_device` approval is created.
        Returns (device_id, status).
        """
        if user.id is None or user.role == "guest" or platform not in PLATFORMS:
            raise BadProof
        try:
            point = public_point(public_key)
        except (ValueError, TypeError):
            raise BadProof from None

        cur_now = now or self.clock()
        passkeys = await self._store.passkeys_of(user.id)
        active_phones = await self._store.phone_keys_of(user.id)
        has_existing_methods = bool(passkeys or active_phones)

        # First method window check
        if not has_existing_methods:
            is_recent = True
            if auth_time is not None and (cur_now - auth_time) > timedelta(minutes=FIRST_METHOD_MINUTES):
                is_recent = False
            status = "active" if is_recent else "pending"
        else:
            status = "pending"

        device_id = await self._store.add_phone_key(user.id, platform, stored(point), status=status)

        dev_name = "iPhone" if platform == "ios" else "Android phone"
        if status == "pending" and self.approvals:
            summary = f"Use a new {dev_name} for approvals?"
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
        if self.outbox:
            await self.outbox.dm_linked(
                user.id,
                f"A new {dev_name} was added for approvals. Not you? Remove it in Settings.",
            )

        return device_id, status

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

    async def activate(self, device_id: UUID, user_id: UUID) -> None:
        """Activate a pending device key, replacing any prior active phone for that platform."""
        await self._store.activate_phone_key(device_id, user_id)
        if self.live:
            await self.live.emit(
                [user_id],
                {"type": "device.activated", "device_id": str(device_id)},
            )

    async def remove(self, device_id: UUID, by: User) -> None:
        """Remove a phone key."""
        owner = await self._store.phone_owner(device_id)
        if owner is None or (owner != by.id and by.role != "owner"):
            return
        await self._store.remove_phone(device_id)
        if self.live:
            await self.live.emit(
                [owner],
                {"type": "device.removed", "device_id": str(device_id)},
            )
        if self.outbox and owner:
            await self.outbox.dm_linked(
                owner,
                "A phone was removed from approvals. Not you? Check Settings.",
            )
