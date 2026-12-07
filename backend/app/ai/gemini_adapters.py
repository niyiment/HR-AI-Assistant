"""Google Gemini API Concrete Adapters (`google-genai` >= 3.5.0).

Implements:
- `GeminiLLMProvider`: Interactions API (`v1`) with mandatory `store=False` (PIA GOV-002),
  structured JSON output (`response_format={"type": "text", "mime_type": "application/json", "schema": ...}`),
  Tenacity retries, and automatic primary (`gemini-4-hydrogen`) -> fallback (`gemini-3.5-flash-lite`) failover.
- `GeminiEmbeddingProvider`: `client.models.embed_content` (`gemini-embedding-2` / `gemini-embedding-001`)
  with configurable `output_dimensionality` (768d).
- `GeminiDecisionProvider`: `v1beta` `client.decisions.create` (`gemini-decision-1`) for 0-output-token
  calibrated classification (`choice`), claim entailment (`noul`), and candidate reranking.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import structlog
from google import genai
from google.genai import types
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from app.ai.interfaces import (
    AIProviderError,
    CalibratedChoiceResult,
    CalibratedDecisionProvider,
    CalibratedYesNoResult,
    EmbeddingBatchResult,
    EmbeddingProvider,
    LLMGenerationResult,
    LLMProvider,
    RerankProvider,
)
from app.core.config import Settings

logger = structlog.get_logger(__name__)


class GeminiLLMProvider(LLMProvider):
    """Interactions API adapter enforcing `store=False` and primary->secondary failover."""

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        if settings.gemini_interactions_store is not False:
            raise ValueError("PIA GOV-002 violation: store=False is mandatory.")
        self._settings = settings
        self._primary_model = settings.gemini_primary_llm_model
        self._fallback_model = settings.gemini_fallback_llm_model
        self._client = client or genai.Client(api_key=settings.gemini_api_key or "UNSET_KEY")

    @retry(
        reraise=True,
        stop=stop_after_attempt(2),
        wait=wait_exponential_jitter(initial=0.4, max=2.5),
        retry=retry_if_exception_type(AIProviderError),
    )
    async def _invoke_model(
        self,
        *,
        model_id: str,
        prompt: str,
        system_instruction: str,
        json_schema: dict[str, Any] | None,
        temperature: float,
    ) -> LLMGenerationResult:
        kwargs: dict[str, Any] = {
            "model": model_id,
            "input": prompt,
            "system_instruction": system_instruction,
            "store": False,  # Mandatory zero server-side persistence (PIA GOV-002)
            "generation_config": {"temperature": temperature},
        }
        if json_schema is not None:
            kwargs["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": json_schema,
            }

        try:
            interaction: Any = await asyncio.to_thread(self._client.interactions.create, **kwargs)
        except Exception as exc:
            raise AIProviderError("gemini", f"Model {model_id} failed: {exc}", retriable=True) from exc

        usage = getattr(interaction, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        out_text = str(getattr(interaction, "output_text", "") or "")
        return LLMGenerationResult(
            output_text=out_text,
            model_id=model_id,
            input_tokens=in_tok,
            output_tokens=out_tok,
            used_fallback=False,
        )

    async def generate(
        self,
        *,
        prompt: str,
        system_instruction: str,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> LLMGenerationResult:
        try:
            return await self._invoke_model(
                model_id=self._primary_model,
                prompt=prompt,
                system_instruction=system_instruction,
                json_schema=json_schema,
                temperature=temperature,
            )
        except AIProviderError as primary_err:
            logger.warning(
                "llm_primary_failed_falling_back",
                primary_model=self._primary_model,
                fallback_model=self._fallback_model,
                error=str(primary_err),
            )
            res = await self._invoke_model(
                model_id=self._fallback_model,
                prompt=prompt,
                system_instruction=system_instruction,
                json_schema=json_schema,
                temperature=temperature,
            )
            return LLMGenerationResult(
                output_text=res.output_text,
                model_id=res.model_id,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                used_fallback=True,
            )

    async def stream_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        def _open_stream(model_id: str) -> Any:
            return self._client.interactions.create(
                model=model_id,
                input=prompt,
                system_instruction=system_instruction,
                store=False,
                stream=True,
                generation_config={"temperature": temperature},
            )

        try:
            stream_iter = await asyncio.to_thread(_open_stream, self._primary_model)
        except Exception:
            stream_iter = await asyncio.to_thread(_open_stream, self._fallback_model)

        for event in stream_iter:
            if getattr(event, "event_type", None) == "step.delta":
                delta = getattr(event, "delta", None)
                if getattr(delta, "type", None) == "text":
                    yield str(getattr(delta, "text", ""))


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Text & Multimodal Embedding adapter (`gemini-embedding-2` / `gemini-embedding-001`)."""

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self._model = settings.gemini_embedding_model
        self._dimensions = settings.gemini_embedding_dimensions
        self._client = client or genai.Client(api_key=settings.gemini_api_key or "UNSET_KEY")

    async def embed_documents(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(
                vectors=[], model_id=self._model, dimensions=self._dimensions
            )
        try:
            contents_payload: Any = list(texts)
            response = await asyncio.to_thread(
                self._client.models.embed_content,
                model=self._model,
                contents=contents_payload,
                config=types.EmbedContentConfig(output_dimensionality=self._dimensions),
            )
        except Exception as exc:
            raise AIProviderError("gemini_embeddings", f"Embedding batch failed: {exc}") from exc

        embeddings = getattr(response, "embeddings", None) or []
        vectors = [list(e.values) for e in embeddings if e.values is not None]
        return EmbeddingBatchResult(
            vectors=vectors,
            model_id=self._model,
            dimensions=self._dimensions,
        )

    async def embed_query(self, text: str) -> list[float]:
        batch = await self.embed_documents([text])
        if not batch.vectors:
            raise AIProviderError("gemini_embeddings", "Empty embedding returned for query.")
        return batch.vectors[0]


class GeminiDecisionProvider(CalibratedDecisionProvider, RerankProvider):
    """`v1beta` Decisions API (`gemini-decision-1`) for 0-output-token calibrated classification, entailment & reranking."""

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self._model = settings.gemini_decision_model
        self._client = client or genai.Client(
            api_key=settings.gemini_api_key or "UNSET_KEY",
            http_options={"api_version": "v1beta"},
        )

    async def decide_choice(
        self,
        *,
        input_text: str,
        instructions: str,
        criteria: dict[str, str],
    ) -> CalibratedChoiceResult:
        try:
            questions_payload: Any = {
                "target_choice": {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": criteria,
                }
            }
            result: Any = await asyncio.to_thread(
                self._client.decisions.create,
                model=self._model,
                input=input_text,
                questions=questions_payload,
            )
        except Exception as exc:
            raise AIProviderError("gemini_decisions", f"Decision choice failed: {exc}") from exc

        answers_map: dict[str, Any] = getattr(result, "answers", None) or {}
        ans: Any = answers_map["target_choice"]
        probs = {str(k): float(v) for k, v in (getattr(ans, "probabilities", {}) or {}).items()}
        return CalibratedChoiceResult(
            choice=str(getattr(ans, "choice", "")),
            confidence=float(getattr(ans, "confidence", 0.0)),
            probabilities=probs,
            model_id=self._model,
        )

    async def decide_yes_no_batch(
        self,
        *,
        input_text: str,
        questions: dict[str, dict[str, Any]],
    ) -> dict[str, CalibratedYesNoResult]:
        if not questions:
            return {}
        try:
            questions_payload: Any = questions
            result: Any = await asyncio.to_thread(
                self._client.decisions.create,
                model=self._model,
                input=input_text,
                questions=questions_payload,
            )
        except Exception as exc:
            raise AIProviderError("gemini_decisions", f"Decision noul batch failed: {exc}") from exc

        out: dict[str, CalibratedYesNoResult] = {}
        answers_map: dict[str, Any] = getattr(result, "answers", None) or {}
        for q_key, ans in answers_map.items():
            out[q_key] = CalibratedYesNoResult(
                probability_yes=float(getattr(ans, "noul", 0.0)),
                confidence=float(getattr(ans, "confidence", 0.0)),
                model_id=self._model,
            )
        return out

    async def rerank(self, query: str, candidates: list[str]) -> list[float]:
        """Score up to 1,000 candidates in one 0-output-token pass via calibrated `noul` relevance."""
        if not candidates:
            return []
        formatted_candidates = "\n\n".join(
            f"[CANDIDATE_{idx}]\n{text}" for idx, text in enumerate(candidates)
        )
        shared_input = f"USER QUESTION:\n{query}\n\nEVIDENCE CANDIDATES:\n{formatted_candidates}"
        questions = {
            f"c_{idx}": {
                "type": "noul",
                "instructions": (
                    f"Does [CANDIDATE_{idx}] directly provide authoritative policy facts, rules, "
                    "or table numbers that help answer the USER QUESTION?"
                ),
            }
            for idx in range(len(candidates))
        }
        verdicts = await self.decide_yes_no_batch(input_text=shared_input, questions=questions)
        return [verdicts[f"c_{idx}"].probability_yes for idx in range(len(candidates))]
