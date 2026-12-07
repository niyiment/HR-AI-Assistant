# ADR-011, ADR-016, ADR-017, ADR-018 & ADR-019: Verification, Classification, Evaluation & Gated Rollout

- **Covers:** ADR-011 (Evaluation Thresholds), ADR-016 (Answer Verifier), ADR-017 (Question Classifier & High-Stakes), ADR-018 (Golden Dataset & Judge Calibration), ADR-019 (Release Slices & Kill Switches)
- **Status:** Approved
- **Owner:** Engineering Lead & Dataset Owner

## Decision Summary

### 1. ADR-017 — Hybrid 5-Class Question Classifier & High-Stakes Controls
- Combine a deterministic regex/keyword lexicon for high-stakes HR topics (`termination`, `redundancy`, `harassment`, `disciplinary`, `grievance`, `medical disability`, `lawsuit`, `discrimination`) and prompt-injection patterns with `gemini-decision-1` calibrated `choice` probabilities.
- **Conservative Tie-Break:** Any high-stakes probability `>= 0.25` or keyword hit routes to `high_stakes` (targeting `>= 98%` high-stakes recall).
- `high_stakes` responses filter retrieval to `high_stakes_eligible = true` documents, append the mandatory HR/Legal disclaimer, render the consent-gated **Contact HR** packet action, and enqueue 100% of responses into `answer_reviews` during R0–R2.

### 2. ADR-016 — Six-Stage Post-Generation Answer Verifier
Before any generated answer is marked complete (including finalizing SSE streams), run:
1. **JSON Schema Validation:** Strict Pydantic validation of `GeneratedAnswerPayload`.
2. **Citation & ACL Integrity Check:** Every cited `chunk_id` must belong to the authorized retrieved evidence set for this turn.
3. **Deterministic Numeric / Date / Currency Verifier:** Extract all numerals, written numbers (`one`..`ninety`), percentages, currency amounts, and durations from the answer; verify each normalized value exists in the cited chunks (or user assumption echo). Any ungrounded number fails verification immediately.
4. **Calibrated Claim Entailment Check:** Decompose material claims and score `P(supported_by_evidence)` via `gemini-decision-1` (`noul`) or fallback entailment prompt. If unsupported claims appear, regenerate once with stricter constraints; if second verification fails, convert response to safe **Abstention**.
5. **Cross-Chunk Leakage Check:** Verify no restricted document titles or non-evidence quotes appear.
6. **High-Stakes Policy Notice Check:** Confirm mandatory disclaimer presence when `question_class == 'high_stakes'`.

### 3. ADR-011 & ADR-018 — Golden Dataset Governance, Per-Category Floors & Judge Calibration
- Store Golden Cases in versioned JSONL + PostgreSQL (`golden_cases`), anchored by `(document_slug, section_heading, anchor_quote)` rather than volatile `chunk_id`s so cases survive re-chunking.
- Split **70% `dev` / 30% `locked_test`**. Engineers tune only on `dev`; release gates evaluate `locked_test`.
- **Judge Independence & Calibration:** Offline faithfulness/relevancy judge uses `gemini-4-argon` (distinct from `gemini-4-hydrogen` generator) and is calibrated against dual-human-labeled reference samples (`Cohen's kappa >= 0.80`).
- **Release Gate Floors:** In addition to Section 16.8 aggregate targets (`Recall@5 >= 90%`, `Faithfulness >= 95%`, `Table Exact-Match >= 98%`, `0` unsupported numbers, `0` unauthorized retrievals), **0 S1 test case failures** are permitted.

### 4. ADR-019 — Release Slices (`R0` → `R3`) & Instant Kill Switches
- Roll out capabilities strictly along `R0` (100 cases) → `R1` (300 cases) → `R2` (load/observability) → `R3` (600 cases, RLS, DR, WCAG).
- Feature flags in Redis/PostgreSQL support instant (< 5s) disablement globally (`kill_switch.global`), by topic (`kill_switch.topic.disciplinary`), or by document (`kill_switch.doc.{id}`) without redeploying containers.
