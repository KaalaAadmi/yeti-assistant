"""Q52: Arnav reads everyone's history, but not the words of another person's private request."""

import pytest

from tests.test_permissions import ARNAV, MARCO, ask, await_user, world
from yeti.masking import MASK, mask_private

TURN = {
    "input_text": "my blood results",
    "reply_text": "all fine",
    "data_class": "private",
    "status": "done",
    "tool_calls": [{"tool": "Get", "output_summary": "HDL 1.4"}],
}


def test_the_mask_alone():
    shown = mask_private(TURN, own=False)
    assert (shown["input_text"], shown["reply_text"], shown["tool_calls"]) == (MASK, MASK, [])
    assert shown["masked"] and shown["status"] == "done"
    assert mask_private(TURN, own=True) == TURN
    assert TURN["input_text"] == "my blood results"  # the stored row is not touched


@pytest.mark.parametrize("data_class", ["public", "personal"])
def test_a_turn_that_is_not_private_is_unchanged(data_class):
    turn = {**TURN, "data_class": data_class}
    assert mask_private(turn, own=False) == turn


def test_a_turn_with_no_class_yet_is_masked():
    """The class is written when a turn finishes: a running or crashed one may be private."""
    assert mask_private({**TURN, "data_class": None}, own=False)["input_text"] == MASK


@pytest.mark.parametrize("data_class", ["private", None])
def test_arnav_gets_the_mask_and_marco_his_own_words(make_settings, monkeypatch, data_class):
    client, users, access, _ = world(make_settings, monkeypatch)
    with client:
        ask(client, MARCO, "my blood results")
        marco = await_user(users, "flatmate")
        (turn_id, turn), *_ = access.turns.items()
        turn["data_class"] = data_class
        (seen,) = client.get("/v1/history", headers=ARNAV).json()
        assert (seen["input_text"], seen["reply_text"], seen["masked"]) == (MASK, MASK, True)
        assert seen["tool_calls"] == [] and seen["user_name"] == marco.display_name
        (own,) = client.get("/v1/history", headers=MARCO).json()
        assert own["input_text"] == "my blood results" and not own["masked"]
        cid = client.get("/v1/conversations", headers=MARCO).json()[0]["id"]
        (seen,) = client.get(f"/v1/conversations/{cid}", headers=ARNAV).json()
        assert (seen["input_text"], seen["masked"]) == (MASK, True)
        (own,) = client.get(f"/v1/conversations/{cid}", headers=MARCO).json()
        assert own["input_text"] == "my blood results"
