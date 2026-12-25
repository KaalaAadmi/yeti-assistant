"""Doc 28 B1 and doc 29 B5: what a push may carry, where a notice goes, and what a button may do.
Each test names the deliberate break it was run against (its "Mutation:" line)."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from tests.test_device_approval import add_phone, marcos_request
from tests.test_device_keys import phone_for
from tests.test_permissions import ARNAV, PRIYA, world
from yeti.clock import FixedClock
from yeti.outbox import PUSH_BACKOFF
from yeti.push import (
    FIXED_LINES,
    GONE,
    RETRY,
    SENT,
    ApnsPushSender,
    FakePushSender,
    make_sender,
    payload_for,
)

NOW = datetime(2026, 3, 3, 9, 0, tzinfo=UTC)
APS_KEYS = {"alert", "badge", "sound", "category"}


def run(coro):
    return asyncio.run(coro)


def owner_with_phone(client, access, token="tok-1"):
    """Arnav, signed in, with one active phone that has a push token."""
    phone = phone_for(client, ARNAV)
    run(access.set_push_token(UUID(phone.device_id), token))
    return phone


def arnav_id(users) -> UUID:
    return next(u for u in users.users.values() if u.role == "owner").id


def make_notice(st, user_id, kind, **data) -> UUID:
    notice_id = uuid4()
    run(st.outbox.notify(user_id, kind, notice_id, "words for the web", action_data=data or None))
    return notice_id


def dms(st) -> list[dict]:
    return [r for r in run(st.outbox.store.unsent(100)) if r["kind"] == "discord_dm"]


def pushes(st) -> list[dict]:
    return [r for r in st.outbox.store.rows if r["kind"] == "push"]


# --- what a push carries ---------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(FIXED_LINES))
def test_a_push_carries_only_the_title_a_fixed_line_the_id_the_kind_and_the_badge(kind):
    """Mutation: add the notice summary to the alert body. The keys or the body no longer match."""
    notice_id = uuid4()
    payload = payload_for(kind, notice_id, 3)
    assert set(payload) == {"aps", "body"}
    # the app reads these from "body" (expo-notifications ignores top-level custom keys on iOS)
    assert payload["body"] == {"notice_id": str(notice_id), "kind": kind}
    assert set(payload["aps"]) <= APS_KEYS
    assert payload["aps"]["alert"] == {"title": "YETI", "body": FIXED_LINES[kind]}
    assert payload["aps"]["badge"] == 3


def test_every_kind_the_app_can_make_has_a_fixed_line():
    """Mutation: drop `device_announcement` from FIXED_LINES. Pushing it then raises."""
    for kind in ("approval", "approval_needed", "add_device", "device_announcement", "reminder",
                 "brief", "night_before", "running_late"):  # fmt: skip
        assert payload_for(kind, uuid4(), 0)["aps"]["alert"]["body"] == FIXED_LINES[kind]
    with pytest.raises(ValueError):
        payload_for("something_new", uuid4(), 0)


def test_the_fake_sender_records_the_whole_body_and_nothing_else(make_settings, monkeypatch):
    """Mutation: pass the summary on to the sender. `sent` then holds more than the fixed body."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        owner_with_phone(client, access)
        st = client.app.state
        notice_id = make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        (sent,) = st.push_sender.sent
        assert sent["payload"] == payload_for("reminder", notice_id, 0)
        assert "words for the web" not in json.dumps(sent["payload"])


# --- 410, retries ----------------------------------------------------------------------------


def test_a_410_clears_the_token_and_ends_the_row(make_settings, monkeypatch):
    """Mutation: do not clear the token on GONE. The phone keeps a dead token."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = owner_with_phone(client, access)
        st = client.app.state
        st.push_sender.unregistered_tokens.add("tok-1")
        make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        assert run(access.active_push_tokens(arnav_id(users))) == []
        (row,) = pushes(st)
        assert row["sent_at"] is not None and st.push_sender.sent == []
        assert access.phone_rows[UUID(phone.device_id)]["push_token"] is None


def test_a_push_apple_could_not_take_is_tried_again_later_and_then_given_up(
    make_settings, monkeypatch
):
    """Mutation: send the retry at once (no `retry_at`), or never fail the row. The waits or the
    final `failed_at` assertions break."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        owner_with_phone(client, access)
        st = client.app.state
        clock = st.outbox.clock = FixedClock(NOW)
        st.push_sender.fail_next = 99
        make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        (row,) = pushes(st)
        assert row["attempts"] == 1 and row["retry_at"] == NOW + PUSH_BACKOFF[0]
        assert run(st.outbox.send_pushes()) == 0 and row["attempts"] == 1  # too early: nothing
        for wait in PUSH_BACKOFF[1:]:
            clock.now = row["retry_at"]
            run(st.outbox.send_pushes())
            assert row["failed_at"] is None and row["retry_at"] == clock.now + wait
        clock.now = row["retry_at"]
        run(st.outbox.send_pushes())
        assert row["failed_at"] is not None and row["sent_at"] is None
        st.push_sender.fail_next = 0
        clock.now += timedelta(days=1)
        assert run(st.outbox.send_pushes()) == 0  # a failed row is never sent again


def test_a_retry_that_works_is_sent_once(make_settings, monkeypatch):
    """Mutation: do not ack after a good retry. The job would send it again."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        owner_with_phone(client, access)
        st = client.app.state
        clock = st.outbox.clock = FixedClock(NOW)
        st.push_sender.fail_next = 1
        make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        clock.advance(minutes=1)
        assert run(st.outbox.send_pushes()) == 1
        clock.advance(hours=3)
        assert run(st.outbox.send_pushes()) == 0
        assert len(st.push_sender.sent) == 1


# --- buttons ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind", ["approval", "approval_needed", "add_device", "device_announcement"]
)
def test_a_button_on_an_approval_or_an_announcement_is_refused(make_settings, monkeypatch, kind):
    """Mutation: remove the ACTIONS check in `notice_action`. Status 200 and the action runs."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        nid = uuid4()
        run(access.create_notice(nid, arnav_id(users), kind, "x"))
        for action in ("done", "approve", "office"):
            res = client.post(f"/v1/notices/{nid}/actions/{action}", headers=ARNAV)
            assert res.status_code == 400
        assert access.notice_rows[nid]["status"] != "acted"


def test_a_button_must_belong_to_the_notice(make_settings, monkeypatch):
    """Mutation: remove the ACTIONS check. `office` on a reminder would be accepted."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        nid = uuid4()
        run(access.create_notice(nid, arnav_id(users), "reminder", "x"))
        assert client.post(f"/v1/notices/{nid}/actions/office", headers=ARNAV).status_code == 400
        assert client.post(f"/v1/notices/{nid}/actions/nonsense", headers=ARNAV).status_code == 400
        assert access.notice_rows[nid]["status"] != "acted"


def test_only_the_owner_of_a_notice_can_act_on_it(make_settings, monkeypatch):
    """Mutation: drop the `user_id != user.id` check. Priya's tap would run Arnav's reminder."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        done = []

        async def spy(user, reminder_id):
            done.append((user.id, reminder_id))

        st.reminders.done = spy
        nid = uuid4()
        rid = uuid4()
        run(access.create_notice(nid, arnav_id(users), "reminder", "x", {"reminder_id": str(rid)}))
        assert client.post(f"/v1/notices/{nid}/actions/done", headers=PRIYA).status_code == 404
        assert done == [] and access.notice_rows[nid]["status"] != "acted"
        assert client.post(f"/v1/notices/{nid}/actions/done", headers=ARNAV).status_code == 200
        assert done == [(arnav_id(users), rid)]


def test_each_button_runs_once_and_a_second_different_button_runs_nothing(
    make_settings, monkeypatch
):
    """Mutation: treat `first_time` as always true. The reminder is marked done twice."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        done, snoozed = [], []

        async def d(user, rid):
            done.append(rid)

        async def s(user, rid, minutes=None):
            snoozed.append(rid)

        st.reminders.done, st.reminders.snooze = d, s
        nid, rid = uuid4(), uuid4()
        run(access.create_notice(nid, arnav_id(users), "reminder", "x", {"reminder_id": str(rid)}))
        first = client.post(f"/v1/notices/{nid}/actions/done", headers=ARNAV).json()
        again = client.post(f"/v1/notices/{nid}/actions/done", headers=ARNAV).json()
        other = client.post(f"/v1/notices/{nid}/actions/in_1_hour", headers=ARNAV).json()
        assert [first["already_acted"], again["already_acted"], other["already_acted"]] == [
            False, True, True,
        ]  # fmt: skip
        assert done == [rid] and snoozed == []


def test_the_night_before_buttons_set_tomorrow_and_running_late_sets_today(
    make_settings, monkeypatch
):
    """Mutation: pass the user, not the user id, to `office.plan` (it did, once). The plan is never
    stored for the person."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        me = arnav_id(users)
        st.clock = FixedClock(datetime(2026, 6, 14, 23, 30, tzinfo=UTC))  # 00:30 Dublin, the 15th
        today = date(2026, 6, 15)
        tomorrow = today + timedelta(days=1)
        night = uuid4()
        run(access.create_notice(night, me, "night_before", "x"))
        assert client.post(f"/v1/notices/{night}/actions/Home", headers=ARNAV).status_code == 200
        assert run(st.office.planned(me, tomorrow)) == "home"
        late = uuid4()
        run(access.create_notice(late, me, "running_late", "x"))
        res = client.post(f"/v1/notices/{late}/actions/go-in", headers=ARNAV)
        assert res.status_code == 200
        assert run(st.office.planned(me, today)) == "office"


# --- one channel per notice ------------------------------------------------------------------


def channels(st, me, kind="reminder", choice=None, phone=True, access=None):
    if choice:
        run(access.set_notice_setting(me, kind, choice))
    before_push, before_dm = len(st.push_sender.sent), len(dms(st))
    make_notice(st, me, kind, reminder_id=str(uuid4()))
    return len(st.push_sender.sent) - before_push, len(dms(st)) - before_dm


@pytest.mark.parametrize(
    ("choice", "phone", "expected"),
    [
        (None, True, (1, 0)),
        (None, False, (0, 1)),
        ("phone", True, (1, 0)),
        ("phone", False, (0, 1)),
        ("discord", True, (0, 1)),
        ("both", True, (1, 1)),
    ],
)
def test_a_notice_goes_to_one_channel_unless_the_person_chose_both(
    make_settings, monkeypatch, choice, phone, expected
):
    """Mutation: send to both channels whatever the choice. (1, 1) shows for the single cases."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        st.outbox.owner_discord_id = "42"
        if phone:
            owner_with_phone(client, access)
        else:
            phone_for(client, ARNAV)  # a phone with no token
        me = arnav_id(users)
        assert channels(st, me, choice=choice, access=access) == expected


def test_an_approval_goes_to_the_phones_and_the_web_and_not_discord(make_settings, monkeypatch):
    """Mutation: let approvals follow the Discord default. A DM appears with no choice of 'both'."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        st.outbox.owner_discord_id = "42"
        owner_with_phone(client, access)
        events = []
        real = st.live.emit

        async def tap(who, event):
            events.append(event)
            await real(who, event)

        st.live.emit = tap
        marcos_request(client)
        assert [s["kind"] for s in st.push_sender.sent] == ["approval"]
        assert [e["type"] for e in events if e["type"] == "approval.created"] == [
            "approval.created"
        ]
        assert not [d for d in dms(st) if d["body"].startswith("Approval needed")]


def test_an_approval_also_goes_to_discord_when_the_person_chose_both(make_settings, monkeypatch):
    """Mutation: ignore the choice for approvals. No DM arrives."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        st.outbox.owner_discord_id = "42"
        owner_with_phone(client, access)
        run(access.set_notice_setting(arnav_id(users), "approval", "both"))
        marcos_request(client)
        assert len(st.push_sender.sent) == 1
        assert [d for d in dms(st) if d["body"].startswith("Approval needed")]


def test_one_push_per_notice_per_phone(make_settings, monkeypatch):
    """Mutation: push twice in `notify` (the retry loop and the first try). Two records show."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        owner_with_phone(client, access, "tok-1")
        second = add_phone(client, ARNAV)  # pending: no push for it
        run(access.set_push_token(UUID(second.device_id), "tok-pending"))
        notice_id = make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        st.outbox.clock = FixedClock(NOW + timedelta(days=1))
        run(st.outbox.send_pushes())
        mine = [s for s in st.push_sender.sent if s["notice_id"] == str(notice_id)]
        assert [s["token"] for s in mine] == ["tok-1"]


# --- the badge -------------------------------------------------------------------------------


def test_the_badge_is_the_number_of_approvals_waiting_for_that_person(make_settings, monkeypatch):
    """Mutation: send a constant badge, or count all people's approvals. The numbers differ."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        owner_with_phone(client, access)
        marcos_request(client)
        assert st.push_sender.sent[-1]["badge"] == 1
        from tests.test_permissions import ask

        ask(client, PRIYA, "unlock the front door")  # Priya's own request: hers to decide
        waiting_for_arnav = len(client.get("/v1/approvals", headers=ARNAV).json())
        assert waiting_for_arnav >= 1
        make_notice(st, arnav_id(users), "reminder", reminder_id=str(uuid4()))
        assert st.push_sender.sent[-1]["badge"] == waiting_for_arnav


# --- the real sender, with no network --------------------------------------------------------


class Reply:
    def __init__(self, code, text=""):
        self.status_code, self.text = code, text


class FakeHttp:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    async def post(self, url, json=None, headers=None):
        self.calls.append((url, json, headers))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def p8() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def sender(http, clock=lambda: 1000.0, sandbox=False):
    return ApnsPushSender(p8(), "KEYID", "TEAMID", "dev.yeti.assistant", sandbox=sandbox,
                          client=http, clock=clock)  # fmt: skip


def test_apns_sender_posts_the_fixed_body_with_a_signed_provider_token():
    """Mutation: send the wrong topic or no bearer token. The headers assertions fail."""
    import jwt

    http = FakeHttp(Reply(200))
    s = sender(http)
    nid = uuid4()
    assert run(s.send("abc123", "reminder", nid, 2)) == SENT
    ((url, body, headers),) = http.calls
    assert url == "https://api.push.apple.com/3/device/abc123"
    assert body == payload_for("reminder", nid, 2)
    assert headers["apns-topic"] == "dev.yeti.assistant" and headers["apns-push-type"] == "alert"
    token = headers["authorization"].removeprefix("bearer ")
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["iss"] == "TEAMID" and jwt.get_unverified_header(token)["kid"] == "KEYID"


def test_apns_sender_uses_the_sandbox_host_for_a_development_build():
    http = FakeHttp(Reply(200))
    run(sender(http, sandbox=True).send("t", "brief", uuid4(), 0))
    assert http.calls[0][0].startswith("https://api.sandbox.push.apple.com/")


def test_apns_410_is_gone_and_other_failures_are_retried():
    """Mutation: treat 410 as RETRY. The token would be kept."""
    http = FakeHttp(Reply(410), Reply(500, "x"), ConnectionError("down"))
    s = sender(http)
    results = [run(s.send("t", "reminder", uuid4(), 0)) for _ in range(3)]
    assert results == [GONE, RETRY, RETRY]


def test_the_provider_token_is_reused_for_forty_minutes_and_remade_after_a_403():
    """Mutation: sign a new token for every push. The first two headers would differ."""
    now = [1000.0]
    http = FakeHttp(
        Reply(200), Reply(200), Reply(403, "ExpiredProviderToken"), Reply(200), Reply(200)
    )
    s = sender(http, clock=lambda: now[0])
    for _ in range(2):
        run(s.send("t", "brief", uuid4(), 0))
    first, second = (c[2]["authorization"] for c in http.calls)
    assert first == second
    assert run(s.send("t", "brief", uuid4(), 0)) == RETRY
    now[0] += 1  # a 403 drops the token: the next one is signed again
    run(s.send("t", "brief", uuid4(), 0))
    assert http.calls[3][2]["authorization"] != first
    now[0] += 41 * 60
    run(s.send("t", "brief", uuid4(), 0))
    assert http.calls[4][2]["authorization"] != http.calls[3][2]["authorization"]


def test_make_sender_picks_the_real_one_a_fake_in_dev_and_none_in_production(
    make_settings, tmp_path
):
    key = tmp_path / "k.p8"
    key.write_text(p8())
    real = make_settings(apns_key_path=str(key), apns_key_id="K", apns_team_id="T")
    assert isinstance(make_sender(real), ApnsPushSender)
    assert isinstance(make_sender(make_settings(yeti_dev_login=True)), FakePushSender)
    assert make_sender(make_settings(yeti_env="production")) is None
