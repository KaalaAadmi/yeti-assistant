"""Phone approval keys: how the phone app proves a decision came from the approver's own phone.

`DeviceKeys.verify` is the phone implementation of `approvals.Verifier`, registered next to the
passkey one under the proof kind `device_key`. `ApprovalService` and `DiscordLinks` do not change.

The key is a P-256 key made inside the Secure Enclave (iOS) or the Keystore (Android). It never
leaves the phone and every use asks for Face ID or a fingerprint. Core only keeps the public half.

A decision is signed in three steps.
1. The app asks for a challenge for one approval, one decision and one of its own device ids. Core
   makes a random nonce, keeps it in the bus for two minutes and returns the exact message to sign.
2. The phone shows Face ID and signs that message (ECDSA, SHA-256, DER).
3. The decision carries {kind, device_id, nonce, signature}. Core takes the nonce out of the bus,
   which spends it whether the rest is right or wrong, rebuilds the message itself and checks the
   signature against the stored public key of that device, which must be the decider's own.

Every failure is one `BadProof`, so a caller learns nothing about which part was wrong.
"""

import base64
import hmac
import json
import secrets
from dataclasses import dataclass
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from yeti.approvals import BadProof
from yeti.auth import User
from yeti.live import Bus

CHALLENGE_SECONDS = 120
PLATFORMS = ("ios", "android")


@dataclass(frozen=True)
class PhoneKey:
    device_id: UUID
    platform: str
    public_key: bytes  # X9.63 uncompressed point, 65 bytes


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


def parse(device_id: UUID, platform: str, text: str) -> PhoneKey:
    return PhoneKey(device_id, platform, unb64(json.loads(text)["public_key"]))


class DeviceKeys:
    def __init__(self, store, bus: Bus):
        self._store, self._bus = store, bus

    @staticmethod
    def _slot(approval_id: UUID, decision: str, device_id: UUID) -> str:
        return f"device:challenge:{approval_id}:{decision}:{device_id}"

    async def register(self, user: User, platform: str, public_key: str) -> UUID:
        """Keep this phone's public key for this person. An older key for the same kind of phone
        is replaced, so a phone that lost its key by a Face ID change registers again."""
        if user.id is None or user.role == "guest" or platform not in PLATFORMS:
            raise BadProof
        try:
            point = public_point(public_key)
        except (ValueError, TypeError):
            raise BadProof from None
        return await self._store.replace_phone_key(user.id, platform, stored(point))

    async def challenge(
        self, user: User, approval_id: UUID, decision: str, device_id: UUID
    ) -> dict:
        """A fresh nonce and the message to sign. Only for one of the caller's own phones."""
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
        if key is None:
            raise BadProof  # not this person's own device, or it was removed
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
