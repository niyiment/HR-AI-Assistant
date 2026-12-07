# REST API v1 & RFC 9457 Error Contract Specification

**Document ID:** API-001  
**Base URL:** `/api/v1`  
**Media Types:** `application/json`, `text/event-stream` (SSE Chat), `application/problem+json` (RFC 9457 Errors)

---

## 1. Authentication, Workspace Scope & Headers

| Header / Cookie | Direction | Purpose |
| :--- | :--- | :--- |
| `Authorization: Bearer <jwt>` | Request | Short-lived (`15m`) JWT containing `sub`, `jti`, `roles`, `workspace_scope`, `acl_epoch` |
| `Cookie: hr_refresh_token=<opaque>` | Request/Response | `HttpOnly`, `SameSite=Lax`, rotating `7d` refresh token |
| `X-Workspace-Scope: live \| demo` | Request | Explicit scope guard validated against token context |
| `X-Demo-Persona-Id: <uuid>` | Request (Demo Mode only) | Selects active *Vanguard Global* persona when `X-Workspace-Scope: demo` |
| `Idempotency-Key: <uuid>` | Request (`POST`/`PUT`) | Deduplicates document uploads, approvals, escalations, and evaluation triggers (`24h` Redis TTL) |
| `X-Correlation-Id: <uuid>` | Request/Response | Propagated into OpenTelemetry spans, `audit_logs`, and RFC 9457 errors |
| `X-RateLimit-Limit / Remaining / Reset` | Response | Per-user and per-IP token-bucket headers |

---

## 2. Complete Endpoint Surface (`/api/v1`)

### 2.1 Auth & Dual-Mode Workspace (`/auth`, `/workspace`)
- `POST /auth/register` — Register a Live account with email, password (`>= 12` chars), full name, and initial HR profile attributes (`country`, `grade`, `department`, `employee_category`).
- `POST /auth/login` — Authenticate via Email & Password; returns JWT access token + sets `HttpOnly` refresh cookie.
- `POST /auth/refresh` — Rotate refresh token and issue fresh JWT with current `acl_epoch`.
- `POST /auth/logout` — Revoke current `jti` and refresh session immediately in Redis + PostgreSQL.
- `GET /auth/me` — Return active user profile, roles, HR attribute snapshot, staleness state, and active `workspace_scope`.
- `GET /workspace/demo-personas` — List the 6 pre-seeded *Vanguard Global Holdings* demo personas with their attributes and roles.
- `POST /workspace/switch-mode` — Issue a scoped access token switching between `live` (user's real account) and `demo` (selected demo persona).

### 2.2 Document Management & Parse Governance (`/documents`)
- `POST /documents` — Multipart PDF/DOCX upload + metadata (`title`, `department_code`, `document_type`, `authority_tier`, `applicability`, `effective_date`, `expiry_date`, `access_policy_id`, `supersedes_version_id`, `is_exception_or_supplement`, `high_stakes_eligible`).
- `GET /documents` — Cursor-paginated list filtered strictly by caller's `workspace_scope` and `access_policy_id` permissions.
- `GET /documents/{id}` — Logical document + active version metadata.
- `PATCH /documents/{id}` — Update metadata or access policy (bumps `acl_version`).
- `DELETE /documents/{id}` — Archive / soft-delete document with audit event.
- `GET /documents/{id}/versions` — Version history list.
- `GET /documents/{id}/versions/{vid}/preview` — Stream authorized PDF/DOCX or section preview.
- `GET /documents/{id}/versions/{vid}/diff?compare_to={other_vid}` — Clause- and table-level diff.
- `GET /documents/{id}/versions/{vid}/parse-report` — Parse quality score, table artifacts, OCR warnings, and injection flags.
- `PUT /documents/{id}/versions/{vid}/parse-overrides` — Submit reviewer table/heading fixes and sign off entitlement-bearing tables.
- `POST /documents/{id}/versions/{vid}/approve` — Enforce parse quality gate + **Four-Eyes Rule** (`approver != uploader`).
- `POST /documents/{id}/versions/{vid}/activate` — Transactionally activate approved version (or schedule future effective date).
- `POST /documents/{id}/rollback` — Atomically restore prior approved version and invalidate caches.
- `POST /documents/{id}/versions/{vid}/reprocess` — Re-queue ingestion job preserving reviewer overrides.

### 2.3 Conversational RAG, Citations & Feedback (`/chat`, `/conversations`, `/messages`)
- `POST /chat` — Execute full 12-stage RAG pipeline (`stream: true | false`).
  - SSE Event Stream (`stream: true`):
    1. `event: metadata` (`conversation_id`, `message_id`, `question_class`, `assumptions`)
    2. `event: token` (`delta` text chunks)
    3. `event: verification` (`passed: true|false`, `status`, `verifier_summary`) — *if verification fails, instructs UI to replace draft buffer with the controlled safe abstention/conflict payload*
    4. `event: citations` (validated citation cards + notices + `human_contact`)
    5. `event: done`
- `GET /conversations`, `GET /conversations/{id}`, `GET /conversations/{id}/messages`, `DELETE /conversations/{id}`
- `POST /messages/{id}/feedback` — Thumbs up/down + optional comment.
- `POST /messages/{id}/flag` — Enqueue message in `answer_reviews` with full trace snapshot.
- `POST /messages/{id}/escalate` — Requires `consent_to_share_context: true`; generates auditable HR Service Desk escalation packet.

### 2.4 Administration, Review Queue, Conflicts & Evaluation (`/admin`)
- `GET /admin/users`, `PATCH /admin/users/{id}/status` (instant Redis revocation on deactivation), `PUT /admin/users/{id}/snapshot` (update Live org employee attributes)
- `GET /admin/roles`, `GET /admin/access-policies`, `POST /admin/access-policies`, `PUT /admin/access-policies/{id}`
- `POST /admin/break-glass` — Dual-approved temporary elevation.
- `GET /admin/sync/status`, `POST /admin/sync/reconcile`
- `GET /admin/ingestion-jobs`
- `GET /admin/conflicts`, `POST /admin/conflicts/{id}/resolve` (creates audited `precedence_overrides`)
- `GET /admin/reviews`, `POST /admin/reviews/{id}/verdict` (records verdict, root cause, optional S1–S4 incident, and optional 1-click promotion to `golden_cases`)
- `GET /admin/incidents`, `PATCH /admin/incidents/{id}`
- `GET /admin/feature-flags`, `PUT /admin/feature-flags/{key}` (global, topic, and document kill switches)
- `GET /admin/glossary`, `POST /admin/glossary`
- `GET /admin/evaluations`, `POST /admin/evaluations/run`
- `GET /admin/system/health`, `GET /admin/audit-logs`

---

## 3. RFC 9457 Problem Details Error Catalog

All errors return `Content-Type: application/problem+json`:

```json
{
  "type": "https://hr-assistant.internal/errors/four-eyes-violation",
  "title": "Four-Eyes Approval Violation",
  "status": 409,
  "detail": "Document version cannot be approved by the same user who uploaded it.",
  "instance": "/api/v1/documents/9b1deb4d/versions/2b0c1a9f/approve",
  "correlation_id": "req_01J9Z8K4M2V7P5Q3R1",
  "error_code": "GOV_FOUR_EYES_VIOLATION"
}
```

| HTTP Status | `error_code` | Trigger |
| :--- | :--- | :--- |
| `401` | `AUTH_INVALID_CREDENTIALS` / `AUTH_TOKEN_REVOKED` | Wrong email/password, expired JWT, or revoked `jti`/deactivated user |
| `403` | `AUTHZ_INSUFFICIENT_ROLE` / `AUTHZ_WORKSPACE_MISMATCH` | Caller lacks required role or cross-scope request blocked |
| `409` | `GOV_FOUR_EYES_VIOLATION` | Approver ID equals uploader ID |
| `409` | `GOV_PARSE_GATE_FAILED` | Document parse score `< 0.85` or unverified entitlement table |
| `413` | `INGEST_FILE_TOO_LARGE` | Upload exceeds configured max size (`25 MB` default) |
| `422` | `INGEST_UNSUPPORTED_FORMAT` / `VALIDATION_ERROR` | Non-PDF/DOCX MIME magic bytes or Pydantic schema failure |
| `429` | `RATE_LIMIT_EXCEEDED` / `COST_BUDGET_EXCEEDED` | Per-user/IP rate limit or hard token quota reached |
| `503` | `KILL_SWITCH_ACTIVE` | Global or topic kill switch active (includes `human_contact` fallback object) |
