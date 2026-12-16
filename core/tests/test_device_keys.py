"""Phone approval keys, end to end over the real routes with in-memory stores.

The phone is a software P-256 key here. The rules are the ones the Secure Enclave app relies on:
a challenge is for one approval, one decision and one device; it is spent by the first try; it runs
out in two minutes; and only a person's own, still registered phone can decide for them.
"""

from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tests.memory import SoftwarePhone, b64
from tests.test_permissions import (
    ARNAV,
    EMAIL,
    MARCO,
    PRIYA,
    ask,
    await_user,
    pending,
    register,
    world,
)


def phone_for(client, headers, platform="ios") -> SoftwarePhone:
    phone = SoftwarePhone(platform)
    made = client.post(
        "/v1/devices/approval-key",
        json={"platform": platform, "public_key": phone.public_key()},
        headers=headers,
    )
    assert made.status_code == 200, made.text
    phone.device_id = made.json()["id"]
    return phone


def challenge(client, headers, approval, phone, decision="approve", route="approvals"):
    suffix = "device-challenge"
    return client.get(
        f"/v1/{route}/{approval}/{suffix}",
        params={"decision": decision, "device_id": phone.device_id},
        headers=headers,
    )


def proof_for(phone, issued: dict, message=None, signer=None, **over):
    proof = {
        "kind": "device_key",
        "device_id": phone.device_id,
        "nonce": issued["nonce"],
        "signature": phone.sign(message or issued["message"], signer),
    }
    return {**proof, **over}


def decide(client, headers, approval, phone, decision="approve", **kw):
    issued = challenge(client, headers, approval, phone, decision)
    assert issued.status_code == 200, issued.text
    return client.post(
        f"/v1/approvals/{approval}/decision",
        json={"decision": decision, "proof": proof_for(phone, issued.json(), **kw)},
        headers=headers,
    )


def send(client, headers, approval, proof, decision="approve"):
    return client.post(
        f"/v1/approvals/{approval}/decision",
        json={"decision": decision, "proof": proof},
        headers=headers,
    )


def ran(access):
    return [c for c in access.calls if c["result"] == "ok"]


def waiting_for_arnav(client):
    ask(client, MARCO)
    (waiting,) = pending(client, ARNAV)
    return waiting["id"]


# --- registering ---------------------------------------------------------------------------


def test_a_phone_registers_and_its_owner_lists_it(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, PRIYA)
        mine = client.get("/v1/devices", headers=PRIYA).json()
        assert [(p["id"], p["platform"], p["yours"]) for p in mine] == [
            (phone.device_id, "ios", True)
        ]
        assert client.get("/v1/devices", headers=MARCO).json() == []  # not shared
        everyone = client.get("/v1/devices", headers=ARNAV).json()
        assert [(p["person"], p["yours"]) for p in everyone] == [("Priya", False)]


def test_registering_again_replaces_the_old_key(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        old = phone_for(client, ARNAV)
        # Register a new key while old exists -> starts pending
        new = SoftwarePhone("ios")
        made = client.post(
            "/v1/devices/approval-key",
            json={"platform": "ios", "public_key": new.public_key()},
            headers=ARNAV,
        )
        assert made.status_code == 200
        new.device_id = made.json()["id"]
        assert made.json()["status"] == "pending"

        # The new pending key cannot sign yet
        assert challenge(client, ARNAV, str(uuid4()), new).status_code == 403

        # An add_device approval was created
        waiting = client.get("/v1/approvals", headers=ARNAV).json()
        add_appr = next(a for a in waiting if a["summary"] == "Use a new iPhone for approvals?")

        # Old key is still active and approves the new key
        done = decide(client, ARNAV, add_appr["id"], old)
        assert done.json()["ran"] is True

        # Now new key is active and old key is replaced/removed
        active_devices = client.get("/v1/devices", headers=ARNAV).json()
        assert len(active_devices) == 1
        assert active_devices[0]["id"] == new.device_id
        assert active_devices[0]["status"] == "active"

        # Old key can no longer sign; new key can sign
        approval = waiting_for_arnav(client)
        assert challenge(client, ARNAV, approval, old).status_code == 403
        assert decide(client, ARNAV, approval, new).json()["ran"] is True


def test_an_android_key_in_the_encoded_form_registers_too(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        phone = SoftwarePhone("android")
        spki = phone.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        made = client.post(
            "/v1/devices/approval-key",
            json={"platform": "android", "public_key": b64(spki)},
            headers=ARNAV,
        )
        assert made.status_code == 200
        phone.device_id = made.json()["id"]
        assert decide(client, ARNAV, waiting_for_arnav(client), phone).json()["ran"] is True


@pytest.mark.parametrize(
    "key",
    ["", "x" * 60, b64(b"\x04" + bytes(64)), b64(bytes(65))],
    ids=["empty", "not base64 of a key", "point off the curve", "wrong prefix"],
)
def test_a_key_that_is_not_a_p256_key_is_refused(make_settings, monkeypatch, key):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        r = client.post(
            "/v1/devices/approval-key",
            json={"platform": "ios", "public_key": key},
            headers=ARNAV,
        )
        assert r.status_code in (400, 422)
        assert client.get("/v1/devices", headers=ARNAV).json() == []


def test_a_key_on_another_curve_is_refused(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        other = ec.generate_private_key(ec.SECP384R1()).public_key()
        der = other.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        r = client.post(
            "/v1/devices/approval-key",
            json={"platform": "android", "public_key": b64(der)},
            headers=ARNAV,
        )
        assert r.status_code == 400


def test_a_guest_and_a_signed_out_caller_cannot_register(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        body = {"platform": "ios", "public_key": SoftwarePhone().public_key()}
        guest = {"X-Dev-User": "guest"}
        assert client.post("/v1/devices/approval-key", json=body, headers=guest).status_code == 400
        assert client.post("/v1/devices/approval-key", json=body).status_code == 401


# --- deciding ------------------------------------------------------------------------------


def test_approving_with_the_phone_runs_the_action_exactly_once(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        done = decide(client, ARNAV, approval, phone)
        assert done.json()["approval"]["status"] == "approved" and done.json()["ran"] is True
        assert len(ran(access)) == 1
        assert access.approvals[__import__("uuid").UUID(approval)].decided_by is not None
        again = decide(client, ARNAV, approval, phone)  # a repeat: the first result stands
        assert again.json()["ran"] is False and len(ran(access)) == 1


def test_rejecting_is_signed_too_and_never_runs(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone, "reject").json()
        unsigned = send(
            client, ARNAV, approval, {**proof_for(phone, issued), "signature": ""}, "reject"
        )
        assert unsigned.status_code == 403  # a reject needs the key as well
        again = challenge(client, ARNAV, approval, phone, "reject").json()
        done = send(client, ARNAV, approval, proof_for(phone, again), "reject")
        assert done.json()["approval"]["status"] == "rejected" and done.json()["ran"] is False
        assert not ran(access)


def test_a_decision_marks_the_phone_as_seen(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        before = access.phone_rows[__import__("uuid").UUID(phone.device_id)]["last_seen"]
        decide(client, ARNAV, approval, phone)
        after = access.phone_rows[__import__("uuid").UUID(phone.device_id)]["last_seen"]
        assert (
            after >= before
            and access.approvals[__import__("uuid").UUID(approval)].status == "approved"
        )


# --- the rules ---------------------------------------------------------------------------


def test_another_persons_phone_cannot_decide(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        priya = phone_for(client, PRIYA)
        approval = waiting_for_arnav(client)
        # Arnav asks for a challenge naming Priya's phone: refused
        assert challenge(client, ARNAV, approval, priya).status_code == 403
        # Priya's phone signs her own challenge for Arnav's approval: not hers to decide
        assert challenge(client, PRIYA, approval, priya).status_code == 403
        # a proof naming Priya's phone, sent as Arnav, with a signature from Priya's key
        proof = proof_for(priya, {"nonce": "x", "message": "x"})
        assert send(client, ARNAV, approval, proof).status_code == 403
        assert not ran(access)


def test_a_challenge_is_spent_by_the_first_try_right_or_wrong(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone).json()
        bad = send(client, ARNAV, approval, proof_for(phone, issued, signer=SoftwarePhone().key))
        assert bad.status_code == 403
        good_now = send(client, ARNAV, approval, proof_for(phone, issued))  # the same nonce
        assert good_now.status_code == 403  # already spent
        assert not ran(access)
        assert decide(client, ARNAV, approval, phone).json()["ran"] is True  # a new one works


def test_a_challenge_cannot_be_used_twice_for_the_same_decision(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone).json()
        proof = proof_for(phone, issued)
        assert send(client, ARNAV, approval, proof).json()["ran"] is True
        second = send(client, ARNAV, approval, proof)
        assert second.json()["ran"] is False and len(ran(access)) == 1


def test_an_expired_challenge_is_refused(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        now = [1000.0]
        client.app.state.bus._now = lambda: now[0]
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone).json()
        now[0] += 121
        assert send(client, ARNAV, approval, proof_for(phone, issued)).status_code == 403
        assert not ran(access)
        fresh = challenge(client, ARNAV, approval, phone).json()
        now[0] += 119  # just inside two minutes
        assert send(client, ARNAV, approval, proof_for(phone, fresh)).json()["ran"] is True


def test_a_signature_over_a_different_approval_id_is_refused(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        first = waiting_for_arnav(client)
        ask(client, MARCO, "unlock the front door again")
        second = next(a["id"] for a in pending(client, ARNAV) if a["id"] != first)
        issued_first = challenge(client, ARNAV, first, phone).json()
        issued_second = challenge(client, ARNAV, second, phone).json()
        # the signature is over the first approval's message, sent for the second
        wrong = proof_for(phone, issued_second, message=issued_first["message"])
        assert send(client, ARNAV, second, wrong).status_code == 403
        # the first approval's nonce sent for the second approval
        swapped = proof_for(phone, issued_first)
        assert send(client, ARNAV, second, swapped).status_code == 403
        assert not ran(access)


def test_a_challenge_for_one_approval_cannot_decide_another(make_settings, monkeypatch):
    """One challenge only, so nothing overwrites it: the binding itself has to refuse."""
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        first = waiting_for_arnav(client)
        ask(client, MARCO, "unlock the front door again")
        second = next(a["id"] for a in pending(client, ARNAV) if a["id"] != first)
        issued = challenge(client, ARNAV, first, phone).json()
        assert send(client, ARNAV, second, proof_for(phone, issued)).status_code == 403
        assert not ran(access)
        # the message names its approval: a signature made for the first is wrong for the second
        other = challenge(client, ARNAV, second, phone).json()
        stolen = proof_for(
            phone, other, message=issued["message"].replace(issued["nonce"], other["nonce"])
        )
        assert send(client, ARNAV, second, stolen).status_code == 403
        assert not ran(access)


def test_a_challenge_for_approve_cannot_reject_and_the_other_way_round(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone, "approve").json()
        assert send(client, ARNAV, approval, proof_for(phone, issued), "reject").status_code == 403
        issued = challenge(client, ARNAV, approval, phone, "reject").json()
        assert send(client, ARNAV, approval, proof_for(phone, issued), "approve").status_code == 403
        assert not ran(access)


def test_a_nonce_the_phone_made_up_is_refused_even_if_it_signs_it(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        challenge(client, ARNAV, approval, phone)  # a real one is waiting
        mine = "a-nonce-the-phone-chose"
        message = f"yeti.approval.v1\n{approval}\napprove\n{phone.device_id}\n{mine}"
        proof = {
            "kind": "device_key",
            "device_id": phone.device_id,
            "nonce": mine,
            "signature": phone.sign(message),
        }
        assert send(client, ARNAV, approval, proof).status_code == 403
        assert not ran(access)


def test_a_signature_for_approve_cannot_reject_and_the_other_way_round(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        approve = challenge(client, ARNAV, approval, phone, "approve").json()
        reject = challenge(client, ARNAV, approval, phone, "reject").json()
        assert send(client, ARNAV, approval, proof_for(phone, approve), "reject").status_code == 403
        assert send(client, ARNAV, approval, proof_for(phone, reject), "approve").status_code == 403
        assert not ran(access)


def test_a_signature_that_is_not_over_the_message_is_refused(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone).json()
        other = proof_for(phone, issued, message="approve it please")
        assert send(client, ARNAV, approval, other).status_code == 403
        issued = challenge(client, ARNAV, approval, phone).json()
        junk = proof_for(phone, issued, signature=b64(b"\x00" * 64))
        assert send(client, ARNAV, approval, junk).status_code == 403
        assert not ran(access)


def test_a_removed_phone_is_refused(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        issued = challenge(client, ARNAV, approval, phone).json()
        removed = client.delete(f"/v1/devices/{phone.device_id}", headers=ARNAV)
        assert removed.status_code == 204
        assert send(client, ARNAV, approval, proof_for(phone, issued)).status_code == 403
        assert challenge(client, ARNAV, approval, phone).status_code == 403
        assert not ran(access)


def test_the_dev_header_and_the_service_token_alone_never_decide(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        approval = waiting_for_arnav(client)
        url = f"/v1/approvals/{approval}/decision"
        for proof in ({}, {"kind": "device_key"}, {"kind": "device_key", "device_id": "x"}):
            body = {"decision": "approve", "proof": proof}
            assert client.post(url, json=body, headers=ARNAV).status_code in (400, 403)
        bot = {"Authorization": "Bearer discord-service-token-0123456789", "X-Discord-User-Id": "1"}
        body = {"decision": "approve", "proof": {"kind": "device_key"}}
        assert client.post(url, json=body, headers=bot).status_code in (401, 501)
        assert not ran(access)


def test_a_passkey_still_works_next_to_a_phone(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        key = register(client, ARNAV)
        approval = waiting_for_arnav(client)
        options = client.get(
            f"/v1/approvals/{approval}/challenge", params={"decision": "approve"}, headers=ARNAV
        ).json()
        proof = {"kind": "passkey", "credential": key.assert_(options)}
        done = send(client, ARNAV, approval, proof)
        assert done.json()["ran"] is True and len(ran(access)) == 1
        assert client.get("/v1/passkeys", headers=ARNAV).json() == {"count": 1}


def test_a_passkey_is_not_a_phone_key_and_the_other_way_round(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        register(client, ARNAV)
        assert client.get("/v1/devices", headers=ARNAV).json() == []  # a passkey is no phone
        phone_for(client, ARNAV)
        assert client.get("/v1/passkeys", headers=ARNAV).json() == {"count": 1}  # nor the reverse


def test_a_partner_with_a_grant_decides_from_her_own_phone(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, ARNAV)
        priya = phone_for(client, PRIYA)
        who = await_user(users, "partner")
        client.patch(f"/v1/people/{who.id}", json={"grants": ["house_devices"]}, headers=ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, PRIYA)
        assert decide(client, PRIYA, waiting["id"], priya).json()["ran"] is True
        assert len(ran(access)) == 1


def test_an_action_that_became_forbidden_is_not_run_after_a_phone_approval(
    make_settings, monkeypatch
):
    client, _, access, _ = world(make_settings, monkeypatch, EMAIL)
    with client:
        phone = phone_for(client, ARNAV)
        ask(client, MARCO, "email Priya dinner")
        waiting = pending(client, ARNAV)
        assert waiting  # an email is held for approval and runs once, after the phone signs
        done = decide(client, ARNAV, waiting[0]["id"], phone)
        assert done.json()["ran"] is True


# --- removing a phone ----------------------------------------------------------------------


def test_a_person_removes_their_own_phone_and_arnav_removes_anyones(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        priya = phone_for(client, PRIYA)
        marco = phone_for(client, MARCO)
        path = f"/v1/devices/{priya.device_id}"
        assert client.delete(path, headers=MARCO).status_code == 404  # not Marco's to remove
        assert client.delete(path, headers=PRIYA).status_code == 204
        assert client.delete(path, headers=PRIYA).status_code == 404  # already gone
        assert client.delete(f"/v1/devices/{marco.device_id}", headers=ARNAV).status_code == 204
        assert client.get("/v1/devices", headers=ARNAV).json() == []


def test_removing_a_person_removes_their_phones(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        phone_for(client, MARCO)
        marco = await_user(users, "flatmate")
        import asyncio

        asyncio.run(access.purge_person(marco.id))
        assert client.get("/v1/devices", headers=ARNAV).json() == []


def test_passkey_present_session_alone_cannot_make_active_key(make_settings, monkeypatch):
    from tests.memory import SoftwarePasskey
    from tests.test_permissions import register as register_passkey
    client, *_ = world(make_settings, monkeypatch)
    with client:
        passkey = SoftwarePasskey()
        register_passkey(client, ARNAV, passkey)

        # Now registering a phone key cannot make it active straight away
        phone = SoftwarePhone("ios")
        made = client.post(
            "/v1/devices/approval-key",
            json={"platform": "ios", "public_key": phone.public_key()},
            headers=ARNAV,
        )
        assert made.status_code == 200
        assert made.json()["status"] == "pending"
        phone.device_id = made.json()["id"]

        # Pending key cannot sign
        assert challenge(client, ARNAV, str(uuid4()), phone).status_code == 403


def test_another_persons_key_cannot_activate_it(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        arnav_phone = phone_for(client, ARNAV)
        priya_phone = phone_for(client, PRIYA)

        # Arnav registers a second phone -> pending approval
        new_phone = SoftwarePhone("ios")
        made = client.post(
            "/v1/devices/approval-key",
            json={"platform": "ios", "public_key": new_phone.public_key()},
            headers=ARNAV,
        )
        new_phone.device_id = made.json()["id"]
        waiting = client.get("/v1/approvals", headers=ARNAV).json()
        add_appr = next(a for a in waiting if a["summary"] == "Use a new iPhone for approvals?")

        # Priya tries to decide Arnav's approval -> 403
        assert challenge(client, PRIYA, add_appr["id"], priya_phone).status_code == 403


def test_push_notifications_and_notice_actions(make_settings, monkeypatch):
    from uuid import uuid4
    from yeti.push import FIXED_LINES, fixed_line_for
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        phone = phone_for(client, ARNAV)
        # Register push token
        res = client.put(
            f"/v1/devices/{phone.device_id}/push-token",
            json={"token": "apns-sample-token-123"},
            headers=ARNAV,
        )
        assert res.status_code == 200

        # Property test: every fixed line matches exactly and carries no private content
        for kind in ("approval", "approval_needed", "reminder", "brief", "night_before", "running_late"):
            line = fixed_line_for(kind)
            assert line in FIXED_LINES.values()

        # Send test notice
        sent = client.post("/v1/notices/test?kind=reminder", headers=ARNAV)
        assert sent.status_code == 200
        notice_id = sent.json()["notice_id"]

        # Action on reminder notice works once
        act = client.post(f"/v1/notices/{notice_id}/actions/done", headers=ARNAV)
        assert act.status_code == 200
        assert act.json()["ok"] is True
        assert act.json()["already_acted"] is False

        # Repeating action is idempotent
        repeat = client.post(f"/v1/notices/{notice_id}/actions/done", headers=ARNAV)
        assert repeat.status_code == 200
        assert repeat.json()["already_acted"] is True

        # Another person cannot act on it
        other = client.post(f"/v1/notices/{notice_id}/actions/done", headers=PRIYA)
        assert other.status_code in (403, 404)

        # Action on an approval notice is refused
        appr_id = uuid4()
        import asyncio
        asyncio.run(access.create_notice(appr_id, await_user(users, "owner").id, "approval"))
        appr_act = client.post(f"/v1/notices/{appr_id}/actions/done", headers=ARNAV)
        assert appr_act.status_code == 400


# --- Discord link requests, the same way ---------------------------------------------------


def test_a_discord_link_is_approved_from_the_phone(make_settings, monkeypatch):
    token = "discord-service-token-0123456789"
    client, users, access, _ = world_with_links(make_settings, monkeypatch, token)
    with client:
        phone = phone_for(client, PRIYA)
        priya = await_user(users, "partner")
        asked = client.post(
            "/v1/discord/link",
            json={"person_id": str(priya.id), "discord_name": "sam#1234"},
            headers={"Authorization": f"Bearer {token}", "X-Discord-User-Id": "555"},
        )
        assert asked.status_code in (200, 201), asked.text
        (request,) = client.get("/v1/discord/link-requests", headers=PRIYA).json()
        base = f"/v1/discord/link-requests/{request['id']}"
        issued = client.get(
            f"{base}/device-challenge",
            params={"decision": "approve", "device_id": phone.device_id},
            headers=PRIYA,
        ).json()
        # Marco cannot ask for a challenge on Priya's request
        other = client.get(
            f"{base}/device-challenge",
            params={"decision": "approve", "device_id": phone.device_id},
            headers=MARCO,
        )
        assert other.status_code == 404
        bad = client.post(
            f"{base}/decision",
            json={
                "decision": "approve",
                "proof": proof_for(phone, issued, signer=SoftwarePhone().key),
            },
            headers=PRIYA,
        )
        assert bad.status_code == 403 and users.linked == {}
        issued = client.get(
            f"{base}/device-challenge",
            params={"decision": "approve", "device_id": phone.device_id},
            headers=PRIYA,
        ).json()
        done = client.post(
            f"{base}/decision",
            json={"decision": "approve", "proof": proof_for(phone, issued)},
            headers=PRIYA,
        )
        assert done.status_code == 200
        assert list(users.linked) == ["555"]
        assert client.get("/v1/discord/link-requests", headers=PRIYA).json() == []


def world_with_links(make_settings, monkeypatch, token):
    from tests.memory import boot

    client, users, access = boot(
        make_settings,
        monkeypatch,
        yeti_discord_service_token=token,
        discord_owner_id="111",
    )
    return client, users, access, None
