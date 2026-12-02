"""Embeddings through the gateway role `yeti-embed`. Search never fails because this does:
`embed` returns None when the role is unavailable, and callers fall back to keyword search."""

import hashlib
import logging
import math
import re
from typing import Protocol

from openai import AsyncOpenAI

log = logging.getLogger(__name__)

EMBED_ROLE = "yeti-embed"
DIMENSIONS = 1024  # Qwen3-Embedding-0.6B, the Data model's vector(1024)
BATCH = 32


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]] | None: ...


def to_vector(values: list[float]) -> str:
    """pgvector's text form, so no extra driver codec is needed."""
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


class GatewayEmbedder:
    def __init__(self, base_url: str, api_key: str):
        self._client = AsyncOpenAI(
            base_url=f"{base_url.rstrip('/')}/v1", api_key=api_key, timeout=30, max_retries=0
        )
        self._warned = False

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return []
        try:
            out: list[list[float]] = []
            for i in range(0, len(texts), BATCH):
                reply = await self._client.embeddings.create(
                    model=EMBED_ROLE, input=texts[i : i + BATCH]
                )
                out += [d.embedding for d in reply.data]
        except Exception as exc:  # boundary: any gateway failure means "no embeddings right now"
            if not self._warned:
                log.warning("yeti-embed down, search is keyword only: %s", type(exc).__name__)
                self._warned = True
            return None
        if any(len(v) != DIMENSIONS for v in out):
            log.warning("yeti-embed returned the wrong size, search is keyword only")
            return None
        self._warned = False
        return out


class FakeEmbedder:
    """For tests: words hashed into buckets, so texts sharing words are close. No network."""

    def __init__(self, *, down: bool = False):
        self.down = down

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        if self.down:
            return None
        return [self._one(t) for t in texts]

    @staticmethod
    def _one(text: str) -> list[float]:
        v = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]


class LateEmbedder:
    """Stands in until the gateway credential is known. Until then, and whenever it is not set,
    nothing is embedded and search is keyword only."""

    def __init__(self):
        self.inner: Embedder | None = None

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return await self.inner.embed(texts) if self.inner else None
