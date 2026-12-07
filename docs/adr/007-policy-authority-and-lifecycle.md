# ADR-010 & ADR-014: Document Lifecycle, Four-Eyes Governance & Conflict Resolution

- **Covers:** ADR-010 (Document Versioning & Lifecycle) & ADR-014 (Authority Tiers, Applicability & Conflict Rules)
- **Status:** Approved
- **Owner:** HR & Operations Domain Owners, Engineering Lead

## Context
Enterprise policies evolve continuously. Auto-activating newly uploaded files or letting an LLM pick whichever chunk looks "newest" causes unapproved drafts or lower-tier FAQs to override board-approved policies.

## Decision

### 1. ADR-010 — Transactional Lifecycle & Four-Eyes Rule
- Enforce explicit version states: `DRAFT -> PENDING_APPROVAL -> APPROVED -> ACTIVE -> SUPERSEDED | EXPIRED | ARCHIVED`.
- Database & service invariant: `approve_version()` rejects requests where `approver_id == uploaded_by_id` (Four-Eyes Rule) or `parse_report.passed_gate == False`.
- Future-dated `APPROVED` versions (`effective_date > CURRENT_DATE`) are embedded and indexed ahead of time (`status = 'APPROVED'`), then atomically promoted to `ACTIVE` (and their linked `supersedes_version_id` moved to `SUPERSEDED`) by a scheduled Celery Beat transaction with audit logging and `acl_version` cache bump.
- One-click **Rollback** restores the prior `APPROVED`/`SUPERSEDED` version transactionally.

### 2. ADR-014 — Five-Tier Authority & Deterministic Conflict Abstention
- Apply the 5 Authority Tiers (`1: Statutory` → `5: FAQ`) and 7-step precedence engine defined in `GOV-001` Section 4.3.
- **Ingestion-Time Conflict Scanner:** Before approval, compare candidate chunks containing numeric/duration entitlements against active chunks in overlapping domains; surface candidate conflicts to the approver.
- **Query-Time Conflict Abstention:** When two surviving chunks at equal precedence disagree on material provisions or numbers and no `precedence_overrides` record exists, return `status = "conflict"`, display both citations neutrally, never synthesize a blended guess, and create/increment an open `conflict_records` ticket.
