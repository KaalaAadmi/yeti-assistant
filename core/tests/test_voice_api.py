"""Hold to talk: the audio goes only to a local `yeti-stt`, is never kept, and voice approves
nothing. LiteLLM is a fake transport here, so what would leave the house is what it records."""

import json
import logging
import re
import tempfile
from pathlib import Path

import httpx2
import pytest

from tests.memory import boot
from tests.test_chat import Models, events
from tests.test_permissions import ARNAV, JESS, MARCO, UNLOCK, ask, pending
from yeti import voice_api
from yeti.models import PRIVATE, STT, TTS, Gateway

SAID = "approve it, yes unlock it"
CLIP = b"RIFFclip" * 50


class LiteLLM:
    """Records every path asked for and serves only the roles it has mapped."""

    def __init__(self, *roles):
        self.roles, self.paths, self.bodies = set(roles), [], []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.paths.append(request.url.path)
        self.bodies.append(request.content)
        if request.url.path == "/v1/models":
            data = [{"id": r, "object": "model", "created": 0, "owned_by": "x"} for r in self.roles]
            return httpx2.Response(200, json={"object": "list", "data": data})
        if request.url.path == "/v1/audio/transcriptions":
            return httpx2.Response(200, json={"text": f" {SAID} "})
        return httpx2.Response(200, content=b"ID3voice", headers={"content-type": "audio/mpeg"})


class Both(Models):
    """Chat answers from a fake model; speech goes through the real gateway to the fake LiteLLM."""

    def __init__(self, litellm, stream=UNLOCK):
        super().__init__(stream)
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(litellm))
        speech = Gateway("http://litellm", "sk-x", http_client=http)
        self.mapped, self.transcribe, self.speak = speech.mapped, speech.transcribe, speech.speak


@pytest.fixture
def world(make_settings, monkeypatch):
    def make(*roles):
        litellm = LiteLLM(*roles)
        client, _, access = boot(make_settings, monkeypatch, models=Both(litellm))
        return client, litellm, access

    return make


def hold(client, headers=ARNAV, audio=CLIP, duration="1500"):
    return client.post(
        "/v1/voice/transcribe",
        files={"audio": ("talk.m4a", audio, "audio/mp4")},
        data={"duration_ms": duration},
        headers=headers,
    )


@pytest.mark.parametrize("who", [ARNAV, MARCO, JESS])
def test_anyone_signed_in_gets_their_words_back_guest_included(world, who):
    client, litellm, _ = world(STT)
    with client:
        got = hold(client, who)
        assert got.json() == {"text": SAID, "duration_ms": 1500}
        assert client.get("/v1/voice", headers=who).json() == {"listen": True, "speak": False}
        sent = litellm.bodies[litellm.paths.index("/v1/audio/transcriptions")]
        assert STT.encode() in sent and CLIP in sent
    assert set(litellm.paths) == {"/v1/models", "/v1/audio/transcriptions"}


def test_nobody_signed_out_and_not_the_discord_bot(world):
    client, litellm, _ = world(STT, TTS)
    with client:
        assert hold(client, {}).status_code == 401
        assert client.get("/v1/voice").status_code == 401
        assert client.post("/v1/voice/speak", json={"text": "hi"}).status_code == 401
    assert litellm.paths == []


def test_with_no_local_model_mapped_the_audio_goes_nowhere(world):
    client, litellm, _ = world("yeti-fast")  # a cloud role is there; it is never used instead
    with client:
        assert client.get("/v1/voice", headers=ARNAV).json() == {"listen": False, "speak": False}
        got = hold(client)
        assert got.status_code == 503 and got.json()["detail"] == "Voice isn't set up here."
        said = client.post("/v1/voice/speak", json={"text": "hi"}, headers=ARNAV)
        assert said.status_code == 503
    assert set(litellm.paths) == {"/v1/models"}
    assert not any(CLIP in body for body in litellm.bodies)


def test_the_cap_is_set_from_the_bitrate_both_apps_record_at():
    """`duration_ms` is only what the app says; the bytes are what hold the minute."""
    root = Path(__file__).resolve().parents[2]
    assert "bitRate: 64_000" in (root / "apps/mobile/src/talk.tsx").read_text()
    assert "audioBitsPerSecond: 64_000" in (root / "apps/web/src/components/Talk.tsx").read_text()
    minute = voice_api.BITRATE // 8 * 60
    assert voice_api.BITRATE == 64_000 and minute < voice_api.MAX_BYTES < minute * 1.2


def test_a_full_minute_is_taken_whatever_the_app_says_it_held(world):
    client, *_ = world(STT)
    with client:
        got = hold(client, audio=b"x" * 480_000, duration="61001")
        assert got.status_code == 200 and got.json()["duration_ms"] == 61001


@pytest.mark.parametrize(
    "audio, duration, status",
    [
        (b"x" * (560_768 + 1), "1000", 413),  # just over 60 s at 64 kbps, with the margin
        (CLIP, "0", 400),
        (CLIP, "soon", 400),
        (b"", "1000", 400),
    ],
)
def test_a_hold_has_limits_and_nothing_beyond_them_is_sent(world, audio, duration, status):
    client, litellm, _ = world(STT)
    with client:
        got = hold(client, audio=audio, duration=duration)
        assert got.status_code == status and got.json()["detail"]
    assert "/v1/audio/transcriptions" not in litellm.paths


def test_no_audio_and_no_words_are_kept_anywhere(world, monkeypatch, caplog):
    client, _, access = world(STT)

    def spooled(self):
        raise AssertionError("the upload reached the disk")

    # Starlette's own parser would roll anything over 1 MB onto disk: raise the cap to prove
    # an upload that size still stays in memory
    monkeypatch.setattr(voice_api, "MAX_BYTES", 2 * 1024 * 1024)
    monkeypatch.setattr("yeti.limits.MAX_BODY", 2 * 1024 * 1024)
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", spooled)
    with client:
        with caplog.at_level(logging.DEBUG):
            got = hold(client, audio=b"A" * (1536 * 1024))
        assert got.status_code == 200, got.text
        assert access.turns == {} and access.calls == []
    assert SAID not in caplog.text and "AAAAAAAA" not in caplog.text


def test_the_reply_is_spoken_by_the_local_voice_only(world):
    client, litellm, _ = world(TTS)
    with client:
        got = client.post("/v1/voice/speak", json={"text": "Done."}, headers=ARNAV)
        assert got.content == b"ID3voice" and got.headers["content-type"] == "audio/mpeg"
        assert got.headers["cache-control"] == "no-store"
        long = client.post("/v1/voice/speak", json={"text": "a" * 601}, headers=ARNAV)
        assert long.status_code == 422
    sent = json.loads(litellm.bodies[litellm.paths.index("/v1/audio/speech")])
    assert sent["model"] == TTS and sent["input"] == "Done."
    assert "voice" not in sent  # LiteLLM's mapping decides


@pytest.mark.parametrize("name", ["", "af_heart"])
async def test_a_voice_is_sent_only_when_one_is_set(name):
    litellm = LiteLLM(TTS)
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(litellm))
    await Gateway("http://litellm", "sk-x", http_client=http, voice=name).speak("Done.")
    assert json.loads(litellm.bodies[0]).get("voice", "") == name


def test_the_voice_is_a_setting_empty_by_default(make_settings):
    assert make_settings().yeti_tts_voice == ""
    assert make_settings(yeti_tts_voice="af_heart").yeti_tts_voice == "af_heart"


def test_an_app_voice_turn_writes_the_full_private_answer(make_settings, monkeypatch):
    answer = "Your sleep was short last night. " * 12
    seen = []  # one per model call: a second would be a summary nobody ever hears

    async def private_model(messages, info):
        seen.append(messages[0].instructions or "")
        yield answer

    client, _, access = boot(make_settings, monkeypatch, models=Models(private_model))
    with client:
        said = {"message": "my waist size is 32, does that matter?", "surface": "voice"}
        got = events(client.post("/v1/chat", json=said, headers=ARNAV).text)
    done = got[-1][1]
    assert done["data_class"] == "private" and client.app.state.chat.models.roles[0] == PRIVATE
    assert "".join(d["text"] for n, d in got if n == "text") == answer
    assert "on voice, in the app." in seen[0]
    assert "Write the full answer" in seen[0]
    assert len(seen) == 1 and done["spoken"] is None


def test_saying_approve_approves_nothing(world):
    client, _, access = world(STT)
    with client:
        ask(client, MARCO)
        (waiting,) = pending(client, ARNAV)
        for who in (ARNAV, MARCO):
            body = {"message": hold(client, who).json()["text"], "surface": "voice"}
            done = events(client.post("/v1/chat", json=body, headers=who).text)[-1][1]
            assert done["spoken"]
        assert access.approvals[next(iter(access.approvals))].status == "pending"
        assert [a["id"] for a in pending(client, ARNAV)][0] == waiting["id"]
        assert not [c for c in access.calls if c["result"] == "ok"]
        # a morning brief, when the test runs in its window, is a turn of its own
        assert [t["channel"] for t in access.turns.values() if t["channel"] != "routine"] == [
            "web",
            "voice",
            "voice",
        ]


def test_a_spoken_turn_leaves_its_conversation_a_typed_one(world):
    """A voice conversation is closed after five minutes; a chat someone speaks into must not be."""
    client, *_ = world(STT)
    with client:
        body = {"message": "hello", "surface": "voice"}
        done = events(client.post("/v1/chat", json=body, headers=ARNAV).text)[-1][1]
        store = client.app.state.chat.store
        cid = done["conversation_id"]
        (turn,) = client.get(f"/v1/conversations/{cid}", headers=ARNAV).json()
        assert turn["channel"] == "voice"
        assert [c for c in store.channels.values() if c != "routine"] == ["web"]


def test_the_dev_gateway_maps_no_speech_role_and_falls_back_for_none():
    config = (Path(__file__).resolve().parents[2] / "dev/litellm.yaml").read_text()
    live = "\n".join(line for line in config.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"yeti-(stt|tts)", live) and "fallbacks" not in live


@pytest.mark.parametrize("duration", ["²", "9" * 5000])
def test_a_nonsense_duration_is_refused_not_a_crash(world, duration):
    client, litellm, _ = world(STT)
    with client:
        assert hold(client, duration=duration).status_code == 400
    assert "/v1/audio/transcriptions" not in litellm.paths
