"""Vendor-Independent AI Provider Interfaces & Typed Contracts (Section 4.5 & ADR-004)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


class AIProviderError(Exception):
    """Normalized provider failure raised when both primary and fallback fail."""

    def __init__(self, provider: str, message: str, retriable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retriable = retriable


@dataclass(frozen=True)
class EmbeddingBatchResult:
    vectors: list[list[float]]
    model_id: str
    dimensions: int


@dataclass(frozen=True)
class LLMGenerationResult:
    output_text: str
    model_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    used_fallback: bool = False
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CalibratedChoiceResult:
    choice: str
    confidence: float
    probabilities: dict[str, float]
    model_id: str


@dataclass(frozen=True)
class CalibratedYesNoResult:
    probability_yes: float
    confidence: float
    model_id: str


class EmbeddingProvider(Protocol):
    async def embed_documents(self, texts: list[str]) -> EmbeddingBatchResult: ...
    async def embed_query(self, text: str) -> list[float]: ...


class LLMProvider(Protocol):
    async def generate(
        self,
        *,
        prompt: str,
        system_instruction: str,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> LLMGenerationResult: ...

    def stream_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]: ...


class CalibratedDecisionProvider(Protocol):
    async def decide_choice(
        self,
        *,
        input_text: str,
        instructions: str,
        criteria: dict[str, str],
    ) -> CalibratedChoiceResult: ...

    async def decide_yes_no_batch(
        self,
        *,
        input_text: str,
        questions: dict[str, dict[str, Any]],
    ) -> dict[str, CalibratedYesNoResult]: ...


class RerankProvider(Protocol):
    async def rerank(self, query: str, candidates: list[str]) -> list[float]: ...
