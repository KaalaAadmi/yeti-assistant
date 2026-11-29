import pytest

from yeti_discord.rules import HOUR, TRIAGE_PER_HOUR, Config, Incoming, Rules, Verdict

GUILD, OTHER_GUILD = "g1", "g2"
OK, ALWAYS, NOPE = "c-ok", "c-always", "c-nope"
OWNER, LINKED, STRANGER = "owner", "linked", "stranger"
CHATTER = "anyone know when the next bus is?"


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def make(allow_dms=True):
    clock = Clock()
    calls = []

    async def is_linked(user_id):
        calls.append(user_id)
        return user_id == LINKED

    config = Config(GUILD, OWNER, frozenset({OK, ALWAYS}), frozenset({ALWAYS}), allow_dms)
    return Rules(config, is_linked, clock), clock, calls


def msg(text=CHATTER, **kw):
    base = {
        "author_id": "u",
        "author_is_bot": False,
        "text": text,
        "guild_id": GUILD,
        "channel_id": OK,
    }
    return Incoming(**{**base, **kw})


async def test_a_channel_off_the_list_is_ignored_even_when_mentioned():
    rules, _, _ = make()
    assert await rules.decide(msg(channel_id=NOPE, mentioned=True)) is Verdict.IGNORE


async def test_a_thread_is_judged_by_its_parent_channel():
    rules, _, _ = make()
    assert (
        await rules.decide(msg(channel_id=NOPE, thread_id="t1", mentioned=True)) is Verdict.IGNORE
    )
    assert await rules.decide(msg(channel_id=OK, thread_id="t1", mentioned=True)) is Verdict.ANSWER


async def test_another_guild_is_left_not_answered():
    rules, _, _ = make()
    assert await rules.decide(msg(guild_id=OTHER_GUILD, mentioned=True)) is Verdict.LEAVE_GUILD


async def test_bots_are_ignored_everywhere():
    rules, _, calls = make()
    assert await rules.decide(msg(author_is_bot=True, mentioned=True)) is Verdict.IGNORE
    assert (
        await rules.decide(msg(author_is_bot=True, guild_id=None, author_id=OWNER))
        is Verdict.IGNORE
    )
    assert calls == []


async def test_always_answer_channels_answer_without_triage():
    rules, _, _ = make()
    assert await rules.decide(msg("lol", channel_id=ALWAYS)) is Verdict.ANSWER
    assert not rules.triage_calls


@pytest.mark.parametrize("kw", [{"mentioned": True}, {"replied_to_bot": True}])
async def test_mention_or_reply_answers_without_triage(kw):
    rules, _, _ = make()
    assert await rules.decide(msg("hi", **kw)) is Verdict.ANSWER
    assert not rules.triage_calls


async def test_other_messages_go_to_triage_and_short_chatter_does_not():
    rules, _, _ = make()
    assert await rules.decide(msg("lol")) is Verdict.IGNORE
    assert not rules.triage_calls
    assert await rules.decide(msg()) is Verdict.TRIAGE


async def test_triage_is_limited_to_30_an_hour_then_resumes():
    rules, clock, _ = make()
    verdicts = [await rules.decide(msg()) for _ in range(TRIAGE_PER_HOUR + 5)]
    assert verdicts.count(Verdict.TRIAGE) == TRIAGE_PER_HOUR
    assert verdicts[-1] is Verdict.IGNORE
    clock.now += HOUR
    assert await rules.decide(msg()) is Verdict.TRIAGE


async def test_it_speaks_at_most_once_per_thread():
    rules, _, _ = make()
    assert await rules.decide(msg(thread_id="t1")) is Verdict.TRIAGE
    rules.spoke("t1")
    assert await rules.decide(msg(thread_id="t1")) is Verdict.IGNORE
    assert await rules.decide(msg(thread_id="t2")) is Verdict.TRIAGE


async def test_not_now_yeti_mutes_the_channel_for_an_hour():
    rules, clock, _ = make()
    assert await rules.decide(msg("Not now, YETI")) is Verdict.MUTE
    assert await rules.decide(msg()) is Verdict.IGNORE
    assert await rules.decide(msg("hi", channel_id=ALWAYS)) is Verdict.ANSWER  # other channel
    assert await rules.decide(msg("hi", mentioned=True)) is Verdict.ANSWER  # asked directly
    clock.now += HOUR + 1
    assert await rules.decide(msg()) is Verdict.TRIAGE


async def test_the_shushing_reaction_mutes_only_allowed_channels():
    rules, _, _ = make()
    rules.mute(NOPE)
    assert NOPE not in rules.muted_until
    rules.mute(OK)
    assert await rules.decide(msg()) is Verdict.IGNORE


async def test_muted_always_answer_channel_only_answers_when_addressed():
    rules, _, _ = make()
    rules.mute(ALWAYS)
    assert await rules.decide(msg("hello there you", channel_id=ALWAYS)) is Verdict.IGNORE
    assert await rules.decide(msg("hi", channel_id=ALWAYS, mentioned=True)) is Verdict.ANSWER


async def test_dms_only_from_the_owner_or_a_linked_user():
    rules, _, _ = make()
    dm = {"guild_id": None, "channel_id": "dm"}
    assert await rules.decide(msg("hi", author_id=OWNER, **dm)) is Verdict.ANSWER
    assert await rules.decide(msg("hi", author_id=LINKED, **dm)) is Verdict.ANSWER
    assert await rules.decide(msg("hi", author_id=STRANGER, **dm)) is Verdict.IGNORE


async def test_dms_off_means_nobody_gets_in_and_core_is_not_asked():
    rules, _, calls = make(allow_dms=False)
    dm = {"guild_id": None, "channel_id": "dm"}
    assert await rules.decide(msg("hi", author_id=OWNER, **dm)) is Verdict.IGNORE
    assert await rules.decide(msg("hi", author_id=LINKED, **dm)) is Verdict.IGNORE
    assert calls == []
