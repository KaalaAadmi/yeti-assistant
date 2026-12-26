"""Push notifications for YETI.

Direct to Apple (APNs) over HTTP/2 with token authentication (.p8 key).
A push carries no private content: only the title ("YETI"), a fixed line per kind, the notice id,
the kind and the badge count. `payload_for` is the one place that builds it, for the real sender,
the fake one and the tests.

HTTP/2 client: `httpx2` with its `http2` extra (it was already a dependency, and APNs only speaks
HTTP/2). The provider token is signed with PyJWT (ES256).
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID

log = logging.getLogger(__name__)

TITLE = "YETI"

FIXED_LINES = {
    "approval": "Something needs your approval",
    "approval_needed": "Something needs your approval",
    "add_device": "Something needs your approval",
    "device_announcement": "Your approval phones changed. Not you? Open Settings.",
    "reminder": "Reminder",
    "brief": "Your morning brief is ready",
    "morning_brief": "Your morning brief is ready",
    "night_before": "Office or home tomorrow?",
    "running_late": "You're running late",
    "backup_failed": "A backup failed. Open YETI.",
}

# The notification categories the app registers (they carry the buttons).
CATEGORY_MAP = {
    "reminder": "reminder",
    "night_before": "night_before",
    "running_late": "running_late",
    "approval": "approval",
    "approval_needed": "approval",
    "add_device": "approval",
}

# Kinds that go to the approver's phones. They have no buttons: a tap opens the sheet.
APPROVAL_KINDS = frozenset({"approval", "approval_needed", "add_device"})
# What a button may do, per kind. Any other kind (approvals, announcements) has no buttons.
ACTIONS = {
    "reminder": {"done", "in_1_hour", "accept", "decline"},
    "night_before": {"office", "home", "off"},
    "running_late": {"go_in", "work_from_home"},
}

SENT, GONE, RETRY = "sent", "gone", "retry"


def fixed_line_for(kind: str) -> str:
    """The fixed zero-content line for this kind of notice. ValueError for an unknown kind."""
    if kind not in FIXED_LINES:
        raise ValueError(f"Unknown notice kind {kind!r}; push notifications only allow fixed lines")
    return FIXED_LINES[kind]


def payload_for(kind: str, notice_id: UUID, badge: int) -> dict:
    """The whole push body. Nothing else is ever added to it."""
    aps = {
        "alert": {"title": TITLE, "body": fixed_line_for(kind)},
        "badge": badge,
        "sound": "default",
    }
    if category := CATEGORY_MAP.get(kind):
        aps["category"] = category
    # expo-notifications reads a remote push's custom data from the top-level "body" key only
    # (ios/ExpoNotifications/Notifications/NotificationRecords.swift, serializedNotificationData).
    return {"aps": aps, "body": {"notice_id": str(notice_id), "kind": kind}}


class PushSender(Protocol):
    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> str:
        """One push to one device token. Returns SENT, GONE (Apple says 410: the token is dead) or
        RETRY (anything else that might work later)."""
        ...


@dataclass
class FakePushSender:
    sent: list[dict] = field(default_factory=list)
    unregistered_tokens: set[str] = field(default_factory=set)
    fail_next: int = 0  # the next this many sends answer RETRY

    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> str:
        payload = payload_for(kind, notice_id, badge)
        if token in self.unregistered_tokens:
            return GONE
        if self.fail_next:
            self.fail_next -= 1
            return RETRY
        self.sent.append(
            {
                "token": token,
                "kind": kind,
                "notice_id": str(notice_id),
                "badge": badge,
                "payload": payload,
                "sent_at": datetime.now(UTC),
            }
        )
        return SENT


PROVIDER_TOKEN_SECONDS = 40 * 60  # Apple wants a fresh one every 20 to 60 minutes, not per push


class ApnsPushSender:
    """Sends pushes straight to Apple with a `.p8` key. The key, key id and team id exist only at
    home. Pass `client` (an httpx2 AsyncClient) to test without a network."""

    def __init__(
        self,
        key_p8: str | bytes,
        key_id: str,
        team_id: str,
        bundle_id: str,
        *,
        sandbox: bool = False,
        client=None,
        clock: Callable[[], float] = time.time,
    ):
        self.key_p8, self.key_id, self.team_id, self.bundle_id = key_p8, key_id, team_id, bundle_id
        self.host = "api.sandbox.push.apple.com" if sandbox else "api.push.apple.com"
        self._client = client
        self._clock = clock
        self._jwt: tuple[str, float] | None = None

    def _provider_token(self) -> str:
        import jwt

        now = self._clock()
        if self._jwt is None or now - self._jwt[1] > PROVIDER_TOKEN_SECONDS:
            token = jwt.encode(
                {"iss": self.team_id, "iat": int(now)},
                self.key_p8,
                algorithm="ES256",
                headers={"kid": self.key_id},
            )
            self._jwt = (token, now)
        return self._jwt[0]

    def _http(self):
        if self._client is None:
            import httpx2

            self._client = httpx2.AsyncClient(http2=True, timeout=10.0)
        return self._client

    async def send(self, token: str, kind: str, notice_id: UUID, badge: int) -> str:
        payload = payload_for(kind, notice_id, badge)
        headers = {
            "authorization": f"bearer {self._provider_token()}",
            "apns-topic": self.bundle_id,
            "apns-push-type": "alert",
            "apns-priority": "10",
        }
        try:
            resp = await self._http().post(
                f"https://{self.host}/3/device/{token}", json=payload, headers=headers
            )
        except Exception:  # boundary: a network failure is retried, never fatal
            log.exception("APNs request failed")
            return RETRY
        if resp.status_code == 200:
            return SENT
        if resp.status_code == 410:
            return GONE
        if resp.status_code == 403:
            self._jwt = None  # the provider token was refused: make a new one next time
        log.warning("APNs answered %s", resp.status_code)
        return RETRY


def make_sender(settings) -> PushSender | None:
    """The real sender when the APNs key is configured. In development, a fake that only records.
    In production without a key, none: notices then go to Discord."""
    if settings.apns_key_path and settings.apns_key_id and settings.apns_team_id:
        key = Path(settings.apns_key_path).read_text()
        return ApnsPushSender(
            key,
            settings.apns_key_id,
            settings.apns_team_id,
            settings.apns_bundle_id,
            sandbox=settings.apns_sandbox,
        )
    if settings.is_dev:
        return FakePushSender()
    log.info("No APNs key configured: notices go to Discord, not to phones")
    return None
