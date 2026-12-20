"""Linking a Discord account: the request, the approval on the person's own device, the three-strike
block, the hour's expiry and unlinking. The real app and routes over in-memory stores."""

import asyncio

import pytest

from tests.memory import Clock, boot
from tests.test_approvals import AlwaysValid, Refuses

TOKEN = "discord-service-token-0123456789"
OWNER_ID, STRANGER = "111", "555"
SAM = {"X-Dev-User": "partner"}  # the person the request is for
ARNAV = {"X-Dev-User": "owner"}
MARCO = {"X-Dev-User": "flatmate"}
PROOF = {"kind": "passkey", "credential": {}}


def bot(discord_id=STRANGER):
    return {"Authorization": f"Bearer {TOKEN}", "X-Discord-User-Id": discord_id}


@pytest.fixture
def world(make_settings, monkeypatch):
    settings = {"yeti_discord_service_token": TOKEN, "discord_owner_id": OWNER_ID}
    c, users, access = boot(make_settings, monkeypatch, **settings)
    with c:
        clock = Clock()
        c.app.state.links.clock = clock
        c.app.state.links.verifiers = {"passkey": AlwaysValid()}
        people = {u.role: u for u in users.users.values()}
        yield c, users, clock, people


def link(users, discord_id, person):
    asyncio.run(users.set_discord(person.id, discord_id))


def ask(c, people, who="partner", name="sam#1234", discord_id=STRANGER):
    return c.post(
        "/v1/discord/link",
        json={"person_id": str(people[who].id), "discord_name": name},
        headers=bot(discord_id),
    )


def decide(c, request_id, decision="approve", headers=SAM):
    return c.post(
        f"/v1/discord/link-requests/{request_id}/decision",
        json={"decision": decision, "proof": PROOF},
        headers=headers,
    )


def dms(c):
    return [
        (r["discord_id"], r["body"])
        for r in c.app.state.outbox.store.rows
        if r["discord_id"] and r["sent_at"] is None and r["failed_at"] is None
    ]


def test_the_names_to_pick_from_are_active_partners_and_flatmates_only(world):
    c, users, _, people = world
    names = {m["display_name"] for m in c.get("/v1/discord/members", headers=bot()).json()}
    assert names == {people["partner"].display_name, people["flatmate"].display_name}


def test_the_members_list_needs_the_service_token(world):
    c, *_ = world
    assert c.get("/v1/discord/members").status_code == 401
    assert c.get("/v1/discord/members", headers=SAM).status_code == 401


def test_a_request_waits_for_that_person_and_nobody_else_sees_it(world):
    c, _, _, people = world
    made = ask(c, people)
    assert made.status_code == 201
    mine = c.get("/v1/discord/link-requests", headers=SAM).json()
    assert [(r["id"], r["discord_name"]) for r in mine] == [(made.json()["id"], "sam#1234")]
    assert c.get("/v1/discord/link-requests", headers=MARCO).json() == []
    assert c.get("/v1/discord/link-requests", headers=ARNAV).json() == []
    assert people["partner"].discord_id is None  # nothing changed yet


def test_asking_for_a_name_does_nothing_until_that_person_approves(world):
    c, users, _, people = world
    made = ask(c, people, "flatmate").json()
    assert decide(c, made["id"], headers=SAM).status_code == 404  # not Sam's request to decide
    assert decide(c, made["id"], headers=ARNAV).status_code == 404  # not even Arnav's
    assert users.linked == {}


def test_approving_links_the_account_and_the_account_is_told_by_dm(world):
    c, users, _, people = world
    made = ask(c, people).json()
    assert decide(c, made["id"]).status_code == 200
    assert users.linked[STRANGER].id == people["partner"].id
    assert c.get("/v1/discord/linked", headers=bot()).json() == {"linked": True}
    [(to, body)] = dms(c)
    assert to == STRANGER and "linked" in body.lower()
    assert c.get("/v1/discord/link-requests", headers=SAM).json() == []


def test_rejecting_links_nothing_and_the_account_is_told_by_dm(world):
    c, users, _, people = world
    made = ask(c, people).json()
    assert decide(c, made["id"], "reject").status_code == 200
    assert users.linked == {}
    assert dms(c) == [(STRANGER, "That link request was declined.")]


def test_a_bad_signature_decides_nothing(world):
    c, users, _, people = world
    c.app.state.links.verifiers = {"passkey": Refuses()}
    made = ask(c, people).json()
    assert decide(c, made["id"]).status_code == 403
    assert users.linked == {} and len(c.get("/v1/discord/link-requests", headers=SAM).json()) == 1


def test_a_decision_with_no_proof_or_an_unknown_kind_is_refused(world):
    c, _, _, people = world
    made = ask(c, people).json()
    odd = c.post(
        f"/v1/discord/link-requests/{made['id']}/decision",
        json={"decision": "approve", "proof": {"kind": "discord"}},
        headers=SAM,
    )
    assert odd.status_code == 400


def test_discord_has_no_way_to_decide_a_request(world):
    c, users, _, people = world
    made = ask(c, people).json()
    path = f"/v1/discord/link-requests/{made['id']}/decision"
    body = {"decision": "approve", "proof": PROOF}
    assert c.post(path, json=body, headers=bot(STRANGER)).status_code in (401, 501)
    assert c.post(path, json=body, headers=bot(OWNER_ID)).status_code in (401, 501)
    assert c.post(path, json=body).status_code in (401, 501)
    assert users.linked == {}


def test_an_account_that_is_already_linked_makes_no_request(world):
    c, users, _, people = world
    link(users, "222", people["flatmate"])
    again = ask(c, people, discord_id="222")
    assert (again.status_code, again.json()["detail"]) == (409, "That account is already linked.")
    assert c.get("/v1/discord/link-requests", headers=SAM).json() == []


def test_arnavs_own_account_cannot_ask(world):
    c, _, _, people = world
    assert ask(c, people, discord_id=OWNER_ID).status_code == 409


def test_a_second_request_while_one_waits_is_refused(world):
    c, _, _, people = world
    assert ask(c, people).status_code == 201
    second = ask(c, people, "flatmate")
    assert second.status_code == 409 and "already waiting" in second.json()["detail"]
    assert len(c.get("/v1/discord/link-requests", headers=MARCO).json()) == 0


def test_a_guest_a_removed_person_and_arnav_cannot_be_picked(world):
    c, users, _, people = world
    assert ask(c, people, "owner").status_code == 409
    assert ask(c, people, "guest").status_code == 409
    gone = c.delete(f"/v1/people/{people['flatmate'].id}", headers=ARNAV)
    assert gone.status_code == 200
    assert ask(c, people, "flatmate").status_code == 409


def test_three_declines_block_the_account_until_arnav_clears_it(world):
    c, _, _, people = world
    for _ in range(3):
        made = ask(c, people).json()
        assert decide(c, made["id"], "reject").status_code == 200
    blocked = ask(c, people)
    assert blocked.status_code == 409 and "Ask Arnav" in blocked.json()["detail"]
    assert "can't ask again" in dms(c)[-1][1]  # the third decline said so
    assert c.get("/v1/people/discord-blocks", headers=SAM).status_code == 403
    [row] = c.get("/v1/people/discord-blocks", headers=ARNAV).json()
    assert (row["discord_id"], row["rejections"]) == (STRANGER, 3)
    assert c.delete(f"/v1/people/discord-blocks/{STRANGER}", headers=SAM).status_code == 403
    assert c.delete(f"/v1/people/discord-blocks/{STRANGER}", headers=ARNAV).status_code == 204
    assert ask(c, people).status_code == 201
    assert c.delete(f"/v1/people/discord-blocks/{STRANGER}", headers=ARNAV).status_code == 404


def test_two_declines_do_not_block(world):
    c, _, _, people = world
    for _ in range(2):
        decide(c, ask(c, people).json()["id"], "reject")
    assert ask(c, people).status_code == 201


def test_a_request_runs_out_after_an_hour_and_the_account_is_told(world):
    c, users, clock, people = world
    made = ask(c, people).json()
    clock.advance(minutes=59)
    assert len(c.get("/v1/discord/link-requests", headers=SAM).json()) == 1
    clock.advance(minutes=2)
    assert c.get("/v1/discord/link-requests", headers=SAM).json() == []
    assert decide(c, made["id"]).status_code == 409  # too late, whatever the signature says
    assert users.linked == {}
    assert asyncio.run(c.app.state.links.expire()) == 0  # the lookup above already ended it
    assert "ran out" in dms(c)[-1][1]
    assert ask(c, people).status_code == 201  # and a new one may be made


def test_a_run_out_request_does_not_hold_the_place_for_a_new_one(world):
    c, _, clock, people = world
    ask(c, people)
    clock.advance(hours=2)
    assert ask(c, people, "flatmate").status_code == 201


def test_linking_again_replaces_the_older_account_which_becomes_a_guest(world):
    c, users, _, people = world
    decide(c, ask(c, people, discord_id="777").json()["id"])
    assert users.linked["777"].id == people["partner"].id
    decide(c, ask(c, people, discord_id="888").json()["id"])
    assert "777" not in users.linked and users.linked["888"].id == people["partner"].id
    assert c.get("/v1/discord/linked", headers=bot("777")).json() == {"linked": False}


def test_a_linked_person_unlinks_from_discord_at_once(world):
    c, users, _, people = world
    link(users, "222", people["partner"])
    assert c.post("/v1/discord/unlink", headers=bot("222")).status_code == 204
    assert users.linked == {}
    assert c.get("/v1/discord/linked", headers=bot("222")).json() == {"linked": False}


def test_a_guest_has_nothing_to_unlink_and_arnav_cannot_unlink_his_setting(world):
    c, *_ = world
    assert c.post("/v1/discord/unlink", headers=bot(STRANGER)).status_code == 409
    assert c.post("/v1/discord/unlink", headers=bot(OWNER_ID)).status_code == 409
    assert c.post("/v1/discord/unlink").status_code == 401


def test_a_person_unlinks_themself_from_settings_and_arnav_unlinks_anyone(world):
    c, users, _, people = world
    link(users, "222", people["partner"])
    link(users, "333", people["flatmate"])
    assert c.delete("/v1/me/discord", headers=SAM).status_code == 204
    assert "222" not in users.linked and "333" in users.linked
    assert c.delete("/v1/me/discord", headers=SAM).status_code == 409  # nothing left to unlink
    assert c.delete(f"/v1/people/{people['flatmate'].id}/discord", headers=SAM).status_code == 403
    assert c.delete(f"/v1/people/{people['flatmate'].id}/discord", headers=ARNAV).status_code == 204
    assert users.linked == {}


def test_removing_a_person_drops_their_link(world):
    c, users, _, people = world
    link(users, "222", people["partner"])
    c.delete(f"/v1/people/{people['partner'].id}", headers=ARNAV)
    assert c.get("/v1/discord/linked", headers=bot("222")).json() == {"linked": False}


def test_the_account_is_shown_as_linked_in_people_and_me(world):
    c, users, _, people = world
    decide(c, ask(c, people).json()["id"])
    me = c.get("/v1/me", headers=SAM).json()
    assert me["discord_linked"] is True
    assert me["discord_name"] == "sam#1234"
    row = next(
        p for p in c.get("/v1/people", headers=ARNAV).json() if p["id"] == str(people["partner"].id)
    )
    assert row["discord_linked"] is True
    assert row["discord_name"] == "sam#1234"
    assert c.get("/v1/me", headers=MARCO).json()["discord_linked"] is False
    assert c.delete("/v1/me/discord", headers=SAM).status_code == 204
    gone = next(
        p for p in c.get("/v1/people", headers=ARNAV).json() if p["id"] == str(people["partner"].id)
    )
    assert (gone["discord_linked"], gone["discord_name"]) == (False, None)


def test_a_challenge_is_only_for_the_person_it_is_for(world):
    c, _, _, people = world
    made = ask(c, people).json()
    path = f"/v1/discord/link-requests/{made['id']}/challenge?decision=approve"
    assert c.get(path, headers=MARCO).status_code == 404
    assert c.get(path, headers=bot()).status_code in (401, 501)


def test_the_sweep_ends_lapsed_requests_without_anyone_opening_the_app(world):
    c, _, clock, people = world
    ask(c, people)
    clock.advance(hours=2)
    assert asyncio.run(c.app.state.links.expire()) == 1
    assert asyncio.run(c.app.state.links.expire()) == 0  # once only
    assert [b for _, b in dms(c)].count(
        "That link request ran out. Send /link again if you still want it."
    ) == 1
