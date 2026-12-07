"""Deterministic Offline Hashing Embedding Provider (Used Only When GEMINI_API_KEY is Unset in CI/Tests)."""

from __future__ import annotations

import hashlib
import math
import re

from app.ai.interfaces import EmbeddingBatchResult, EmbeddingProvider

_WORD_RE = re.compile(r"[a-z0-9_]+")


class DeterministicHashEmbeddingProvider(EmbeddingProvider):
    """Feature-hashing L2-normalized vector generator (`768d`) for offline tests & keyless demos."""

    def __init__(self, dimensions: int = 768) -> None:
        self._dimensions = dimensions
        self._model_id = f"deterministic-hash-{dimensions}d"

    def _encode_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _WORD_RE.findall(text.lower())
        # Unigrams + bigrams for strong local semantic overlap
        features = list(tokens) + [
            f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)
        ]
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "little")
            idx = val % self._dimensions
            sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    async def embed_documents(self, texts: list[str]) -> EmbeddingBatchResult:
        return EmbeddingBatchResult(
            vectors=[self._encode_one(t) for t in texts],
            model_id=self._model_id,
            dimensions=self._dimensions,
        )

    async def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)
