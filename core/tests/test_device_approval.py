"""Doc 28 A2: how a second phone becomes trusted. Each rule has a test, and each test was run
against a deliberate break of the rule (the mutation is named in its docstring).

Source of truth: a phone's key is the row in `devices` (`approval_pubkey`, `status`). No
`device_keys` table exists, so `devices.status` is the only place that says whether a key is
`pending`, `active` or `removed`.
"""

import asyncio
from datetime import timedelta
from uuid import UUID

import pytest

from tests.memory import SoftwarePasskey, SoftwarePhone
from tests.test_device_keys import challenge, decide, phone_for, ran
from tests.test_permissions import ARNAV, MARCO, PRIYA, ask, register, world
from tests.test_permissions import decide as passkey_decide

ADD = "Use a new iPhone for approvals?"


def add_phone(client, headers, platform="ios") -> SoftwarePhone:
    """A second key from the same person. It is not signed in, so it can only start pending."""
    phone = SoftwarePhone(platform)
    made = client.post(
        "/v1/devices/approval-key",
        json={"platform": platform, "public_key": phone.public_key()},
        headers=headers,
    )
    assert made.status_code == 200, made.text
    phone.device_id = made.json()["id"]
    phone.status = made.json()["status"]
    return phone


def add_approval(client, headers):
    return next(
        a
        for a in client.get("/v1/approvals", headers=headers).json()
        if a["summary"].startswith(ADD)
    )


def marcos_request(client) -> str:
    """The approval Marco's chat request made, apart from any add-a-phone approval."""
    ask(client, MARCO)
    (mine,) = [
        a
        for a in client.get("/v1/approvals", headers=ARNAV).json()
        if not a["summary"].startswith(ADD)
    ]
    return mine["id"]


def statuses(client, headers=ARNAV) -> dict[str, str]:
    return {p["id"]: p["status"] for p in client.get("/v1/devices", headers=headers).json()}


# --- a session alone never makes an active key ----------------------------------------------


def test_with_a_passkey_a_session_alone_cannot_make_an_active_key(make_settings, monkeypatch):
    """Mutation: let `register` ignore the passkey check (`first = True`). The key turns active."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        register(client, ARNAV, SoftwarePasskey())
        client.post("/v1/dev/sign-in", headers=ARNAV)  # signed in a second ago
        phone = add_phone(client, ARNAV)
        assert phone.status == "pending"
        sheet = add_approval(client, ARNAV)
        assert sheet["category"] == "own"
        assert sheet["action"]["device"] == "This iPhone"  # the sheet's Device row, for a new phone


def test_with_an_active_phone_a_session_alone_cannot_make_another(make_settings, monkeypatch):
    """Mutation: count only passkeys in `first`. A second phone then turns active at once."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        client.post("/v1/dev/sign-in", headers=ARNAV)
        assert add_phone(client, ARNAV).status == "pending"


# --- a pending key cannot sign --------------------------------------------------------------


def test_a_pending_key_cannot_sign(make_settings, monkeypatch):
    """Mutation: let `phone_keys_of` return pending keys. The challenge and the signature pass."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        new = add_phone(client, ARNAV)
        approval = marcos_request(client)
        assert challenge(client, ARNAV, approval, new).status_code == 403
        assert not ran(access)


# --- who can decide the add_device approval --------------------------------------------------


def test_another_person_cannot_decide_an_add_device_approval(make_settings, monkeypatch):
    """Mutation: let `can_decide` accept the owner for `own` approvals. Arnav could then approve a
    phone for Priya, and the first assert below fails."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        arnav = phone_for(client, ARNAV)
        phone_for(client, PRIYA)
        add_phone(client, PRIYA)
        approval = add_approval(client, PRIYA)
        assert approval["id"] not in [
            a["id"] for a in client.get("/v1/approvals", headers=ARNAV).json()
        ]
        # Arnav's own phone is a valid signer for Arnav, never for Priya's approval
        assert challenge(client, ARNAV, approval["id"], arnav).status_code == 403
        assert client.post(
            f"/v1/approvals/{approval['id']}/decision",
            json={"decision": "approve", "proof": {"kind": "device_key"}},
            headers=ARNAV,
        ).status_code in (400, 403)
        assert [
            p for p in client.get("/v1/devices", headers=PRIYA).json() if p["status"] == "pending"
        ]
        assert not [a for a in ran(access) if a["tool"] == "AddDevice"]


def test_a_phone_of_another_person_cannot_sign_it(make_settings, monkeypatch):
    """Mutation: drop the `mine` check in `DeviceKeys.challenge`. Marco's phone could ask."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, PRIYA)
        marco = phone_for(client, MARCO)
        add_phone(client, PRIYA)
        approval = add_approval(client, PRIYA)
        assert challenge(client, PRIYA, approval["id"], marco).status_code == 403
        assert challenge(client, MARCO, approval["id"], marco).status_code == 403


def test_discord_the_dev_header_and_the_service_token_cannot_decide_it(make_settings, monkeypatch):
    """Mutation: let `/decision` accept `{"kind": "discord"}`. The second assert would pass."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        add_phone(client, ARNAV)
        approval = add_approval(client, ARNAV)["id"]
        url = f"/v1/approvals/{approval}/decision"
        for proof in ({}, {"kind": "discord"}, {"kind": "device_key"}, {"kind": "service"}):
            body = {"decision": "approve", "proof": proof}
            assert client.post(url, json=body, headers=ARNAV).status_code in (400, 403)
        bot = {"Authorization": "Bearer discord-service-token-0123456789", "X-Discord-User-Id": "1"}
        body = {"decision": "approve", "proof": {"kind": "device_key"}}
        assert client.post(url, json=body, headers=bot).status_code in (401, 501)
        assert [p for p in statuses(client).values() if p == "pending"]
        assert not [c for c in ran(access) if c["tool"] == "AddDevice"]


def test_the_approval_records_which_key_signed_it(make_settings, monkeypatch):
    """Mutation: drop `decided_device` from the memory `claim`. The recorded key is then None."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        old = phone_for(client, ARNAV)
        add_phone(client, ARNAV)
        approval = add_approval(client, ARNAV)
        assert approval["decided_device"] is None
        done = decide(client, ARNAV, approval["id"], old)
        assert done.json()["approval"]["decided_device"] == old.device_id


def test_a_passkey_can_approve_a_new_phone_too(make_settings, monkeypatch):
    """The other allowed signer: the person's own passkey."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV, SoftwarePasskey())
        new = add_phone(client, ARNAV)
        assert new.status == "pending"
        approval = add_approval(client, ARNAV)
        assert passkey_decide(client, ARNAV, approval["id"], key).json()["ran"] is True
        assert statuses(client) == {new.device_id: "active"}


# --- the first-method window ----------------------------------------------------------------


@pytest.mark.dev_only  # the dev sign-in slot; tokens: test_approval_methods
def test_the_first_method_window_ends_after_ten_minutes(make_settings, monkeypatch):
    """Mutation: change FIRST_METHOD_MINUTES to 10000. The late key turns active."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        keys = client.app.state.device_keys
        now = [keys.clock()]
        keys.clock = lambda: now[0]
        client.post("/v1/dev/sign-in", headers=ARNAV)
        now[0] += timedelta(minutes=9, seconds=59)
        assert add_phone(client, ARNAV).status == "active"  # inside the window
        for p in client.get("/v1/devices", headers=ARNAV).json():
            client.delete(f"/v1/devices/{p['id']}", headers=ARNAV)
        now[0] += timedelta(minutes=0, seconds=2)  # 10 min 1 s after sign-in
        assert add_phone(client, ARNAV).status == "pending"


@pytest.mark.dev_only  # a token always brings its sign-in time
def test_with_no_sign_in_on_record_the_window_is_closed(make_settings, monkeypatch):
    """Mutation: treat a missing sign-in time as recent. The key turns active."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        assert add_phone(client, ARNAV).status == "pending"


# --- replacing ------------------------------------------------------------------------------


def test_a_replacement_keeps_the_old_key_until_the_new_one_is_active(make_settings, monkeypatch):
    """Mutation: in `activate_phone_key` remove the old key at registration. The old key then
    cannot sign the approval for the new one."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        old = phone_for(client, ARNAV)
        new = add_phone(client, ARNAV)
        assert statuses(client) == {old.device_id: "active", new.device_id: "pending"}
        approval = add_approval(client, ARNAV)["id"]
        assert decide(client, ARNAV, approval, old).json()["ran"] is True  # the old key still signs
        assert statuses(client) == {new.device_id: "active"}  # the old one is gone
        later = marcos_request(client)
        assert challenge(client, ARNAV, later, old).status_code == 403
        assert decide(client, ARNAV, later, new).json()["ran"] is True


def test_a_pending_key_that_was_never_approved_is_dropped_by_the_next_one(
    make_settings, monkeypatch
):
    """Mutation: remove the clean-up loop in `register`. Two pending keys then stay."""
    client, *_ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        first, second = add_phone(client, ARNAV), add_phone(client, ARNAV)
        pending = [i for i, s in statuses(client).items() if s == "pending"]
        assert pending == [second.device_id] and first.device_id not in statuses(client)


def test_a_key_that_is_not_pending_cannot_be_activated(make_settings, monkeypatch):
    """Mutation: drop the `pending` check in `activate`. A removed key would come back."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        keys = client.app.state.device_keys
        old = phone_for(client, ARNAV)
        client.delete(f"/v1/devices/{old.device_id}", headers=ARNAV)
        owner = next(u.id for u in access.users.users.values() if u.role == "owner")
        asyncio.run(keys.activate(UUID(old.device_id), owner))
        assert statuses(client) == {}


def test_activation_waits_for_a_removal_that_is_under_way(make_settings, monkeypatch):
    """Without the person's lock, a key removed between the check and the write came back."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        keys = client.app.state.device_keys
        phone_for(client, ARNAV)
        new = add_phone(client, ARNAV)
        owner = next(u.id for u in access.users.users.values() if u.role == "owner")

        async def race() -> None:
            async with keys.locks[owner]:
                activating = asyncio.create_task(keys.activate(UUID(new.device_id), owner))
                await asyncio.sleep(0.05)
                assert not activating.done()
            assert await activating

        asyncio.run(race())


def test_a_push_token_is_on_one_phone_only(make_settings, monkeypatch):
    """The next person on a phone must not get the last person's pushes."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        arnav, marco = phone_for(client, ARNAV), phone_for(client, MARCO)
        for headers, phone in ((ARNAV, arnav), (MARCO, marco)):
            got = client.put(
                f"/v1/devices/{phone.device_id}/push-token",
                json={"token": "apns-one-handset"},
                headers=headers,
            )
            assert got.status_code == 200
        rows = {str(d): r.get("push_token") for d, r in access.phone_rows.items()}
        assert rows == {arnav.device_id: None, marco.device_id: "apns-one-handset"}


def test_a_phone_registering_again_keeps_the_old_rows_pushes(make_settings, monkeypatch):
    """A reinstalled phone's new key waits for approval: the notice of it must still arrive."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        old, new = phone_for(client, ARNAV), phone_for(client, ARNAV)
        for phone in (old, new):
            got = client.put(
                f"/v1/devices/{phone.device_id}/push-token",
                json={"token": "apns-one-handset"},
                headers=ARNAV,
            )
            assert got.status_code == 200
        held = {str(d): r.get("push_token") for d, r in access.phone_rows.items()}
        assert held[old.device_id] == held[new.device_id] == "apns-one-handset"

        # signing out only names the new row, and must still silence the handset
        gone = client.delete(f"/v1/devices/{new.device_id}/push-token", headers=ARNAV)
        assert gone.status_code == 204
        assert all(r.get("push_token") is None for r in access.phone_rows.values())


# --- announcements --------------------------------------------------------------------------


def test_every_add_and_removal_is_announced_on_web_discord_and_push(make_settings, monkeypatch):
    """Mutation: skip `_announce` in `remove`. The removal then sends nothing."""
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        st = client.app.state
        st.outbox.owner_discord_id = "42"  # Arnav has Discord linked
        events = []
        real = st.live.emit

        async def tap(who, event):
            events.append(event)
            await real(who, event)

        st.live.emit = tap
        first = phone_for(client, ARNAV)
        asyncio.run(access.set_push_token(UUID(first.device_id), "tok-1"))
        add_text = "A new iPhone was added for approvals. Not you? Remove it in Settings."
        gone_text = "A phone was removed from approvals. Not you? Check Settings."

        def notices():
            return [e["text"] for e in events if e.get("kind") == "device_announcement"]

        def dms():
            return [
                r["body"]
                for r in asyncio.run(st.outbox.store.unsent(50))
                if r["kind"] == "discord_dm"
            ]

        add_phone(client, ARNAV)
        assert notices()[-1] == add_text and add_text in dms()
        pushed = [s["kind"] for s in st.push_sender.sent]
        assert pushed.count("device_announcement") == 1 and pushed.count("approval") == 1
        client.delete(f"/v1/devices/{first.device_id}", headers=ARNAV)
        assert notices()[-1] == gone_text and gone_text in dms()
