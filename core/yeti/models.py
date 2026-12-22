"""Models, only ever through the LiteLLM gateway and only by role name.

Core never names a provider or a model. Switching Groq for a local model is a gateway config change.
"""

import logging

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import Agent, BinaryContent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

log = logging.getLogger(__name__)

FAST, DEEP, PRIVATE = "yeti-fast", "yeti-deep", "yeti-private"
CODER, WRITER, VISION = "yeti-coder", "yeti-writer", "yeti-vision"
# The only roles that never fall back to a cloud model, so the only ones a photo may go to.
# `yeti-vision` can fall back (and is Gemini in development), so it is not one.
LOCAL_ROLES = frozenset({PRIVATE})
# Seconds a role may take. Settings override these. Thinking roles need minutes, not seconds.
DEFAULT_TIMEOUTS = {
    FAST: 30,
    PRIVATE: 30,
    DEEP: 300,
    CODER: 300,
    WRITER: 300,
    VISION: 120,
}
FALLBACK_TIMEOUT = 30

APOLOGY = "Sorry, I couldn't get an answer just now. Please try again in a moment."
CANT_DO_THAT = (
    "I can't do that one right now. It involves private details "
    "and I'm not set up to handle those here."
)


class CloudImage(Exception):
    """A photo was about to go to a role that may answer from the cloud."""


def role_for(wanted: str, *, private: bool) -> str:
    """Once private data is in a turn, the rest of the turn is `yeti-private`. No exceptions."""
    return PRIVATE if private else wanted


def failure_reply(role: str, exc: Exception) -> str:
    """What the person sees. The cause goes to the log, never to chat. A private turn that fails
    is not retried on another role: it gets "can't do that" and stops."""
    log.warning("Model call failed on %s: %s", role, type(exc).__name__, exc_info=exc)
    return CANT_DO_THAT if role == PRIVATE else APOLOGY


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
    ):
        self._timeouts = {**DEFAULT_TIMEOUTS, **(timeouts or {})}
        # max_retries=0: one attempt per role. A retry elsewhere would break the private rule.
        client = AsyncOpenAI(
            base_url=f"{base_url.rstrip('/')}/v1",
            api_key=api_key,
            timeout=FALLBACK_TIMEOUT,
            max_retries=0,
            http_client=http_client,
        )
        self._provider = OpenAIProvider(openai_client=client)

    def timeout_for(self, role: str) -> float:
        return self._timeouts.get(role, FALLBACK_TIMEOUT)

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

    async def look(self, prompt: str, image: bytes, media_type: str, *, role: str = PRIVATE) -> str:
        """One question about one photo, on a local role. Raises rather than answering with an
        apology, so a failure can never be stored as if the model had said it."""
        if role not in LOCAL_ROLES:
            raise CloudImage(f"{role} may answer from the cloud")
        photo = BinaryContent(data=image, media_type=media_type)
        result = await Agent(self.model(role)).run([prompt, photo])
        return result.output
