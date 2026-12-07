# ADR-002 & ADR-005: Hybrid Retrieval Strategy & Cross-Encoder Reranking

- **Covers:** ADR-002 (Hybrid Retrieval) & ADR-005 (Cross-Encoder Reranking)
- **Status:** Approved
- **Owner:** Engineering Lead

## Context
HR and Operations queries mix conceptual questions (*"What happens to my time off if I don't take it by December?"*) with exact identifier/clause lookups (*"Grade L4 per-diem limit in GBP"*, *"Form PROC-204 threshold"*). Pure vector search misses exact codes and grade labels; pure lexical search misses conceptual synonyms.

## Alternatives Considered
1. Vector-only semantic search.
2. Lexical BM25/FTS-only search.
3. **Hybrid Vector + PostgreSQL FTS (`websearch_to_tsquery` + `ts_rank_cd`) fused with Reciprocal Rank Fusion (RRF, `k=60`) followed by Cross-Encoder Reranking.**

## Decision
1. **ADR-002 (Hybrid Search):** Fetch top `30` semantic candidates (`pgvector` cosine distance) and top `30` lexical candidates (`tsvector` GIN) with identical SQL authorization, workspace scope, lifecycle, and applicability predicates. Fuse up to `40` unique chunks via **Reciprocal Rank Fusion (`k=60`)**. Table row chunks (`chunk_type = 'table_row'`) participate equally in both legs.
2. **ADR-005 (Reranking):** Pass fused candidates through an abstract `RerankProvider`:
   - Primary implementation: Local cross-encoder (`BAAI/bge-reranker-v2-m3`) or lightweight Gemini `gemini-decision-1` relevance scorer (configurable via `RERANK_PROVIDER=bge|gemini_decision|rrf_only`), returning the top `5–8` chunks above a calibrated minimum score threshold.
   - Graceful Degradation: If the reranker times out (> 600 ms) or errors, fall back immediately to RRF fusion order and set `trace.degraded_modes.append("reranker_fallback")`.

## Consequences
- High recall on both natural phrasing and exact grade/currency table cells.
- Deterministic degradation path prevents chat outages when a reranker worker is cold or overloaded.
