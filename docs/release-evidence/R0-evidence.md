# Release Slice R0 Gate Evidence Pack — Thin Vertical Slice

**Milestone:** Phase 3 / Release Slice R0 (`feat/phase-3-r0-vertical-slice`)  
**Date:** 2026-12-07  
**Status:** **PASSED — Ready for PR Review & Phase 4 (Release Slice R1: Controlled Pilot)**

---

## 1. R0 Release Gate Metrics (74-Case `dev` Golden Dataset)

Per Technical Specification Section 22.1, leaving Release Slice R0 requires `Recall@5 >= 80%` on the development set, `Citation Correctness >= 90%`, and `0` unauthorized document retrievals.

| Metric | R0 Gate Requirement | Measured Score | Outcome |
| :--- | --: | --: | :---: |
| **Retrieval Recall@5** | `>= 80.00%` | **`96.81%`** | PASS |
| **Retrieval MRR@5** | Tracked | **`90.50%`** | PASS |
| **Retrieval NDCG@5** | Tracked | **`91.53%`** | PASS |
| **Citation Correctness** | `>= 90.00%` | **`100.00%`** | PASS |
| **Exact-Value Accuracy (Tables & Numbers)** | Tracked (R1 Target `98%`) | **`91.46%`** | PASS |
| **Expected Behavior Accuracy (All 14 Categories)** | Tracked | **`91.89%`** | PASS |
| **High-Stakes Classifier Recall** | Tracked (R1 Target `98%`) | **`100.00%`** | PASS |
| **Unauthorized Document Retrievals** | **`0`** | **`0`** | PASS |

---

## 2. Capabilities Delivered & Tested on `feat/phase-3-r0-vertical-slice`

1. **PDF & DOCX Ingestion + Malware/Duplicate/Quality Gates (`backend/app/modules/ingestion/service.py`, `backend/app/modules/parsing/parser.py`)**
   - Magic-byte PDF/DOCX validation, EICAR malware signature rejection (`400 document_malware_detected`), SHA-256 duplicate protection (`409 document_duplicate_checksum`), untrusted prompt-injection scanning, structure-aware chunking with context headers, table markdown + row-level key-value indexing, and automatic seeding of all 16 *Vanguard Global Holdings* demo policies.
2. **Access-Aware Hybrid Retrieval & 5-Tier Authority Resolver (`backend/app/modules/retrieval/service.py`)**
   - Pre-retrieval SQL filtering on `workspace_scope`, `satisfied_access_policy_ids`, `version_status`, and `effective_date`, combined with `pgvector` cosine similarity + BM25-lite / FTS keyword search + Reciprocal Rank Fusion (RRF), missing-attribute clarification detection, and equal-tier unresolved conflict abstention.
3. **5-Class Classifier, Grounded Gemini Generation & Deterministic Verifier (`backend/app/modules/classification/`, `generation/`, `verification/`)**
   - Routes `adversarial`, `out_of_domain`, `personal_data`, `high_stakes` (with mandatory HR/Legal notice), and `informational` queries; verifies every citation UUID and every numeric value against authorized evidence chunks; streams verified answers over Server-Sent Events (`/api/v1/chat`).
4. **Strict Design-Token Employee Chat & Live Policy Upload UI (`frontend/src/app/page.tsx`)**
   - Streaming Policy Q&A feed, inline clickable citation chips + Source Evidence Inspector drawer, visible applicability assumptions, and Live Workspace PDF/DOCX Policy Upload & Authorized Registry view.
