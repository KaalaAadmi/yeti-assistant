from datetime import datetime
from uuid import uuid4

import pytest

from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, TurnContext
from yeti.connectors.email import DAILY_LIMIT, Email, FakeTransport, Person, SmtpTransport
from yeti.credentials import Credential

CLEAN = TurnContext(turn_id=uuid4(), touched_private=False)
PRIVATE = TurnContext(turn_id=uuid4(), touched_private=True)
APPROVAL = uuid4()
ANA = Person(uuid4(), "Ana", "ana@example.com")
NO_EMAIL = Person(uuid4(), "Bo", None)


class MemoryStore:
    def __init__(self, sent_today=0):
        self.people = {"ana": ANA, "bo": NO_EMAIL}
        self.log: list[dict] = []
        self.sent_today = sent_today

    async def find_person(self, name):
        return self.people.get(name.lower())

    async def count_since(self, since):
        assert isinstance(since, datetime)
        return self.sent_today + len(self.log)

    async def record(self, to_user, subject, turn_id, approval_id, dev_redirected):
        self.log.append(
            dict(
                to_user=to_user,
                subject=subject,
                turn_id=turn_id,
                approval_id=approval_id,
                dev_redirected=dev_redirected,
            )
        )


def make(store=None, **kw):
    transport, store = FakeTransport(), store or MemoryStore()
    return Email(transport, store, **kw), transport, store


@pytest.mark.parametrize("who", ["someone@else.com", "ana@example.com", "Nobody", "Bo", ""])
async def test_refuses_addresses_unknown_people_and_people_without_users_email(who):
    email, transport, _ = make()
    with pytest.raises(Refused, match="only email people in the house"):
        await email.send(CLEAN, who, "Hi", "Hello", approval_id=APPROVAL)
    assert transport.sent == []


async def test_a_send_needs_an_approval_and_nothing_goes_out_before_it():
    email, transport, store = make()
    with pytest.raises(NeedsApproval) as needs:
        await email.send(CLEAN, "Ana", "Dinner", "Pasta at 7")
    assert (
        "Ana" in needs.value.summary
        and "Dinner" in needs.value.summary
        and "Pasta at 7" in needs.value.summary
    )
    assert transport.sent == [] and store.log == []


async def test_it_sends_once_approved_and_logs_without_the_body():
    email, transport, store = make()
    result = await email.send(CLEAN, "ana", "Dinner", "Pasta at 7", approval_id=APPROVAL)
    assert len(transport.sent) == 1 and result.text == "Emailed Ana."
    message = transport.sent[0]
    assert message["To"] == "ana@example.com" and message["Subject"] == "Dinner"
    assert message.get_content().strip() == "Pasta at 7"
    assert store.log == [
        dict(
            to_user=ANA.id,
            subject="Dinner",
            turn_id=CLEAN.turn_id,
            approval_id=APPROVAL,
            dev_redirected=False,
        )
    ]
    assert "Pasta" not in str(store.log)


async def test_the_approval_requirement_can_be_relaxed():
    email, transport, _ = make(require_approval=False)
    await email.send(CLEAN, "Ana", "Hi", "Hello")
    assert len(transport.sent) == 1


async def test_refused_after_private_data_even_with_an_approval():
    email, transport, store = make()
    with pytest.raises(Refused, match="app or by Discord DM"):
        await email.send(PRIVATE, "Ana", "Hi", "Hello", approval_id=APPROVAL)
    assert transport.sent == [] and store.log == []


async def test_in_development_every_email_goes_to_dev_email_to_with_the_prefix():
    email, transport, store = make(dev_redirect_to="arnav@example.com")
    await email.send(CLEAN, "Ana", "Dinner", "Pasta", approval_id=APPROVAL)
    message = transport.sent[0]
    assert message["To"] == "arnav@example.com"
    assert message["Subject"] == "[YETI dev] (for Ana) Dinner"
    assert "ana@example.com" not in str(message)
    assert store.log[0]["dev_redirected"] is True


async def test_the_daily_limit_holds():
    email, transport, _ = make(MemoryStore(sent_today=DAILY_LIMIT - 1))
    await email.send(CLEAN, "Ana", "Last one", "ok", approval_id=APPROVAL)
    with pytest.raises(Refused, match="20 emails"):
        await email.send(CLEAN, "Ana", "One too many", "no", approval_id=APPROVAL)
    assert len(transport.sent) == 1


async def test_a_failed_send_is_not_logged_and_does_not_leak_the_error(caplog):
    class Broken:
        sender = "yeti@x"

        async def send(self, message):
            raise OSError("auth failed for password yahoo-app-password-xyz987654")

    store = MemoryStore()
    with pytest.raises(ConnectorError, match="couldn't send") as err:
        await Email(Broken(), store).send(CLEAN, "Ana", "Hi", "Hello", approval_id=APPROVAL)
    assert store.log == []
    assert "yahoo-app-password" not in str(err.value)
    assert all("yahoo-app-password" not in r.getMessage() for r in caplog.records)


async def test_smtp_transport_uses_implicit_tls_from_the_items_uri(monkeypatch):
    captured = {}

    async def fake_send(message, **kwargs):
        captured.update(kwargs, message=message)

    monkeypatch.setattr("yeti.connectors.email.aiosmtplib.send", fake_send)
    cred = Credential(
        "email", "yeti@yahoo.com", "app-password-0123456789", "smtps://smtp.mail.yahoo.com:465"
    )
    transport = SmtpTransport(cred)
    email, _, _ = make()
    email._transport = transport
    await email.send(CLEAN, "Ana", "Hi", "Hello", approval_id=APPROVAL)
    assert (captured["hostname"], captured["port"], captured["use_tls"]) == (
        "smtp.mail.yahoo.com",
        465,
        True,
    )
    assert captured["message"]["From"] == "yeti@yahoo.com"


def test_smtp_transport_refuses_a_non_smtps_url():
    with pytest.raises(Refused):
        SmtpTransport(Credential("email", "u", "p" * 20, "smtp://smtp.mail.yahoo.com:25"))
