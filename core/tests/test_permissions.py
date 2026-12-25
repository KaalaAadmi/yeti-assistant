"""Milestone 2 end to end, through the real routes: sensitive calls wait for the data owner's
passkey, run exactly once, and every step lands in the command log. No network, no keys."""

import asyncio
from uuid import uuid4

import pytest

from tests.conftest import users_in
from tests.memory import MemoryAccess, SoftwarePasskey, boot, set_person
from tests.test_chat import MemoryChat, Models, calls_tool, events, text_of
from yeti.auth import User

PRIYA = {"X-Dev-User": "partner"}
MARCO = {"X-Dev-User": "flatmate"}
ARNAV = {"X-Dev-User": "owner"}
JESS = {"X-Dev-User": "guest"}

UNLOCK = calls_tool(
    "home_assistant", {"tool": "HassTurnOn", "arguments": {"name": "front door"}}, "Done"
)
EMAIL = calls_tool("send_email", {"person": "Priya", "subject": "hi", "body": "dinner"}, "Sent!")


def world(make_settings, monkeypatch, stream=UNLOCK):
    chat = MemoryChat()
    client, users, access = boot(make_settings, monkeypatch, chat=chat, models=Models(stream))
    return client, users, access, chat


def register(client, headers, passkey=None):
    passkey = passkey or SoftwarePasskey()
    options = client.post("/v1/passkeys/options", headers=headers).json()
    done = client.post(
        "/v1/passkeys", json={"credential": passkey.register(options)}, headers=headers
    )
    assert done.status_code == 200, done.text
    return passkey


def ask(client, headers, message="unlock the front door"):
    reply = client.post("/v1/chat", json={"message": message}, headers=headers)
    return events(reply.text)


def pending(client, headers):
    return client.get("/v1/approvals", headers=headers).json()


def decide(client, headers, approval, passkey, decision="approve", **kw):
    options = client.get(
        f"/v1/approvals/{approval}/challenge", params={"decision": decision}, headers=headers
    )
    assert options.status_code == 200, options.text
    proof = {"kind": "passkey", "credential": passkey.assert_(options.json(), **kw)}
    return client.post(
        f"/v1/approvals/{approval}/decision",
        json={"decision": decision, "proof": proof},
        headers=headers,
    )


def sent_mail(access):
    return [c for c in access.calls if c["server"] == "email" and c["result"] == "ok"]


def approved(client, response, passkey):
    assert response.status_code == 200, response.text
    done = decide(client, ARNAV, response.json()["approval_id"], passkey)
    assert done.status_code == 200 and done.json()["ran"] is True, done.text


def v(client, person_id):
    """The version a page loaded now would send with a change."""
    people = client.get("/v1/people", headers=ARNAV).json()
    return next(p["version"] for p in people if p["id"] == str(person_id))


# --- who can do what ---------------------------------------------------------------------


def test_a_flatmate_cannot_do_an_owner_only_action(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        for call in (
            lambda: client.get("/v1/people", headers=MARCO),
            lambda: client.post(
                "/v1/people", json={"display_name": "X", "role": "guest"}, headers=MARCO
            ),
            lambda: client.patch(f"/v1/people/{uuid4()}", json={"role": "owner"}, headers=MARCO),
            lambda: client.delete(f"/v1/people/{uuid4()}", headers=MARCO),
            lambda: client.get("/v1/health/connectors", headers=MARCO),
        ):
            assert call().status_code == 403
        assert client.get("/v1/people", headers=ARNAV).status_code == 200


def test_a_flatmate_cannot_reach_the_homelab_even_by_asking_the_model(make_settings, monkeypatch):
    stream = calls_tool("home_assistant", {"tool": "GetLiveContext", "arguments": {}}, "ok")
    client, _, access, _ = world(make_settings, monkeypatch, stream)
    with client:
        evs = ask(client, MARCO, "what is on")
        assert evs[-1][0] == "done"
        (call,) = access.calls
        assert (call["server"], call["result"]) == ("home-assistant", "ok")  # the house is theirs
    from yeti import policy
    from yeti.connectors.base import Risk

    marco = User(uuid4(), "Marco", "flatmate")
    homelab = policy.Call("homelab-ops", "restart_service", {})
    assert policy.decide(marco, homelab, Risk.WRITE).verdict == "deny"


def test_a_guest_has_no_tools_and_nothing_runs(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        evs = ask(client, JESS)
        assert evs[-1][0] == "done"
        assert access.calls == [] and access.approvals == {}


# --- approvals ---------------------------------------------------------------------------


def test_a_sensitive_action_waits_for_the_right_person_then_runs_once(make_settings, monkeypatch):
    client, users, access, chat = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        evs = ask(client, MARCO)
        assert "Arnav's approval" in text_of(evs) and evs[-1][1]["status"] == "awaiting_approval"
        assert pending(client, MARCO) == []  # the asker is not the approver
        assert pending(client, PRIYA) == []
        (waiting,) = pending(client, ARNAV)
        assert waiting["category"] == "shared_house" and waiting["status"] == "pending"
        assert "front door" in waiting["summary"].lower()

        first = decide(client, ARNAV, waiting["id"], arnav_key)
        assert first.status_code == 200 and first.json()["ran"] is True
        assert first.json()["approval"]["status"] == "approved"
        ran = [c for c in access.calls if c["result"] == "ok"]
        assert [c["tool"] for c in ran] == ["intent__HassTurnOn"]

        # a second approval, the same tap again, does nothing and returns the first result
        again = decide(client, ARNAV, waiting["id"], arnav_key)
        assert again.status_code == 200 and again.json()["ran"] is False
        assert again.json()["approval"]["outcome"] == first.json()["approval"]["outcome"]
        assert len([c for c in access.calls if c["result"] == "ok"]) == 1
        assert pending(client, ARNAV) == []


def test_an_email_approval_sends_it_once_and_records_the_approval(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch, EMAIL)
    with client:
        key = register(client, ARNAV)
        ask(client, PRIYA, "email Priya dinner")
        (waiting,) = pending(client, ARNAV)
        assert waiting["category"] == "homelab"
        assert sent_mail(access) == []
        decide(client, ARNAV, waiting["id"], key)
        decide(client, ARNAV, waiting["id"], key)
        assert len(sent_mail(access)) == 1


def await_user(users, role):
    return next(u for u in users.users.values() if u.role == role)


def _uuid(text):
    from uuid import UUID

    return UUID(text)


def test_a_rejected_approval_never_runs(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        done = decide(client, ARNAV, waiting["id"], key, "reject")
        assert done.json()["approval"]["status"] == "rejected" and done.json()["ran"] is False
        late = decide(client, ARNAV, waiting["id"], key, "approve")  # too late, it stays rejected
        assert late.json()["approval"]["status"] == "rejected" and late.json()["ran"] is False
        assert not [c for c in access.calls if c["result"] == "ok"]


def test_an_expired_approval_never_runs(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        options = client.get(
            f"/v1/approvals/{waiting['id']}/challenge",
            params={"decision": "approve"},
            headers=ARNAV,
        ).json()
        proof = {"kind": "passkey", "credential": key.assert_(options)}
        # ten minutes and a second later (the service's clock is the one that counts)
        client.app.state.approvals.now = lambda: (
            access.approvals[_uuid(waiting["id"])].expires_at + _minutes(0.02)
        )
        assert pending(client, ARNAV) == []
        late = client.post(
            f"/v1/approvals/{waiting['id']}/decision",
            json={"decision": "approve", "proof": proof},
            headers=ARNAV,
        )
        assert late.json()["approval"]["status"] == "expired" and late.json()["ran"] is False
        assert not [c for c in access.calls if c["result"] == "ok"]


def _minutes(n):
    from datetime import timedelta

    return timedelta(minutes=n)


def test_a_forbidden_action_never_runs_even_if_an_approval_is_stored(make_settings, monkeypatch):
    client, users, access, chat = world(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        stored = access.approvals[_uuid(waiting["id"])]
        access.approvals[stored.id] = type(stored)(
            **{**stored.__dict__, "action": {"server": "tesla", "tool": "unlock", "input": {}}}
        )
        done = decide(client, ARNAV, waiting["id"], key)
        assert done.json()["approval"]["result"] == "YETI never does that, even with an approval."
        assert [c["result"] for c in access.calls if c["server"] == "tesla"] == ["denied"]


# --- who can't approve -------------------------------------------------------------------


def test_discord_chat_and_voice_cannot_approve(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch, UNLOCK)
    token = "discord-service-token-0123456789"
    with client:
        key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        body = {"decision": "approve", "proof": {"kind": "passkey", "credential": {}}}
        url = f"/v1/approvals/{waiting['id']}/decision"
        bot = {"Authorization": f"Bearer {token}", "X-Discord-User-Id": "111"}
        assert client.post(url, json=body, headers=bot).status_code in (401, 501)
        assert client.get("/v1/approvals", headers=bot).status_code in (401, 501)
        assert client.post(url, json=body).status_code in (401, 501)
        # a chat message that says "approve" is just a message
        ask(client, ARNAV, "approve the pending unlock")
        assert access.approvals[_uuid(waiting["id"])].status == "pending"
        assert not [c for c in access.calls if c["result"] == "ok"]
        assert key  # arnav could have, from his device


def test_without_a_valid_passkey_proof_nobody_approves_not_even_arnav(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        url = f"/v1/approvals/{waiting['id']}/decision"

        def post(proof):
            return client.post(url, json={"decision": "approve", "proof": proof}, headers=ARNAV)

        assert post({"kind": "voice"}).status_code == 400
        assert post({"kind": "passkey"}).status_code == 403
        assert post({"kind": "passkey", "credential": {"id": "nope"}}).status_code == 403
        stranger = SoftwarePasskey()  # a key arnav never registered
        options = client.get(
            f"/v1/approvals/{waiting['id']}/challenge",
            params={"decision": "approve"},
            headers=ARNAV,
        ).json()
        assert post({"kind": "passkey", "credential": stranger.assert_(options)}).status_code == 403
        # a registered key, but no user verification (no Face ID / fingerprint)
        no_uv = arnav_key.assert_(options, user_verified=False)
        assert post({"kind": "passkey", "credential": no_uv}).status_code == 403
        # a registered key signing a different decision's challenge
        wrong = arnav_key.assert_(
            options,
            challenge=client.get(
                f"/v1/approvals/{waiting['id']}/challenge",
                params={"decision": "reject"},
                headers=ARNAV,
            ).json()["challenge"],
        )
        assert post({"kind": "passkey", "credential": wrong}).status_code == 403
        assert access.approvals[_uuid(waiting["id"])].status == "pending"
        assert not [c for c in access.calls if c["result"] == "ok"]


def test_the_asker_and_other_people_cannot_decide_someone_elses_approval(
    make_settings, monkeypatch
):
    client, _, access, _ = world(make_settings, monkeypatch)
    with client:
        register(client, ARNAV)
        marco_key, priya_key = register(client, MARCO), register(client, PRIYA)
        ask(client, MARCO)
        (waiting,) = access.approvals.values()
        url = f"/v1/approvals/{waiting.id}/decision"
        body = {"decision": "approve", "proof": {"kind": "passkey", "credential": {}}}
        for headers in (MARCO, PRIYA):
            assert client.post(url, json=body, headers=headers).status_code == 403
        assert (
            client.get(
                f"/v1/approvals/{waiting.id}/challenge?decision=approve", headers=MARCO
            ).status_code
            == 403
        )
        assert marco_key and priya_key
        assert access.approvals[waiting.id].status == "pending"


def test_someone_arnav_granted_the_category_can_approve_it_and_only_it(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        priya_key = register(client, PRIYA)
        priya = await_user(users, "partner")
        ask(client, MARCO)
        (waiting,) = access.approvals.values()
        assert pending(client, PRIYA) == []
        url = f"/v1/people/{priya.id}"
        granted = client.patch(
            url, json={"grants": ["house_devices"], "version": v(client, priya.id)}, headers=ARNAV
        )
        approved(client, granted, arnav_key)
        assert [a["id"] for a in pending(client, PRIYA)] == [str(waiting.id)]
        assert decide(client, PRIYA, str(waiting.id), priya_key).json()["ran"] is True
        approved(
            client,
            client.patch(url, json={"grants": [], "version": v(client, priya.id)}, headers=ARNAV),
            arnav_key,
        )
        ask(client, MARCO)
        assert pending(client, PRIYA) == []


def test_people_and_arnavs_own_things_cannot_be_granted(make_settings, monkeypatch):
    client, users, *_ = world(make_settings, monkeypatch)
    with client:
        priya = await_user(users, "partner")
        for bad in ("arnav", "people", "own"):
            r = client.patch(f"/v1/people/{priya.id}", json={"grants": [bad]}, headers=ARNAV)
            assert r.status_code == 422


# --- the command log ---------------------------------------------------------------------


def test_every_step_shows_in_the_log_including_denied_and_pending(make_settings, monkeypatch):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        key = register(client, ARNAV)
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        shown = client.get("/v1/history", headers=MARCO).json()
        (turn,) = shown
        assert turn["status"] == "awaiting_approval"
        (call,) = turn["tool_calls"]
        assert (call["result"], call["risk"], call["approval_status"]) == (
            "pending_approval",
            "sensitive",
            "pending",
        )
        decide(client, ARNAV, waiting["id"], key)
        calls = client.get("/v1/history", headers=ARNAV).json()[0]["tool_calls"]
        assert [(c["result"], c["approval_status"]) for c in calls] == [
            ("pending_approval", "approved"),
            ("ok", "approved"),
        ]
        # a denied call is logged too
        access.calls.clear()
        from yeti.gate import Denied

        gate = client.app.state.chat.gate
        turn_id = next(iter(access.turns))

        async def denied():
            from yeti import policy

            marco = await_user(users, "flatmate")
            with pytest.raises(Denied):
                await gate.run(marco, turn_id, policy.Call("homelab-ops", "restart", {}), _boom)

        asyncio.run(denied())
        assert [c["result"] for c in access.calls] == ["denied"]


async def _boom():
    raise AssertionError("a denied call must never reach its connector")


def test_one_person_cannot_see_anothers_history_and_arnav_sees_all(make_settings, monkeypatch):
    client, users, *_ = world(
        make_settings,
        monkeypatch,
        calls_tool("home_assistant", {"tool": "GetLiveContext", "arguments": {}}, "ok"),
    )
    with client:
        ask(client, MARCO, "marco asks")
        ask(client, PRIYA, "priya asks")
        marco, priya = await_user(users, "flatmate"), await_user(users, "partner")
        assert [t["input_text"] for t in client.get("/v1/history", headers=MARCO).json()] == [
            "marco asks"
        ]
        assert [t["input_text"] for t in client.get("/v1/history", headers=PRIYA).json()] == [
            "priya asks"
        ]
        assert client.get(f"/v1/history?person={priya.id}", headers=MARCO).status_code == 403
        assert client.get(f"/v1/history?person={marco.id}", headers=MARCO).status_code == 200
        everyone = client.get("/v1/history", headers=ARNAV).json()
        assert sorted(t["input_text"] for t in everyone) == ["marco asks", "priya asks"]
        only = client.get(f"/v1/history?person={priya.id}", headers=ARNAV).json()
        assert [t["input_text"] for t in only] == ["priya asks"]
        assert client.get("/v1/history").status_code == 401


# --- people ------------------------------------------------------------------------------


def test_arnav_adds_changes_and_removes_people_and_a_removed_person_is_out(
    make_settings, monkeypatch
):
    client, users, *_ = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        key = {"Idempotency-Key": "add-sam-1", **ARNAV}
        body = {"display_name": "Sam", "role": "flatmate", "grants": ["house_devices"]}
        sam = client.post("/v1/people", json=body, headers=key).json()
        repeat = client.post("/v1/people", json=body, headers=key).json()
        assert repeat["id"] == sam["id"]  # a retry adds no second person
        assert [p["display_name"] for p in client.get("/v1/people", headers=ARNAV).json()].count(
            "Sam"
        ) == 1
        assert (sam["role"], sam["grants"]) == ("flatmate", ["house_devices"])
        url = f"/v1/people/{sam['id']}"
        changed = client.patch(
            url, json={"role": "partner", "version": v(client, sam["id"])}, headers=ARNAV
        )
        approved(client, changed, arnav_key)
        (now,) = [p for p in client.get("/v1/people", headers=ARNAV).json() if p["id"] == sam["id"]]
        assert now["role"] == "partner" and now["grants"] == ["house_devices"]
        approved(client, client.delete(url, headers=ARNAV), arnav_key)
        (gone,) = client.get("/v1/people/removed", headers=ARNAV).json()
        assert gone["id"] == sam["id"] and gone["deletes_at"] > gone["removed_at"]
        assert sam["id"] not in [p["id"] for p in client.get("/v1/people", headers=ARNAV).json()]
        assert client.delete(f"/v1/people/{sam['id']}", headers=ARNAV).status_code == 404
        owner = await_user(users, "owner")
        for call in (
            lambda: client.patch(
                f"/v1/people/{owner.id}",
                json={"role": "guest", "version": v(client, owner.id)},
                headers=ARNAV,
            ),
            lambda: client.delete(f"/v1/people/{owner.id}", headers=ARNAV),
        ):
            assert call().status_code == 400  # there is always one owner
        bad = client.post("/v1/people", json={"display_name": "X", "role": "owner"}, headers=ARNAV)
        assert bad.status_code == 422


CHANGES = {
    "role": lambda c, url: c.patch(
        url, json={"role": "partner", "version": v(c, url.rsplit("/", 1)[1])}, headers=ARNAV
    ),
    "grants": lambda c, url: c.patch(
        url,
        json={"grants": ["shared_lists"], "version": v(c, url.rsplit("/", 1)[1])},
        headers=ARNAV,
    ),
    "removal": lambda c, url: c.delete(url, headers=ARNAV),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_to_a_person_does_nothing_without_his_signed_approval(
    make_settings, monkeypatch, change
):
    client, users, *_ = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        marco = await_user(users, "flatmate")

        def seen():
            rows = client.get("/v1/people", headers=ARNAV).json()
            return next(((p["role"], p["grants"]) for p in rows if p["id"] == str(marco.id)), None)

        before = seen()
        asked = CHANGES[change](client, f"/v1/people/{marco.id}")
        (waiting,) = pending(client, ARNAV)
        assert waiting["category"] == "people" and marco.display_name in waiting["summary"]
        card = asked.json()["approval_id"]
        url = f"/v1/approvals/{card}/decision"
        unsigned = client.post(url, json={"decision": "approve"}, headers=ARNAV)
        assert unsigned.status_code >= 400 and seen() == before
        forged = {"kind": "passkey", "credential": {}}
        body = {"decision": "approve", "proof": forged}
        assert client.post(url, json=body, headers=ARNAV).status_code >= 400
        assert seen() == before
        assert client.get(f"/v1/approvals/{card}/challenge", headers=MARCO).status_code >= 400
        approved(client, asked, arnav_key)
        assert seen() != before


def test_of_two_waiting_grant_changes_the_second_cannot_undo_the_first(make_settings, monkeypatch):
    client, users, *_ = world(make_settings, monkeypatch)
    with client:
        arnav_key = register(client, ARNAV)
        marco = await_user(users, "flatmate")
        set_person(client, marco.id, grants=["shared_lists", "house_devices"])
        url = f"/v1/people/{marco.id}"
        # each is one box unticked while the other still waits, as the web app sends it
        seen = v(client, marco.id)
        first = client.patch(
            url, json={"grants": ["house_devices"], "version": seen}, headers=ARNAV
        )
        second = client.patch(
            url, json={"grants": ["shared_lists"], "version": seen}, headers=ARNAV
        )
        approved(client, first, arnav_key)
        (card,) = pending(client, ARNAV)
        late = decide(client, ARNAV, second.json()["approval_id"], arnav_key).json()
        assert late["approval"]["outcome"] == "failed" and card["id"] == late["approval"]["id"]
        rows = client.get("/v1/people", headers=ARNAV).json()
        assert next(p["grants"] for p in rows if p["id"] == str(marco.id)) == ["house_devices"]


# --- passkeys ----------------------------------------------------------------------------


def test_registering_a_passkey_needs_the_challenge_it_was_given(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        passkey = SoftwarePasskey()
        options = client.post("/v1/passkeys/options", headers=ARNAV).json()
        other = client.post("/v1/passkeys/options", headers=ARNAV).json()  # replaces the first
        stale = client.post(
            "/v1/passkeys", json={"credential": passkey.register(options)}, headers=ARNAV
        )
        assert stale.status_code == 400
        assert client.get("/v1/passkeys", headers=ARNAV).json()["count"] == 0
        assert (
            client.post(  # a failed try uses the challenge up
                "/v1/passkeys", json={"credential": passkey.register(other)}, headers=ARNAV
            ).status_code
            == 400
        )
        again = client.post("/v1/passkeys/options", headers=ARNAV).json()
        fresh = client.post(
            "/v1/passkeys", json={"credential": passkey.register(again)}, headers=ARNAV
        )
        assert fresh.json() == {"count": 1}
        assert client.get("/v1/passkeys", headers=MARCO).json()["count"] == 0  # not shared


def test_a_passkey_from_the_wrong_site_is_refused(make_settings, monkeypatch):
    client, *_ = world(make_settings, monkeypatch)
    with client:
        evil = SoftwarePasskey(origin="http://evil.example")
        options = client.post("/v1/passkeys/options", headers=ARNAV).json()
        r = client.post("/v1/passkeys", json={"credential": evil.register(options)}, headers=ARNAV)
        assert r.status_code == 400


def test_house_settings_decide_whether_email_needs_approval(make_settings, monkeypatch):
    client, _, access, _ = world(make_settings, monkeypatch, EMAIL)
    with client:
        access.settings["email.require_approval"] = False  # Arnav's switch, read on every turn
        evs = ask(client, PRIYA, "email Priya dinner")
        assert evs[-1][1]["status"] == "ok"
        assert len(sent_mail(access)) == 1 and access.approvals == {}


def test_users_in_still_builds_a_store(make_settings):
    assert len(users_in("owner", "guest").users) == 2 and MemoryAccess
