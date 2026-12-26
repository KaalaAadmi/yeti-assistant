"""Models, only ever through the LiteLLM gateway and only by role name.

Core never names a provider or a model. Switching Groq for a local model is a gateway config change.
"""

import logging

import httpx2
from openai import AsyncOpenAI, omit
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

log = logging.getLogger(__name__)

FAST, DEEP, PRIVATE = "yeti-fast", "yeti-deep", "yeti-private"
CODER, WRITER, VISION = "yeti-coder", "yeti-writer", "yeti-vision"
# Speech. Local models only, like `yeti-private`: the gateway config must give them no fallback.
STT, TTS = "yeti-stt", "yeti-tts"
# Seconds a role may take. Settings override these. Thinking roles need minutes, not seconds.
DEFAULT_TIMEOUTS = {
    FAST: 30,
    PRIVATE: 30,
    DEEP: 300,
    CODER: 300,
    WRITER: 300,
    VISION: 120,
    STT: 60,
    TTS: 60,
}
FALLBACK_TIMEOUT = 30

APOLOGY = "Sorry, I couldn't get an answer just now. Please try again in a moment."
CANT_DO_THAT = (
    "I can't do that one right now. It involves private details "
    "and I'm not set up to handle those here."
)


def role_for(wanted: str, *, private: bool) -> str:
    """Once private data is in a turn, the rest of the turn is `yeti-private`. No exceptions."""
    return PRIVATE if private else wanted


def failure_reply(role: str, exc: Exception) -> str:
    """What the person sees. The cause goes to the log, never to chat. A private turn that fails
    is not retried on another role: it gets "can't do that" and stops."""
    log.warning("Model call failed on %s: %s", role, type(exc).__name__, exc_info=exc)
    return CANT_DO_THAT if role == PRIVATE else APOLOGY


LIST_TIMEOUT = 5  # a hung gateway must not hang the mic button


class Gateway:
    """Sends the role name and the prompt, nothing else: no thinking flag, no max_tokens.
    LiteLLM decides how each role thinks and how long it may write."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeouts: dict[str, float] | None = None,
        http_client: httpx2.AsyncClient | None = None,
        voice: str = "",
    ):
        self._voice = voice
        self._timeouts = {**DEFAULT_TIMEOUTS, **(timeouts or {})}
        # max_retries=0: one attempt per role. A retry elsewhere would break the private rule.
        client = AsyncOpenAI(
            base_url=f"{base_url.rstrip('/')}/v1",
            api_key=api_key,
            timeout=FALLBACK_TIMEOUT,
            max_retries=0,
            http_client=http_client,
        )
        self._client = client
        self._provider = OpenAIProvider(openai_client=client)

    def timeout_for(self, role: str) -> float:
        return self._timeouts.get(role, FALLBACK_TIMEOUT)

    async def served(self) -> set[str]:
        """The roles the gateway lists. Raises when it can't be asked."""
        listed = await self._client.models.list(timeout=LIST_TIMEOUT)
        return {model.id for model in listed.data}

    async def mapped(self, role: str) -> bool:
        """Does the gateway serve this role? Asked before any audio or speech text is sent."""
        try:
            return role in await self.served()
        except Exception as exc:  # boundary: an unreachable gateway serves nothing
            log.warning("Could not list the gateway's models: %s", type(exc).__name__)
            return False

    async def transcribe(self, audio: bytes, name: str, content_type: str) -> str:
        got = await self._client.audio.transcriptions.create(
            model=STT, file=(name, audio, content_type), timeout=self.timeout_for(STT)
        )
        return got.text.strip()

    async def speak(self, text: str) -> bytes:
        # with no voice named, none is sent and LiteLLM's mapping decides
        got = await self._client.audio.speech.create(
            model=TTS, voice=self._voice or omit, input=text, timeout=self.timeout_for(TTS)
        )
        return got.content

    def model(self, role: str) -> OpenAIChatModel:
        return OpenAIChatModel(
            role, provider=self._provider, settings=ModelSettings(timeout=self.timeout_for(role))
        )

    async def ask(
        self, prompt: str, *, wanted: str = FAST, private: bool = False
    ) -> tuple[str, str]:
        """One plain question. Returns (reply, role used). Never raises for a model failure."""
        role = role_for(wanted, private=private)
        try:
            result = await Agent(self.model(role)).run(prompt)
        except Exception as exc:  # boundary: any model failure becomes a short reply, not a trace
            return failure_reply(role, exc), role
        return result.output, role
