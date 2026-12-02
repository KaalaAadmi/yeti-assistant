"""Chunking and rank merging, shared by the vault index and household notes."""

import re
from collections import defaultdict
from collections.abc import Hashable, Sequence

CHUNK_CHARS = 800
RRF_K = 60  # the usual constant for reciprocal rank fusion
# Nearest-neighbour search always returns something. Past this cosine distance it is noise, and
# noise would pull an unrelated private note into a turn. ponytail: a guess, tune with real notes.
MAX_DISTANCE = 0.7


def chunk_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Paragraphs packed up to `limit` characters. A longer paragraph is cut at sentence ends,
    then at the limit, so no chunk is ever larger than the embedder is good at."""
    parts: list[str] = []
    for para in re.split(r"\n\s*\n", text.strip()):
        para = para.strip()
        while len(para) > limit:
            cut = max(para.rfind(". ", 0, limit), para.rfind("\n", 0, limit))
            cut = cut + 1 if cut > limit // 2 else limit
            parts.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            parts.append(para)
    chunks: list[str] = []
    for part in parts:
        if chunks and len(chunks[-1]) + len(part) + 2 <= limit:
            chunks[-1] += "\n\n" + part
        else:
            chunks.append(part)
    return chunks


def merge_ranks(*ranked: Sequence[Hashable], limit: int = 8) -> list[Hashable]:
    """Reciprocal rank fusion: each list is best-first, and an id high in several lists wins."""
    score: dict[Hashable, float] = defaultdict(float)
    for ids in ranked:
        for rank, key in enumerate(ids):
            score[key] += 1.0 / (RRF_K + rank + 1)
    return sorted(score, key=lambda k: -score[k])[:limit]


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))
