# Phase 1 Gate Evidence — Governance, Architecture Decisions & Corpus Blueprint

**Milestone:** Phase 1 Exit Gate (Pre-Runtime Governance Baseline)  
**Date:** 2026-12-07  
**Status:** **PASSED — Ready for Phase 2 (Platform Foundation, Auth & Dual-Mode Infrastructure)**

---

## 1. Exit Gate Checklist & Evidence Artifacts

| Requirement | Artifact / Path | Verification Outcome |
| :--- | :--- | :--- |
| **Governance & Accountability Charter** | `docs/governance/governance-charter.md` | RACI across 7 roles, 5 question handling classes, 5-tier authority hierarchy, 7-step deterministic precedence rules, S1–S4 severity SLAs, and `workspace_scope` isolation approved. |
| **Privacy Impact Assessment (PIA) & AI Data Terms** | `docs/governance/privacy-impact-assessment.md` | Enforces `store=False` on all Gemini Interactions API calls, PII prompt scrubbing, masked review queue, explicit HR escalation consent, and retention schedule. |
| **Confirmed Sizing, Capacity & Cost Model** | `docs/governance/sizing-and-cost-model.md` | `768d` `pgvector` HNSW RAM calculations validated through 20,000-employee Large tier; current Gemini model tiering (`gemini-4-hydrogen`, `gemini-4-argon`, `gemini-3.5-flash-lite`, `gemini-decision-1`, `gemini-embedding-2`) confirmed. |
| **All 22+ Formal ADRs (ADR-001 to ADR-023)** | `docs/adr/README.md` (`001`–`009`) | All 22 specification ADRs + `ADR-023` (Live vs. Demo Dual-Mode Workspace Isolation) and `ADR-008` (Email/Password `Argon2id` + JWT + Redis revocation) authored and approved. |
| **30-Table Database Schema & PostgreSQL RLS** | `docs/architecture/database-schema-and-rls.md` | Full schema, HNSW/GIN/partial indexes, four-eyes `CHECK` constraint, append-only `audit_logs`, and transaction-scoped RLS policies specified. |
| **REST `/api/v1` & RFC 9457 Error Contracts** | `docs/api/openapi-and-error-contracts.md` | Complete endpoint surface for Auth, Workspace Mode, Documents, Parse QA, Chat/SSE, and Admin with RFC 9457 error catalog. |
| **Fictional Enterprise PDF & DOCX Policy Corpus** | `scripts/generate_demo_corpus.py` -> `data/demo_corpus/` | **16 PDF & DOCX files** generated with SHA-256 manifest across Tiers 1–5, multi-currency/grade entitlement tables, `SUPERSEDED` (2024), `APPROVED` future (2027), 2 deliberate conflicts, restricted HR salary bands, and an embedded prompt-injection security test file. |
| **R0 Golden Dataset (>= 100 Dual-Validated Cases)** | `scripts/generate_r0_golden_dataset.py` -> `backend/evaluation/datasets/r0_golden.jsonl` | **106 validated cases** (`74 dev` / `32 locked_test`) spanning 14 categories; 100% of evidence anchor substrings programmatically verified against extracted PDF/DOCX text. |

---

## 2. Automated Verification Summary

- **Corpus Generation:** `16` documents (`9` PDF, `7` DOCX) + `manifest.json` generated deterministically without errors.
- **Golden Dataset Anchor Verification:** `all_anchors_verified_against_pdf_docx = true` (`52` S1 cases, `41` S2 cases, `9` S3 cases, `4` S4 cases).
