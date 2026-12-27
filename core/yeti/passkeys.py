"""Passkeys: how the web app proves that a decision came from the approver's own device.

`Passkeys.verify` is the web implementation of `approvals.Verifier`. The store it needs has
`passkeys_of`, `add_passkey` and `set_sign_count`. A phone device-key verifier
(milestone 12) registers next to it under another proof `kind`; `ApprovalService` does not change.

The challenge for a decision is HMAC(secret key, "<approval id>:<decision>"). It is stateless, so a
restart cannot lose it, and a signature for one approval or one decision is useless for another.
The registration challenge is random and kept in Valkey for five minutes, so any core process can
check it.
"""

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from uuid import UUID

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from yeti.approvals import Approval, BadProof
from yeti.auth import User
from yeti.live import Bus
from yeti.settings import Settings

REGISTRATION_SECONDS = 300


@dataclass(frozen=True)
class Passkey:
    device_id: UUID
    credential_id: str  # base64url
    public_key: bytes
    sign_count: int

    def stored(self) -> str:
        return json.dumps(
            {
                "credential_id": self.credential_id,
                "public_key": bytes_to_base64url(self.public_key),
                "sign_count": self.sign_count,
            }
        )

    @classmethod
    def parse(cls, device_id: UUID, stored: str) -> "Passkey":
        raw = json.loads(stored)
        public_key = base64url_to_bytes(raw["public_key"])
        return cls(device_id, raw["credential_id"], public_key, raw["sign_count"])


class Passkeys:
    def __init__(self, settings: Settings, store, bus: Bus):
        self._s, self._store, self._bus = settings, store, bus

    def challenge_for(self, approval_id: UUID, decision: str) -> bytes:
        key = self._s.yeti_secret_key.encode()
        return hmac.new(key, f"{approval_id}:{decision}".encode(), hashlib.sha256).digest()

    async def decision_options(self, user: User, approval_id: UUID, decision: str) -> dict:
        mine = await self._store.passkeys_of(user.id)
        options = generate_authentication_options(
            rp_id=self._s.webauthn_rp_id,
            challenge=self.challenge_for(approval_id, decision),
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id)) for p in mine
            ],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        return json.loads(options_to_json(options))

    async def verify(
        self, decider: User, approval: Approval, decision: str, proof: dict
    ) -> UUID | None:
        credential = proof.get("credential")
        if not isinstance(credential, dict):
            raise BadProof
        mine = {p.credential_id: p for p in await self._store.passkeys_of(decider.id)}
        key = mine.get(str(credential.get("id")))
        if key is None:
            raise BadProof  # not one of this person's own registered devices
        try:
            checked = verify_authentication_response(
                credential=credential,
                expected_challenge=self.challenge_for(approval.id, decision),
                expected_rp_id=self._s.webauthn_rp_id,
                expected_origin=self._s.webauthn_origin,
                credential_public_key=key.public_key,
                credential_current_sign_count=key.sign_count,
                require_user_verification=True,
            )
        except (InvalidAuthenticationResponse, ValueError, KeyError, TypeError):
            raise BadProof from None
        await self._store.set_sign_count(key.device_id, checked.new_sign_count)
        return key.device_id

    async def registration_options(self, user: User) -> dict:
        challenge = secrets.token_bytes(32)
        await self._bus.set(
            f"passkey:register:{user.id}", bytes_to_base64url(challenge), REGISTRATION_SECONDS
        )
        mine = await self._store.passkeys_of(user.id)
        options = generate_registration_options(
            rp_id=self._s.webauthn_rp_id,
            rp_name=self._s.webauthn_rp_name,
            user_name=user.display_name,
            user_id=user.id.bytes,
            challenge=challenge,
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id)) for p in mine
            ],
            authenticator_selection=AuthenticatorSelectionCriteria(
                user_verification=UserVerificationRequirement.REQUIRED
            ),
        )
        return json.loads(options_to_json(options))

    async def register(self, user: User, credential: dict, status: str = "active") -> UUID:
        stored = await self._bus.take(f"passkey:register:{user.id}")  # a try uses it up
        if stored is None:
            raise BadProof
        challenge = base64url_to_bytes(stored)
        try:
            checked = verify_registration_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=self._s.webauthn_rp_id,
                expected_origin=self._s.webauthn_origin,
                require_user_verification=True,
            )
        except (InvalidRegistrationResponse, ValueError, KeyError, TypeError):
            raise BadProof from None
        key = Passkey(
            UUID(int=0),
            bytes_to_base64url(checked.credential_id),
            checked.credential_public_key,
            checked.sign_count,
        )
        return await self._store.add_passkey(user.id, key.stored(), status)
