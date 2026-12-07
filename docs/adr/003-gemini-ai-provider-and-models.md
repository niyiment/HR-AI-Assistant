# ADR-003 & ADR-004: Google Gemini AI Provider Selection, Model Tiering & Data Privacy

- **Covers:** ADR-003 (Embedding Model Selection) & ADR-004 (LLM Provider Selection, Fallback Chain & Data Terms)
- **Status:** Approved
- **Owner:** Engineering Lead & Security Lead

## Context
The system requires high-accuracy grounded synthesis, strict JSON structured output, calibrated classification/entailment checks, and high-recall embeddings while avoiding vendor lock-in in domain modules and preventing legacy/deprecated model usage.

> [!NOTE]
> Per official Google Gemini API guidance (`google-genai >= 3.5.0`), legacy `gemini-2.5-*`, `gemini-2.0-*`, and `gemini-1.5-*` models and the legacy `google-generativeai` package are deprecated and excluded. We use the modern `google-genai` SDK (`client.interactions.create`, `client.decisions.create`, and `client.models.embed_content`).

## Decision

### 1. Provider Abstraction (`backend/app/ai/`)
All business logic depends solely on `EmbeddingProvider`, `LLMProvider`, `DecisionProvider`, and `RerankProvider` protocols with typed Pydantic request/response contracts, `Tenacity` exponential-backoff retries, circuit breakers, and normalized error types.

### 2. ADR-003 — Embedding Model
- **Primary Embedding Model:** `gemini-embedding-2` configured with `output_dimensionality=768` (8,192-token input limit, L2-normalized vectors).
- **Secondary / Text-Only Option:** `gemini-embedding-001` (`output_dimensionality=768`).
- **Index Isolation Rule:** Because `gemini-embedding-2` and `gemini-embedding-001` vector spaces are incompatible, `index_versions` records `embedding_model` and `dimensions`; switching models triggers a blue/green re-embed before switching the active index pointer.

### 3. ADR-004 — LLM & Calibrated Decision Model Tiering
- **Grounded Answer Synthesis:** Primary `gemini-4-hydrogen` → Secondary fallback `gemini-3.5-flash-lite` via `client.interactions.create(..., response_format={"type": "text", "mime_type": "application/json", "schema": ...}, store=False)`.
- **Question Classification & Claim Entailment Verification:** Primary `gemini-decision-1` (`v1beta` `client.decisions.create` using `choice` for 5-way question classification and batched `noul` for per-claim support probability with **0 output tokens**) → Fallback `gemini-3.5-flash-lite`.
- **Query Rewriting & Missing-Attribute Detection:** `gemini-3.5-flash-lite` (`store=False`).
- **Offline Evaluation Judge:** `gemini-4-argon` (deliberately distinct from `gemini-4-hydrogen` generator per Section 16.6 judge independence requirement).

### 4. Data Governance & Zero-Retention Enforcement
- Every `interactions.create` call sets **`store=False`** so internal policy excerpts and employee questions are never persisted in external interaction storage.
- Outbound payloads strip user PII (`email`, `full_name`, `user_id`), sending only non-identifying applicability dimensions (`country`, `grade`, `employee_category`).
- No external tools (`google_search`, `code_execution`, `url_context`) are enabled on RAG synthesis calls.
