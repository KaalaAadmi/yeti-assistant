"""YETI's own mailbox. One tool, `send(person, subject, body)`, to people linked to YETI only.

The tool takes a person, never an address: no free-form recipient, no CC, BCC or attachments.
Every send is `sensitive` (an approval on the owner's device) while `require_approval` is on.
Email leaves the house through Yahoo, so a turn that touched private data may not send it.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import urlparse
from uuid import UUID

import aiosmtplib

from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, ToolResult, TurnContext
from yeti.credentials import Credential

log = logging.getLogger(__name__)

DAILY_LIMIT = 20
DEV_SUBJECT_PREFIX = "[YETI dev]"
ONLY_HOUSE = "I can only email people in the house."


@dataclass(frozen=True)
class Person:
    id: UUID
    display_name: str
    email: str | None


class EmailStore(Protocol):
    async def find_person(self, name: str) -> Person | None: ...
    async def count_since(self, since: datetime) -> int: ...
    async def record(
        self,
        to_user: UUID,
        subject: str,
        turn_id: UUID | None,
        approval_id: UUID | None,
        dev_redirected: bool,
    ) -> None: ...


class Transport(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class SmtpTransport:
    """Implicit TLS (smtps, port 465), as the `email` item's URI says."""

    def __init__(self, cred: Credential):
        uri = urlparse(cred.base_url or "")
        if uri.scheme != "smtps" or not uri.hostname:
            raise Refused("The email item's URL must look like smtps://smtp.mail.yahoo.com:465")
        self._host, self._port = uri.hostname, uri.port or 465
        self._user, self._password = cred.username or "", cred.secret

    async def send(self, message: EmailMessage) -> None:
        await aiosmtplib.send(
            message,
            hostname=self._host,
            port=self._port,
            use_tls=True,
            username=self._user,
            password=self._password,
        )

    @property
    def sender(self) -> str:
        return self._user


class FakeTransport:
    """Development without DEV_EMAIL_TO: nothing leaves the machine."""

    sender = "yeti@fake.invalid"

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class Email:
    def __init__(
        self,
        transport: Transport,
        store: EmailStore,
        *,
        dev_redirect_to: str | None = None,
        require_approval: bool = True,
        fake: bool = False,
        delay_ms: int = 0,
    ):
        self._delay = delay_ms / 1000  # FAKE_TOOL_DELAY_MS, fake mode only
        self._transport, self._store = transport, store
        self._dev_to = dev_redirect_to  # set only in development
        self._require_approval = require_approval  # email.require_approval, default true
        self.fake = fake

    async def send(
        self,
        ctx: TurnContext,
        person: str,
        subject: str,
        body: str,
        approval_id: UUID | None = None,
    ) -> ToolResult:
        if ctx.touched_private:
            raise Refused(
                "That involves private information, and email leaves the house. "
                "I can send it in the app or by Discord DM instead."
            )
        recipient = await self._store.find_person(person) if "@" not in person else None
        if recipient is None or not recipient.email:
            raise Refused(ONLY_HOUSE)
        used = await self._store.count_since(datetime.now(UTC) - timedelta(days=1))
        if used >= DAILY_LIMIT:
            raise Refused(
                f"I've already sent {DAILY_LIMIT} emails in the last 24 hours. Try again later."
            )
        if self._require_approval and approval_id is None:
            raise NeedsApproval(
                f"Email to {recipient.display_name}: {subject}\n\n{body}",
                {
                    "server": "email",
                    "tool": "send_email",
                    "input": {"person": recipient.display_name, "subject": subject, "body": body},
                },
                own=recipient.id == ctx.user_id,  # only yourself: you approve; anyone else: Arnav
            )

        if self.fake and self._delay:
            await asyncio.sleep(self._delay)
        message = EmailMessage()
        message["From"] = self._transport.sender
        message["To"] = self._dev_to or recipient.email
        message["Subject"] = (
            f"{DEV_SUBJECT_PREFIX} (for {recipient.display_name}) {subject}"
            if self._dev_to
            else subject
        )
        message.set_content(body)
        try:
            await self._transport.send(message)
        except Exception as err:  # boundary: SMTP and network errors
            log.warning("email send failed (%s)", type(err).__name__)
            raise ConnectorError("I couldn't send that email.") from None
        await self._store.record(
            recipient.id, subject, ctx.turn_id, approval_id, dev_redirected=self._dev_to is not None
        )
        if self.fake:
            log.info(
                "email to %s answered from fake data: nothing was sent", recipient.display_name
            )
        return ToolResult(f"Emailed {recipient.display_name}.", fake=self.fake)
