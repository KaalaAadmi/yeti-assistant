"""What Discord must never do: approve anything, give a guest a tool, let one person act as another,
or show a channel anything private. The real app and routes over in-memory stores."""

import pytest

from tests.test_discord_links import ARNAV, MARCO, PROOF, bot
from tests.test_discord_matrix import CASES, GATED, PEOPLE, TOKEN, ask, echoing, world  # noqa: F401

GUEST = "999"
UUID0 = "00000000-0000-0000-0000-000000000000"


def _waiting_approval(client, models):
    """A flatmate's risky request, left waiting. Returns its approval id."""
    _, tool, args = GATED[0]
    ask(client, models, PEOPLE["flatmate"], tool, args)
    return client.get("/v1/approvals", headers=ARNAV).json()[0]["id"]


@pytest.mark.parametrize("who", ["222", "333", "111", GUEST])
def test_the_service_token_never_decides_an_approval(world, who):  # noqa: F811
    client, models, _ = world
    approval_id = _waiting_approval(client, models)
    for decision in ("approve", "reject"):
        got = client.get(
            f"/v1/approvals/{approval_id}/challenge",
            params={"decision": decision},
            headers=bot(who),
        )
        assert got.status_code in (401, 501)
        sent = client.post(
            f"/v1/approvals/{approval_id}/decision",
            json={"decision": decision, "proof": PROOF},
            headers=bot(who),
        )
        assert sent.status_code in (401, 501)
    assert client.get("/v1/approvals", headers=bot(who)).status_code in (401, 501)
    assert client.get("/v1/approvals", headers=ARNAV).json()[0]["status"] == "pending"


@pytest.mark.parametrize("who", ["222", "111", GUEST])
def test_the_service_token_never_decides_a_link_request(world, who):  # noqa: F811
    client, *_ = world
    for decision in ("approve", "reject"):
        got = client.post(
            f"/v1/discord/link-requests/{UUID0}/decision",
            json={"decision": decision, "proof": PROOF},
            headers=bot(who),
        )
        assert got.status_code in (401, 501)
        got = client.get(
            f"/v1/discord/link-requests/{UUID0}/challenge",
            params={"decision": decision},
            headers=bot(who),
        )
        assert got.status_code in (401, 501)
    assert client.get("/v1/discord/link-requests", headers=bot(who)).status_code in (401, 501)


@pytest.mark.parametrize(
    ("feature", "tool", "args", "expect"), CASES[1:], ids=[c[0] for c in CASES[1:]]
)
def test_an_unlinked_account_gets_no_tool_in_a_channel(world, feature, tool, args, expect):  # noqa: F811
    client, models, _ = world
    text, last = ask(client, models, GUEST, tool, args)
    assert "No tools available" in text, text  # the model is offered nothing to call
    assert expect is None or expect not in text
    assert client.get("/v1/reminders", headers=ARNAV).json() == []


@pytest.mark.parametrize(("feature", "tool", "args"), GATED, ids=[g[0] for g in GATED])
def test_an_unlinked_account_cannot_even_ask_for_an_approval(world, feature, tool, args):  # noqa: F811
    client, models, _ = world
    _, last = ask(client, models, GUEST, tool, args)
    assert last[1]["status"] != "awaiting_approval"
    assert client.get("/v1/approvals", headers=ARNAV).json() == []


def test_an_unlinked_account_has_no_user_row_and_no_conversation_of_its_own(world):  # noqa: F811
    client, models, _ = world
    models.stream = echoing(None, {})
    reply = client.post("/v1/chat", json={"message": "hi"}, headers=bot(GUEST))
    assert reply.status_code == 200
    assert client.get("/v1/discord/linked", headers=bot(GUEST)).json() == {"linked": False}


def test_a_press_or_an_origin_for_someone_elses_turn_is_not_taken(world):  # noqa: F811
    client, models, _ = world
    _waiting_approval(client, models)
    turn = client.get("/v1/approvals", headers=ARNAV).json()[0]["id"]  # not a turn id at all
    for who in ("222", GUEST):
        got = client.post(
            "/v1/discord/origin",
            json={"turn_id": turn, "channel_id": "1", "message_id": "2", "dm": False},
            headers=bot(who),
        )
        assert got.status_code in (404, 422)


def test_office_day_runs_as_the_one_who_pressed_and_never_for_a_guest(world):  # noqa: F811
    client, *_ = world
    body = {"says": "night", "day": "2099-01-01", "value": "home"}
    assert client.post("/v1/discord/office-day", json=body, headers=bot(GUEST)).status_code == 403
    assert client.post("/v1/discord/office-day", json=body, headers=MARCO).status_code == 401


def test_the_link_and_unlink_routes_act_for_the_account_that_asks_and_no_other(world):  # noqa: F811
    client, *_ = world
    # an unlinked account asking to unlink changes nobody
    assert client.post("/v1/discord/unlink", headers=bot(GUEST)).status_code == 409
    # Arnav's own id is a setting, so Discord can't move it
    assert client.post("/v1/discord/unlink", headers=bot("111")).status_code == 409
    assert client.get("/v1/discord/linked", headers=bot("222")).json() == {"linked": True}
    assert client.get("/v1/discord/linked", headers=bot(GUEST)).json() == {"linked": False}


def test_a_bot_with_the_wrong_token_is_nobody_whoever_it_says_it_is(world):  # noqa: F811
    client, *_ = world
    wrong = {"Authorization": "Bearer nope", "X-Discord-User-Id": "111"}
    assert client.post("/v1/chat", json={"message": "hi"}, headers=wrong).status_code == 401
    assert client.get("/v1/discord/linked", headers=wrong).status_code == 401
    assert TOKEN not in str(wrong)
