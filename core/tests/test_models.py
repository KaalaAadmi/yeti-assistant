import json
import logging

import httpx2
import pytest

from yeti.models import (
    APOLOGY,
    CANT_DO_THAT,
    CODER,
    DEEP,
    FAST,
    LOCAL_ROLES,
    PRIVATE,
    VISION,
    WRITER,
    CloudImage,
    Gateway,
    role_for,
)

API_KEY = "sk-gateway-key-0123456789"


def chat_reply(text: str) -> dict:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 1,
        "model": "x",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


class FakeGateway:
    """Stands in for LiteLLM: records each request, refuses roles it has no model for."""

    def __init__(self, unmapped=(PRIVATE,), fail_with: Exception | None = None):
        self.unmapped, self.fail_with, self.requests, self.bodies = set(unmapped), fail_with, [], []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if self.fail_with:
            raise self.fail_with
        body = json.loads(request.content)
        self.bodies.append(body)
        self.requests.append((request.url.path, request.headers["authorization"], body["model"]))
        if body["model"] in self.unmapped:
            return httpx2.Response(400, json={"error": {"message": "unknown model"}})
        return httpx2.Response(200, json=chat_reply(f"hello from {body['model']}"))

    def gateway(self, **kwargs) -> Gateway:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(self))
        return Gateway("http://gateway.test:4000/", API_KEY, http_client=client, **kwargs)


def test_private_pins_the_role_and_nothing_else_does():
    assert role_for(FAST, private=True) == PRIVATE
    assert role_for(DEEP, private=True) == PRIVATE
    assert role_for(DEEP, private=False) == DEEP


async def test_asks_by_role_name_with_the_key():
    fake = FakeGateway()
    reply, role = await fake.gateway().ask("hi")
    assert (reply, role) == ("hello from yeti-fast", FAST)
    assert fake.requests == [("/v1/chat/completions", f"Bearer {API_KEY}", FAST)]


async def test_a_private_turn_that_fails_says_cant_do_that_and_never_tries_another_role(caplog):
    fake = FakeGateway()  # yeti-private is unmapped, as in dev/litellm.yaml
    with caplog.at_level(logging.WARNING):
        reply, role = await fake.gateway().ask("my blood test results", wanted=DEEP, private=True)
    assert (reply, role) == (CANT_DO_THAT, PRIVATE)
    assert [r[2] for r in fake.requests] == [PRIVATE]  # one attempt, no retry, no other role
    assert API_KEY not in caplog.text


async def test_a_timeout_is_a_short_apology_not_a_trace():
    fake = FakeGateway(fail_with=httpx2.ReadTimeout("took too long"))
    reply, role = await fake.gateway().ask("hi")
    assert (reply, role) == (APOLOGY, FAST)
    assert "Traceback" not in reply and "Timeout" not in reply


@pytest.mark.parametrize(
    ("role", "seconds"),
    [(FAST, 30), (PRIVATE, 30), (DEEP, 300), (CODER, 300), (WRITER, 300), (VISION, 120)],
)
def test_each_role_has_its_own_timeout(role, seconds):
    assert FakeGateway().gateway().model(role).settings["timeout"] == pytest.approx(seconds)


def test_settings_override_the_timeouts():
    gateway = FakeGateway().gateway(timeouts={DEEP: 600})
    assert gateway.model(DEEP).settings["timeout"] == 600
    assert gateway.model(FAST).settings["timeout"] == 30  # others keep their default


def test_an_unknown_role_gets_the_short_timeout():
    assert FakeGateway().gateway().model("yeti-new").settings["timeout"] == 30


@pytest.mark.parametrize("role", [FAST, DEEP, CODER, WRITER, VISION])
async def test_core_sends_no_thinking_setting_and_no_token_cap(role):
    """LiteLLM sets thinking per role and the length limit. A cap here would cut long answers."""
    fake = FakeGateway(unmapped=())
    await fake.gateway().ask("hi", wanted=role)
    (body,) = fake.bodies
    banned = {
        "reasoning_effort",
        "chat_template_kwargs",
        "extra_body",
        "thinking",
        "enable_thinking",
        "max_tokens",
        "max_completion_tokens",
    }
    assert not banned & set(body)


# --- photos (wardrobe): a local role only -------------------------------------------------

PHOTO = b"\x89PNG fake"


@pytest.mark.parametrize("role", [FAST, DEEP, CODER, WRITER, VISION, "yeti-embed", "made-up"])
async def test_a_wardrobe_image_is_refused_for_every_cloud_role(role):
    fake = FakeGateway(unmapped=())
    with pytest.raises(CloudImage):
        await fake.gateway().look("tag this", PHOTO, "image/png", role=role)
    assert fake.requests == []  # nothing left the process


async def test_an_image_goes_to_the_local_role_by_default():
    fake = FakeGateway(unmapped=())
    assert await fake.gateway().look("tag this", PHOTO, "image/png") == "hello from yeti-private"
    (body,) = fake.bodies
    assert body["model"] == PRIVATE and "image_url" in json.dumps(body["messages"])
    assert LOCAL_ROLES == {PRIVATE}  # yeti-vision may fall back to a cloud model


async def test_no_local_role_mapped_raises_and_calls_nothing_else():
    fake = FakeGateway()  # yeti-private unmapped, as in dev/litellm.yaml
    with pytest.raises(Exception, match="unknown model"):
        await fake.gateway().look("tag this", PHOTO, "image/png")
    assert [r[2] for r in fake.requests] == [PRIVATE]
