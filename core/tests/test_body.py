"""Anything about a body or a size stays on the local role."""

import pytest

from tests.test_chat import Models, _say, chat_service, registry, run  # noqa: F401
from yeti.closing import BODY, PERSONAL, PRIVATE_TAG, tag_for
from yeti.models import FAST, PRIVATE
from yeti.triage import should_reply


@pytest.mark.parametrize(
    "said",
    [
        "I'm a 32 waist, will these fit",
        "my waist is 34 inches",
        "what's my inseam again",
        "I weigh 80 kg",
        "I'm 180 cm",
        "get the shirt in size M",
        "my shoe size is 43",
        "find boots, size 9",
        "my chest measures 40",
        "what suits my body shape",
    ],
)
def test_body_and_sizes_are_recognised(said):
    assert BODY.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "what size is the file",
        "move the chest of drawers",
        "I'm 10 minutes away",
        "the weight of the parcel",
        "set the font size 12",
        "turn off the lights",
        "what should I wear tonight",
    ],
)
def test_ordinary_words_are_not(said):
    assert not BODY.search(said)


async def test_a_message_about_sizes_runs_on_yeti_private(registry):  # noqa: F811
    models = Models(lambda m, i: _say("ok"))
    service = chat_service(models)
    await run(service, registry, "my waist is 34 inches")
    await run(service, registry, "hello there")
    assert models.roles == [PRIVATE, FAST]


def test_a_remembered_size_is_private():
    assert tag_for({"tag": PERSONAL}, "Arnav's shoe size is 43") == PRIVATE_TAG


@pytest.mark.parametrize(
    ("message", "recent"),
    [
        ("do you think my waist is 34 inches", []),
        ("what do you all think of this", [("Sam", "he's a size 12 now")]),
    ],
)
async def test_triage_never_sends_sizes_to_a_cloud_role(message, recent):
    asked = []

    class Gate:
        async def ask(self, prompt, *, wanted=FAST, private=False):
            asked.append(private)
            return "I can't", PRIVATE if private else wanted

    assert await should_reply(message, Gate(), recent=recent) is False
    assert asked == [True]


@pytest.mark.parametrize("said", ["Cut to hide your waist.", "Good for your height"])
def test_words_said_to_the_owner_count_too(said):
    assert BODY.search(said)
