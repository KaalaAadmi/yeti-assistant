import json
from contextlib import asynccontextmanager

import httpx2
import pytest

from yeti_discord.client import CoreClient, Event
from yeti_discord.handler import (
    CORE_DOWN,
    DM_FAILED,
    WAITING,
    DmClosed,
    Handler,
    pieces,
)
from yeti_discord.rules import Config, Incoming, Rules

OK, GUILD = "c-ok", "g1"
SECRET = "the private answer"


def sse(*events):
    return "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events)


def done(**kw):
    return (
        "done",
        {"conversation_id": "conv-1", "data_class": "public", "status": "ok", **kw},
    )


class FakeCore:
    """Stands in for CoreClient. Every call is recorded."""

    def __init__(self, events=(), triage=True, boom=False):
        self.events, self.triage_says, self.boom = list(events), triage, boom
        self.calls: list[tuple] = []

    async def linked(self, user_id):
        self.calls.append(("linked", user_id))
        return False

    async def triage(self, user_id, message):
        self.calls.append(("triage", user_id, message))
        return self.triage_says

    async def chat(self, user_id, message, conversation_id=None):
        self.calls.append(("chat", user_id, message, conversation_id))
        if self.boom:
            raise httpx2.ConnectError("down")
        for name, data in self.events:
            yield Event(name, data)


class FakeSender:
    def __init__(self, dm_closed=False):
        self.said, self.dms, self.left, self.dm_closed = [], [], False, dm_closed

    async def reply(self, text):
        self.said.append(text)

    async def dm(self, text):
        if self.dm_closed:
            raise DmClosed
        self.dms.append(text)

    async def leave_guild(self):
        self.left = True

    @asynccontextmanager
    async def typing(self):
        yield


def handler(core, always=()):
    config = Config(GUILD, "owner", frozenset({OK, *always}), frozenset(always), True)
    rules = Rules(config, core.linked, lambda: 0.0)
    return Handler(rules, core)


def msg(text="turn on the living room lights", **kw):
    base = {
        "author_id": "u1",
        "author_is_bot": False,
        "text": text,
        "guild_id": GUILD,
        "channel_id": OK,
        "mentioned": True,
    }
    return Incoming(**{**base, **kw})


# --- the client ---------------------------------------------------------------------------


async def test_the_client_sends_the_service_token_and_the_user_and_reads_the_stream():
    seen = {}

    def respond(request: httpx2.Request) -> httpx2.Response:
        seen["auth"] = request.headers["authorization"]
        seen["user"] = request.headers["x-discord-user-id"]
        body = sse(("text", {"text": "Hi "}), ("text", {"text": "there"}), done())
        return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})

    http = httpx2.AsyncClient(base_url="http://core", transport=httpx2.MockTransport(respond))
    events = [e async for e in CoreClient("http://core", "tok", http).chat("42", "hello")]
    assert seen == {"auth": "Bearer tok", "user": "42"}
    assert [e.name for e in events] == ["text", "text", "done"]
    assert events[0].data == {"text": "Hi "}


# --- the handler --------------------------------------------------------------------------


async def test_a_dropped_message_makes_no_call_to_core_and_says_nothing():
    core, send = FakeCore([("text", {"text": "x"}), done()]), FakeSender()
    h = handler(core)
    await h.handle(msg(channel_id="c-nope"), send)
    await h.handle(msg(author_is_bot=True), send)
    await h.handle(msg(guild_id=None, author_id="stranger", channel_id="dm"), send)
    assert core.calls == [("linked", "stranger")]  # only the DM check, nothing about the text
    assert send.said == [] and send.dms == []


async def test_another_guild_is_left_and_core_hears_nothing():
    core, send = FakeCore(), FakeSender()
    await handler(core).handle(msg(guild_id="g2"), send)
    assert send.left and core.calls == [] and send.said == []


async def test_an_answer_is_posted_and_the_conversation_carries_on():
    core = FakeCore([("text", {"text": "Done, "}), ("text", {"text": "lights on."}), done()])
    send, h = FakeSender(), handler(core)
    await h.handle(msg(), send)
    await h.handle(msg("and the lamp"), send)
    assert send.said == ["Done, lights on.", "Done, lights on."]
    assert core.calls[0] == ("chat", "u1", "turn on the living room lights", None)
    assert core.calls[1][3] == "conv-1"


async def test_an_always_answer_channel_skips_triage():
    core = FakeCore([("text", {"text": "ok"}), done()])
    await handler(core, always=("c-always",)).handle(
        msg("anything", channel_id="c-always", mentioned=False), FakeSender()
    )
    assert [c[0] for c in core.calls] == ["chat"]


async def test_triage_no_means_silence_and_triage_yes_speaks_once_per_thread():
    quiet = FakeCore(triage=False)
    send = FakeSender()
    chatter = msg("anyone know when the next bus is?", mentioned=False, thread_id="t1")
    await handler(quiet).handle(chatter, send)
    assert [c[0] for c in quiet.calls] == ["triage"] and send.said == []

    core = FakeCore([("text", {"text": "The 46A is due."}), done()])
    h = handler(core)
    await h.handle(chatter, send)
    await h.handle(chatter, send)
    assert [c[0] for c in core.calls] == ["triage", "chat"]
    assert send.said == ["The 46A is due."]


async def test_a_private_answer_goes_by_dm_only():
    core = FakeCore([("text", {"text": SECRET}), done(data_class="private")])
    send = FakeSender()
    await handler(core).handle(msg(), send)
    assert send.dms == [SECRET] and send.said == []


async def test_a_closed_dm_is_explained_in_the_channel_without_the_answer():
    core = FakeCore([("text", {"text": SECRET}), done(data_class="private")])
    send = FakeSender(dm_closed=True)
    await handler(core).handle(msg(), send)
    assert send.said == [DM_FAILED] and SECRET not in DM_FAILED and send.dms == []


async def test_a_private_answer_in_a_dm_is_just_the_reply():
    core = FakeCore([("text", {"text": SECRET}), done(data_class="private")])
    send = FakeSender()
    await handler(core).handle(msg(guild_id=None, channel_id="dm", author_id="owner"), send)
    assert send.said == [SECRET] and send.dms == []


async def test_awaiting_approval_shows_waiting_and_never_approves():
    core = FakeCore([("text", {"text": "Needs approval."}), done(status="awaiting_approval")])
    send = FakeSender()
    await handler(core).handle(msg("send the email"), send)
    assert send.said[0].startswith(WAITING)
    assert all(c[0] != "approve" for c in core.calls)


async def test_a_core_error_event_shows_its_message_without_a_trace():
    core = FakeCore([("error", {"message": "Sorry, I couldn't do that."})])
    send = FakeSender()
    await handler(core).handle(msg(), send)
    assert send.said == ["Sorry, I couldn't do that."]


async def test_core_down_gets_one_short_reply_when_asked_and_silence_when_not():
    send = FakeSender()
    await handler(FakeCore(boom=True)).handle(msg(), send)
    assert send.said == [CORE_DOWN]

    quiet = FakeSender()
    await handler(FakeCore(boom=True)).handle(
        msg("anyone know when the next bus is?", mentioned=False), quiet
    )
    assert quiet.said == []


async def test_not_now_yeti_mutes_with_a_short_reply_and_no_core_call():
    core, send = FakeCore(), FakeSender()
    await handler(core).handle(msg("Not now, YETI", mentioned=False), send)
    assert len(send.said) == 1 and core.calls == []


@pytest.mark.parametrize("text", ["a" * 4500, ("line " * 30 + "\n") * 40])
def test_long_text_is_split_under_discords_limit(text):
    parts = pieces(text)
    assert len(parts) > 1 and all(len(p) <= 2000 for p in parts)
