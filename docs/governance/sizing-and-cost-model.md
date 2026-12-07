# Confirmed Sizing, Capacity, Latency & Cost Model (Phase 1 Baseline)

**Document ID:** GOV-003  
**Version:** 1.0  
**Replaces:** Planning placeholders in Technical Spec Section 18 & Appendix A

---

## 1. Confirmed Organizational & Workspace Sizing Inputs

This system supports two isolated operating scopes within one deployment:
1. **Demo Enterprise (`Vanguard Global Holdings` — `workspace_scope='demo'`):** Pre-seeded multi-national enterprise operating across **Nigeria (`NG`)**, **United Kingdom (`GB`)**, and **United States (`US`)**, 2 legal entities (`VGH-Africa-UK Ltd`, `VGH-Americas Inc`), 5 departments (`HR`, `Operations`, `Engineering`, `Finance`, `Sales`), 6 grades (`L1` Associate to `L6` VP/Director), and 2 employment categories (`permanent`, `contract`).
2. **Live Workspace (`workspace_scope='live'`):** Self-service authenticated organization workspace supporting custom PDF/DOCX policy uploads through Pilot, Standard, and Large enterprise tiers.

| Sizing Dimension | Demo Corpus (Seeded) | R1 Pilot Tier | R2 Standard Tier | R3 Large Enterprise Tier |
| :--- | --: | --: | --: | --: |
| Active Users | 6 personas (unlimited viewers) | 200 | 3,000 | 20,000 |
| Policy Documents (Active + Historical) | 14 docs (16 versions) | 100 | 500 | 2,000 |
| Share of Table-Heavy Docs | 57% (8 of 14 docs) | 45% | 45% | 45% |
| Total Indexed Chunks (Text + 3-Form Table Chunks) | ~650 | 25,000 | 150,000 | 800,000 |
| Embedding Dimensions (`gemini-embedding-2` / `001`) | 768d (configurable 1536d) | 768d | 768d | 768d |
| Daily Questions (Working Day) | 50–200 | 200 | 1,500 | 10,000 |
| Peak Queries / Second (QPS) | 1 QPS | 1 QPS | 3 QPS | 15 QPS |

---

## 2. Vector & Relational Storage Model (`768` Dimensions)

Using `768`-dimensional float32 vectors (`3,072 bytes` per vector) via Matryoshka output dimensionality on `gemini-embedding-2` (or `gemini-embedding-001`):

| Storage Component | Pilot (25k chunks) | Standard (150k chunks) | Large (800k chunks) |
| :--- | --: | --: | --: |
| Raw `pgvector` Heap (`768 x 4B`) | 77 MB | 461 MB | 2.46 GB |
| HNSW Index (`m=16, ef_construction=128`, ~2.4x) | 185 MB | 1.11 GB | 5.90 GB |
| Chunk Text + Metadata + `tsvector` GIN Index | 95 MB | 680 MB | 3.60 GB |
| MinIO / S3 Raw PDF & DOCX Artifacts | 2 GB | 20 GB | 80 GB |
| **Recommended PostgreSQL RAM** | **4 GB** | **8 GB** | **32 GB** |

**Decision Confirmed:** `PostgreSQL 16 + pgvector (HNSW)` comfortably holds the entire active vector index in RAM through the 20,000-employee Large tier without introducing an external vector database (recorded in `ADR-001`).

---

## 3. Confirmed Gemini Model Tiering & Token Cost Architecture

Per the current `google-genai` (>= 3.5.0) model catalog, deprecated `gemini-2.5-*` models are excluded and replaced with current Gemini 4 / 3.5 / Decision models:

| Pipeline Stage | Primary Model | Fallback Model | Purpose & Budget |
| :--- | :--- | :--- | :--- |
| **Question Classification** | Rules + `gemini-decision-1` (`v1beta` `choice`) | `gemini-3.5-flash-lite` | Zero output tokens on `gemini-decision-1` calibrated probabilities; < 250 ms p95 |
| **Query Rewrite & Clarifier** | `gemini-3.5-flash-lite` | Deterministic original query | Standalone rewrite + missing-attribute detection (~600 in / 80 out tokens) |
| **Embeddings** | `gemini-embedding-2` (`768d`) | `gemini-embedding-001` (`768d`) | Document & query vectors (separate `index_version` per model; never mixed) |
| **Grounded Answer Synthesis** | `gemini-4-hydrogen` | `gemini-3.5-flash-lite` | High-precision grounded synthesis with structured JSON citations (~4,500 in / 350 out tokens) |
| **Complex Conflict / Audit Judge** | `gemini-4-argon` | `gemini-4-hydrogen` | Offline evaluation judge (distinct from `gemini-4-hydrogen` generator per Section 16.6) |
| **Claim Entailment Verifier** | `gemini-decision-1` (`noul` per claim) | `gemini-3.5-flash-lite` | Calibrated `P(entailed)` verification with 0 output tokens |

### Cost Control Guardrails
1. **Zero-Output-Token Classification & Entailment:** Using `gemini-decision-1` eliminates output token costs on classification and claim support checks while providing calibrated confidence probabilities.
2. **Hard Prompt Budgets:** Context evidence capped at `8` chunks (`<= 4,800` tokens); conversation history window capped at `6` recent turns (`<= 1,500` tokens).
3. **Environment & Department Quotas:** Configurable daily token ceiling in `core/config.py`; warning alert at `80%`, automatic step-down of non-`high_stakes` synthesis from `gemini-4-hydrogen` to `gemini-3.5-flash-lite` at `100%`.

---

## 4. Confirmed Latency, Propagation & Availability SLOs

| Metric / Target | Confirmed Baseline Target | Enforcement Mechanism |
| :--- | :--- | :--- |
| **Time to First Streamed Token (TTFT)** | `p50 <= 2.2 s`, `p95 <= 4.5 s` | Parallel auth + classification + rewrite; HNSW partial index |
| **Complete Verified Answer** | `p50 <= 6.5 s`, `p95 <= 13.0 s` | Batched claim verification via `gemini-decision-1` |
| **50-Page PDF/DOCX Ingestion** | `p95 <= 4 minutes` | Async Celery worker + batched `embed_content` |
| **Account Deactivation / Session Revocation** | **Immediate (`< 5 seconds`)** | Redis `revoked_users` / `jti` check on every request |
| **Role / Group / ACL Policy Update** | **Immediate (`< 5 seconds`)** | `acl_epoch` & `acl_version` embedded in Redis cache keys |
| **HR Attribute Snapshot Staleness Limit** | `24 hours` hard backstop | Fails closed to `all-employees` public policies when stale |
| **Backup RPO / RTO** | `RPO <= 15 min`, `RTO <= 4 hours` | Postgres WAL archiving + MinIO bucket versioning |
