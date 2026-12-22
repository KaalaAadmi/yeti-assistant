from uuid import uuid4

from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from tests.test_chat import (
    FLATMATE,
    NEED_LOCK,
    OWNER,
    MemoryChat,
    chat_service,
    events,
    only_turn,
    registry,  # noqa: F401  (a fixture)
)
from yeti import voice
from yeti.models import FAST, PRIVATE

LONG = (
    "First, check the pressure. Second, check the tread. Third, check the spare tyre. "
    "Fourth, check the jack. Fifth, check the wheel nut key before you leave the house today."
)


def test_what_fits_is_two_short_sentences_with_no_list_markdown_or_link():
    assert voice.fits("It's 14 degrees and dry. Take a light jacket.")
    assert voice.fits("Done, the lights are on. (demo data)")
    assert not voice.fits("One. Two. Three.")
    assert not voice.fits(LONG)
    assert not voice.fits("- one\n- two")
    assert not voice.fits("See **this**.")
    assert not voice.fits("Go to https://example.test now.")
    assert not voice.fits("   ")


class Brief:
    """A model that answers a chat turn with `answer` and a voice summary with `summary`."""

    def __init__(self, answer: str, summary: str | Exception):
        self.answer, self.summary, self.roles, self.summarised = answer, summary, [], []

    def model(self, role):
        self.roles.append(role)

        def reply(messages, info) -> str:
            prompt = str(messages)
            if "A reply was too long to say out loud" in prompt:
                self.summarised.append(role)
                if isinstance(self.summary, Exception):
                    raise self.summary
                return self.summary
            return self.answer

        async def stream(messages, info):
            yield reply(messages, info)

        def call(messages, info):
            return ModelResponse(parts=[TextPart(reply(messages, info))])

        return FunctionModel(call, stream_function=stream)


async def say(service, reg, message="hi", user=OWNER, channel="voice", **kw):
    cid = await service.open_conversation(user, None, channel)
    chunks = service.stream(user, cid, channel, message, registry=reg, home=None, email=None, **kw)
    return events("".join([c async for c in chunks]))


def full_and_spoken(evs):
    full = "".join(e["text"] for name, e in evs if name == "text")
    return full, evs[-1][1]["spoken"]


async def test_a_short_reply_is_said_as_it_is(registry):  # noqa: F811
    models = Brief("It's 14 degrees and dry.", "never asked")
    evs = await say(chat_service(models), registry)
    assert full_and_spoken(evs) == ("It's 14 degrees and dry.", "It's 14 degrees and dry.")
    assert models.summarised == []


async def test_a_long_reply_is_summarised_and_the_app_gets_every_word(registry):  # noqa: F811
    models = Brief(LONG, "Check the tyres and the spare. The rest is in the app.")
    evs = await say(chat_service(models), registry)
    full, spoken = full_and_spoken(evs)
    assert full == LONG  # nothing cut off
    assert spoken == "Check the tyres and the spare. The rest is in the app."
    assert voice.fits(spoken)


async def test_a_one_sentence_summary_says_where_the_details_are(registry):  # noqa: F811
    models = Brief(LONG, "Check the tyres and the spare.")
    _, spoken = full_and_spoken(await say(chat_service(models), registry))
    assert spoken == f"Check the tyres and the spare. {voice.IN_THE_APP}"


async def test_a_bad_or_failed_summary_is_the_fixed_line_never_a_cut_reply(registry):  # noqa: F811
    for summary in (LONG, "", RuntimeError("down")):
        service = chat_service(Brief(LONG, summary))
        full, spoken = full_and_spoken(await say(service, registry))
        assert (full, spoken) == (LONG, voice.IN_THE_APP)


async def test_a_private_turn_is_summarised_on_yeti_private_and_nowhere_else(registry):  # noqa: F811
    models = Brief(LONG, "Your numbers look steady. The rest is in the app.")
    evs = await say(chat_service(models), registry, private=True)
    assert voice.fits(full_and_spoken(evs)[1])
    assert models.summarised == [PRIVATE]
    assert set(models.roles) == {PRIVATE}


async def test_a_public_turn_is_summarised_on_the_role_that_answered(registry):  # noqa: F811
    models = Brief(LONG, "Check the tyres. The rest is in the app.")
    await say(chat_service(models), registry)
    assert models.summarised == [FAST]


async def test_the_app_and_the_web_get_no_spoken_summary(registry):  # noqa: F811
    models = Brief(LONG, "never asked")
    evs = await say(chat_service(models), registry, channel="web")
    assert evs[-1][1]["spoken"] is None and models.summarised == []
    assert full_and_spoken(evs)[0] == LONG


async def test_a_waiting_approval_and_an_expired_one_are_spoken_short_and_whole_in_the_app(
    registry,  # noqa: F811
):
    service = chat_service(Brief("Hello.", "never asked"))
    approvals = service.gate.approvals
    stuck = await approvals.request(OWNER, OWNER, "own", uuid4(), NEED_LOCK)
    await service.access.claim(stuck.id, "approved", OWNER.id, None, approvals.now())
    await approvals.sweep()
    evs = await say(service, registry)
    full, spoken = full_and_spoken(evs)
    said = " ".join(d["text"] for name, d in evs if name == "notice")
    assert "That didn't run; ask again if you still want it." in said and full == "Hello."
    assert voice.fits(spoken)
    assert spoken == f"{voice.NOTICE_SHORT} Hello."
    assert "That didn't run" not in spoken  # the long text is for the app


async def test_nothing_is_stored_cut_off(registry):  # noqa: F811
    service = chat_service(Brief(LONG, "Check the tyres. The rest is in the app."), MemoryChat())
    await say(service, registry, user=FLATMATE)
    assert only_turn(service)["reply_text"] == LONG
