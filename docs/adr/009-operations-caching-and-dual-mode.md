# ADR-020, ADR-021, ADR-022 & ADR-023: Localization, Observability, Cache Isolation & Dual-Mode Scope

- **Covers:** ADR-020 (Supported Languages), ADR-021 (Observability & SLOs), ADR-022 (Cache Isolation), ADR-023 (Dual-Mode `live` vs. `demo` Isolation)
- **Status:** Approved
- **Owner:** Engineering Lead, Security Lead & SRE

## Decision Summary

### 1. ADR-020 — Supported Languages
- **R0–R2 Confirmed Language:** English (`en`) is the officially validated and release-gated policy language across Nigeria (`NG`), United Kingdom (`GB`), and United States (`US`) operations.
- All frontend UI copy is externalized through a typed dictionary (`frontend/src/lib/i18n/en.json`), and non-English user prompts are detected at the Query Understanding stage and answered with a controlled response naming English as the currently certified language until localized Golden Cases and Legal-approved High-Stakes notices are added in R3/R4.

### 2. ADR-021 — OpenTelemetry 12-Span Trace, Metrics & Operational Runbooks
- Instrument every `/api/v1/chat` and ingestion execution with **OpenTelemetry** (`trace_id` returned in `X-Correlation-Id` and RFC 9457 errors), recording `index_version`, `prompt_version`, `model_id`, `acl_epoch`, and verifier stages while redacting PII and raw restricted policy bodies.
- Export Prometheus counters/histograms for stage latency, token/cost burn, abstention rate, verifier rejection reasons, sync lag, and review backlog age.

### 3. ADR-022 — Authorization-Scoped Caching & Zero Cross-User Leakage
- Retrieval and answer caches in Redis use composite keys:
  `cache:v1:{workspace_scope}:{index_version}:{prompt_version}:{config_hash}:{allowed_policy_set_hash}:{applicability_tuple}:{normalized_query_hash}`.
- **Hard Exclusions:** Queries classified as `high_stakes`, `personal_data`, or `adversarial`, as well as multi-turn follow-ups, are **never cached**.
- Any document activation, rollback, precedence override, or `acl_version`/`acl_epoch` bump invalidates matching keys immediately.

### 4. ADR-023 — Dual-Mode (`live` vs. `demo`) Workspace Isolation
- Support seamless portfolio evaluation alongside real organizational usage via a first-class `workspace_scope` (`'live' | 'demo'`) column on every tenant table, storage prefix (`live/...` vs `demo/...` in MinIO), Redis key namespace, and PostgreSQL RLS policy.
- Users authenticating with Email & Password enter their isolated `'live'` workspace where they can upload, parse-review, approve, and query their own PDF/DOCX documents.
- Toggling **Demo Mode** switches the UI and token scope to `'demo'`, loading the pre-seeded *Vanguard Global Holdings* 16-file corpus and allowing 1-click switching across the 6 demo personas without ever mingling live uploads with demo policies.
