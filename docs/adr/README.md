# Architecture Decision Records (ADR) Index

All 22 architecture decisions required by Section 28 of the Technical Specification—plus `ADR-023` covering Dual-Mode (`live` vs. `demo`) Workspace Isolation—are formally recorded and approved below.

| ADR ID | Decision Title | Status | File |
| :--- | :--- | :--- | :--- |
| **ADR-001** | PostgreSQL 16 + `pgvector` (HNSW) vs. Dedicated Vector Database | Approved | [001-database-and-vector-store.md](./001-database-and-vector-store.md) |
| **ADR-002** | Hybrid Retrieval Strategy (`pgvector` + PostgreSQL FTS + RRF) | Approved | [002-retrieval-and-reranking.md](./002-retrieval-and-reranking.md) |
| **ADR-003** | Embedding Model Selection (`gemini-embedding-2` / `gemini-embedding-001` at 768d) | Approved | [003-gemini-ai-provider-and-models.md](./003-gemini-ai-provider-and-models.md) |
| **ADR-004** | LLM Provider Selection (`google-genai` Interactions & Decisions API, Tiering, Fallback & `store=False`) | Approved | [003-gemini-ai-provider-and-models.md](./003-gemini-ai-provider-and-models.md) |
| **ADR-005** | Cross-Encoder Reranking Strategy (`bge-reranker-v2-m3` / Gemini Rerank Fallback) | Approved | [002-retrieval-and-reranking.md](./002-retrieval-and-reranking.md) |
| **ADR-006** | Structure-Aware Chunking & Context-Header Prefixing | Approved | [004-parsing-chunking-and-tables.md](./004-parsing-chunking-and-tables.md) |
| **ADR-007** | Modular Monolith Architecture & Service Extraction Triggers | Approved | [005-architecture-and-deployment.md](./005-architecture-and-deployment.md) |
| **ADR-008** | Email & Password Authentication (`Argon2id` + JWT + Redis Revocation) Superseding External OIDC | Approved | [006-auth-rbac-abac-and-sync.md](./006-auth-rbac-abac-and-sync.md) |
| **ADR-009** | Hybrid RBAC, ABAC Access Policies & PostgreSQL Row-Level Security (RLS) | Approved | [006-auth-rbac-abac-and-sync.md](./006-auth-rbac-abac-and-sync.md) |
| **ADR-010** | Document Lifecycle, Four-Eyes Approval & Version Supersession | Approved | [007-policy-authority-and-lifecycle.md](./007-policy-authority-and-lifecycle.md) |
| **ADR-011** | Evaluation Framework, Per-Category Floors & Release Gates | Approved | [008-evaluation-verification-and-rollout.md](./008-evaluation-verification-and-rollout.md) |
| **ADR-012** | Containerized Deployment Infrastructure (Docker, Celery, Redis, MinIO) | Approved | [005-architecture-and-deployment.md](./005-architecture-and-deployment.md) |
| **ADR-013** | HR Attribute Snapshot Synchronization, `acl_epoch` & 24h Fail-Closed Staleness | Approved | [006-auth-rbac-abac-and-sync.md](./006-auth-rbac-abac-and-sync.md) |
| **ADR-014** | Five-Tier Authority Hierarchy, Applicability & Safe Conflict Abstention | Approved | [007-policy-authority-and-lifecycle.md](./007-policy-authority-and-lifecycle.md) |
| **ADR-015** | Three-Form Table Extraction, Parse Quality Gate & Entitlement Sign-Off | Approved | [004-parsing-chunking-and-tables.md](./004-parsing-chunking-and-tables.md) |
| **ADR-016** | Six-Stage Deterministic & Calibrated Entailment Answer Verifier | Approved | [008-evaluation-verification-and-rollout.md](./008-evaluation-verification-and-rollout.md) |
| **ADR-017** | Five-Class Question Classifier & High-Stakes Guardrails | Approved | [008-evaluation-verification-and-rollout.md](./008-evaluation-verification-and-rollout.md) |
| **ADR-018** | Golden Dataset Governance, Dual Validation & Separate-Model Judge Calibration | Approved | [008-evaluation-verification-and-rollout.md](./008-evaluation-verification-and-rollout.md) |
| **ADR-019** | Evidence-Gated Release Slices (`R0`–`R3`), Feature Flags & Kill Switches | Approved | [008-evaluation-verification-and-rollout.md](./008-evaluation-verification-and-rollout.md) |
| **ADR-020** | Supported Languages (English Primary + Externalized `i18n` Foundation) | Approved | [009-operations-caching-and-dual-mode.md](./009-operations-caching-and-dual-mode.md) |
| **ADR-021** | Observability Stack (OpenTelemetry 12-Span Trace, Prometheus, SLOs & Runbooks) | Approved | [009-operations-caching-and-dual-mode.md](./009-operations-caching-and-dual-mode.md) |
| **ADR-022** | Authorization-Scoped Caching & Cross-User Cache Isolation | Approved | [009-operations-caching-and-dual-mode.md](./009-operations-caching-and-dual-mode.md) |
| **ADR-023** | Dual-Mode (`live` vs. `demo`) Workspace Scope Isolation & Demo Persona Switching | Approved | [009-operations-caching-and-dual-mode.md](./009-operations-caching-and-dual-mode.md) |
