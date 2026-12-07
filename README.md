# Enterprise HR & Operations AI Assistant

An enterprise-grade **Policy Retrieval & Governance-First RAG Platform** built with **Python 3.12+ / FastAPI**, **PostgreSQL 16 + `pgvector`**, **Redis + Celery**, **Next.js / Strict TypeScript**, and the **Google Gemini API (`google-genai` SDK)**.

Designed as a production-caliber portfolio engineering system prioritizing **security before retrieval**, **deterministic policy authority over upload recency**, **three-form table extraction**, **six-stage numeric & entailment verification**, **dual-mode workspace isolation (`Live` uploads vs. `Demo` fictional enterprise)**, and **evidence-gated release slices (`R0` → `R3`)**.

---

## Key Architectural Pillars

- **Governance & Policy Authority First:** Five authority tiers (`Statutory` → `Corporate Policy` → `Departmental/Regional` → `SOP` → `FAQ`), applicability matching (`country`, `entity`, `grade`, `category`, `department`), four-eyes document approval, and safe neutral abstention on unresolved policy conflicts.
- **Security Before Retrieval:** Native Email & Password authentication (`Argon2id` + short-lived JWT + rotating `HttpOnly` refresh cookies + Redis `jti`/`acl_epoch` revocation), SQL-level RBAC/ABAC pre-filtering, and PostgreSQL Row-Level Security (RLS) defense-in-depth.
- **Dual-Mode Workspace (`Live` vs. `Demo`):**
  - **Live Workspace (`workspace_scope='live'`):** Register/sign in and upload real PDF & DOCX policies for live organizational Q&A.
  - **Demo Mode (`workspace_scope='demo'`):** Instant one-click persona switching across *Vanguard Global Holdings* (`16` realistic multi-country PDF/DOCX policies across `NG`, `GB`, `US` and Grades `L1–L6`, complete with entitlement tables, restricted HR salary bands, historical/future versions, and deliberate conflicts).
- **Provider-Abstracted Google Gemini Stack (`google-genai` >= 3.5.0):**
  - `gemini-4-hydrogen` (Grounded generation) & `gemini-3.5-flash-lite` (Query rewrite & fallback) via Interactions API (`store=False`).
  - `gemini-decision-1` (`v1beta` Decisions API) for zero-output-token calibrated question classification and claim entailment checks.
  - `gemini-embedding-2` (`768d` vectors) with blue/green index versioning and `gemini-4-argon` as an independent calibrated evaluation judge.

---

## Phased Delivery Status

| Phase | Milestone | Status | Gate Evidence |
| :--- | :--- | :---: | :--- |
| **Phase 1** | **Governance, ADRs (`001–023`), Schema/API Contracts, Demo PDF/DOCX Corpus & 106-Case R0 Golden Dataset** | **Completed** | [phase-1-governance-gate.md](./docs/release-evidence/phase-1-governance-gate.md) |
| **Phase 2** | **Platform Foundation, Docker Stack, Email/Password Auth, Feature Flags & Design-Token Frontend Shell** | **Completed** | [phase-2-foundation-gate.md](./docs/release-evidence/phase-2-foundation-gate.md) |
| **Phase 3 (R0)** | **Thin Vertical Slice — PDF/DOCX Ingestion, Access-Aware Hybrid RAG (RRF), Citations & Offline Eval Gate** | **Completed (`feat/phase-3-r0-vertical-slice`)** | [R0-evidence.md](./docs/release-evidence/R0-evidence.md) |
| **Phase 4 (R1)** | Controlled Pilot — Async Celery, 3-Form Tables, Parse QA UI, 6-Stage Verifier, Conflict Records & HR Review Queue | Next | — |
| **Phase 5 (R2)** | Department Rollout — Multi-Turn Context, Glossary, Version Diff, Blue/Green Re-index, Scoped Cache & OTel/Grafana | Planned | — |
| **Phase 6 (R3)** | Production Hardening — Break-Glass, RLS Audit, 600-Case Judge Calibration, WCAG 2.2 AA & DR Rehearsal | Planned | — |

---

## Repository Map (Phase 1 Artifacts)

- **Governance & Sizing:** [`docs/governance/`](./docs/governance/) (`governance-charter.md`, `privacy-impact-assessment.md`, `sizing-and-cost-model.md`)
- **Architecture Decision Records (`ADR-001` to `ADR-023`):** [`docs/adr/README.md`](./docs/adr/README.md)
- **Database Schema, RLS & `/api/v1` Contracts:** [`docs/architecture/database-schema-and-rls.md`](./docs/architecture/database-schema-and-rls.md), [`docs/api/openapi-and-error-contracts.md`](./docs/api/openapi-and-error-contracts.md)
- **Vanguard Global Demo Corpus (`16` PDF/DOCX files):** [`docs/corpus-spec/vanguard-global-corpus-blueprint.md`](./docs/corpus-spec/vanguard-global-corpus-blueprint.md) & [`scripts/generate_demo_corpus.py`](./scripts/generate_demo_corpus.py)
- **R0 Golden Dataset (`106` Dual-Validated Cases):** [`docs/evaluation/evaluation-and-dataset-governance.md`](./docs/evaluation/evaluation-and-dataset-governance.md) & [`backend/evaluation/datasets/r0_golden.jsonl`](./backend/evaluation/datasets/r0_golden.jsonl)
