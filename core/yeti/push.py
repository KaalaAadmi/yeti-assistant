"""Push notifications for YETI.

Direct to Apple (APNs) over HTTP/2 with token authentication (.p8 key).
A push carries no private content: only title ("YETI"), a fixed line per kind,
notice id, kind and badge count.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
import logging
from typing import Protocol
from uuid import UUID

log = logging.getLogger(__name__)

FIXED_LINES = {
    "approval": "Something needs your approval",
    "approval_needed": "Something needs your approval",
    "add_device": "Something needs your approval",
    "reminder": "Reminder",
    "brief": "Your morning brief is ready",
    "morning_brief": "Your morning brief is ready",
    "night_before": "Office or home tomorrow?",
    "running_late": "You're running late",
}

CATEGORY_MAP = {
    "reminder": "reminder",
    "night_before": "night_before",
    "running_late": "running_late",
    "approval": "approval",
    "approval_needed": "approval",
    "add_device": "approval",
}


def fixed_line_for(kind: str) -> str:
    """Return the fixed zero-content line for this kind of notice.
    Raises ValueError if kind is not in the allowlist.
    """
    if kind not in FIXED_LINES:
        raise ValueError(f"Unknown notice kind {kind!r}; push notifications only allow fixed lines")
    return FIXED_LINES[kind]


class PushSender(Protocol):
    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> bool:
        """Send a push notification to one device token.
        Returns True if delivered, False if token is unregistered (410).
        """
        ...


@dataclass
class FakePushSender:
    sent: list[dict] = field(default_factory=list)
    unregistered_tokens: set[str] = field(default_factory=set)

    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> bool:
        line = fixed_line_for(kind)
        category = CATEGORY_MAP.get(kind)
        if token in self.unregistered_tokens:
            return False
        self.sent.append(
            {
                "token": token,
                "kind": kind,
                "notice_id": str(notice_id),
                "badge": badge,
                "title": "YETI",
                "body": line,
                "category": category,
                "sent_at": datetime.now(UTC),
            }
        )
        return True


class ApnsPushSender:
    """Sends APNs pushes using HTTP/2 and JWT authentication with an Apple .p8 key.
    Used in production / home environment.
    """

    def __init__(
        self,
        key_p8: str | bytes,
        key_id: str,
        team_id: str,
        bundle_id: str,
        *,
        production: bool = True,
    ):
        self.key_p8 = key_p8
        self.key_id = key_id
        self.team_id = team_id
        self.bundle_id = bundle_id
        self.production = production

    def _token(self) -> str:
        import time
        import jwt
        now = int(time.time())
        headers = {"alg": "ES256", "kid": self.key_id}
        payload = {"iss": self.team_id, "iat": now}
        return jwt.encode(payload, self.key_p8, algorithm="ES256", headers=headers)

    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> bool:
        import httpx
        line = fixed_line_for(kind)
        category = CATEGORY_MAP.get(kind)
        host = "api.push.apple.com" if self.production else "api.sandbox.push.apple.com"
        url = f"https://{host}/3/device/{token}"
        auth_header = f"bearer {self._token()}"

        payload = {
            "aps": {
                "alert": {"title": "YETI", "body": line},
                "badge": badge,
                "sound": "default",
            },
            "notice_id": str(notice_id),
            "kind": kind,
        }
        if category:
            payload["aps"]["category"] = category

        headers = {
            "authorization": auth_header,
            "apns-topic": self.bundle_id,
            "apns-push-type": "alert",
            "apns-priority": "10",
        }

        try:
            async with httpx.AsyncClient(http2=True, timeout=10.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
                if resp.status_code == 200:
                    return True
                if resp.status_code == 410:
                    log.info("APNs token %s is unregistered (410)", token[:8])
                    return False
                log.warning("APNs error %d: %s", resp.status_code, resp.text)
                return True
        except Exception:
            log.exception("Failed to send APNs push to %s", token[:8])
            return True
