# Database Schema, Vector Indexing & Row-Level Security Specification

**Document ID:** ARCH-001  
**Engine:** PostgreSQL 16 + `pgvector` (`>= 0.7`)  
**ORM & Migrations:** SQLAlchemy 2.0 Async + Alembic (Expand-Then-Contract)

---

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    USERS ||--o| USER_ATTRIBUTE_SNAPSHOTS : "has snapshot"
    USERS ||--o{ AUTH_SESSIONS : "holds refresh sessions"
    USERS ||--o{ USER_ROLES : "assigned"
    ROLES ||--o{ USER_ROLES : "grants"
    USERS ||--o{ GROUP_MEMBERSHIPS : "belongs to"
    GROUPS ||--o{ GROUP_MEMBERSHIPS : "contains"

    ACCESS_POLICIES ||--o{ DOCUMENT_PERMISSIONS : "governs"
    DOCUMENTS ||--o{ DOCUMENT_PERMISSIONS : "protected by"
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : "versioned as"
    DOCUMENT_VERSIONS ||--o| PARSE_REPORTS : "quality gated by"
    DOCUMENT_VERSIONS ||--o{ PARSE_OVERRIDES : "corrected by"
    DOCUMENT_VERSIONS ||--o{ TABLE_ARTIFACTS : "extracts"
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : "segmented into"
    DOCUMENT_CHUNKS ||--o{ CHUNK_EMBEDDINGS : "embedded per index"
    INDEX_VERSIONS ||--o{ CHUNK_EMBEDDINGS : "versions"

    DOCUMENT_VERSIONS ||--o{ CONFLICT_RECORDS : "involved in"
    CONFLICT_RECORDS ||--o| PRECEDENCE_OVERRIDES : "resolved by"

    USERS ||--o{ CONVERSATIONS : "owns"
    CONVERSATIONS ||--o{ MESSAGES : "contains"
    MESSAGES ||--o{ MESSAGE_CITATIONS : "cites"
    MESSAGES ||--o{ FEEDBACK : "receives"
    MESSAGES ||--o| ANSWER_REVIEWS : "reviewed in"
    ANSWER_REVIEWS ||--o| INCIDENTS : "escalates to"
    ANSWER_REVIEWS ||--o| GOLDEN_CASES : "promotes to"
    EVALUATION_RUNS ||--o{ EVALUATION_RESULTS : "records"
```

---

## 2. Complete Table Catalog (30 Tables)

All primary keys are `UUID` (`uuidv7` / `gen_random_uuid()`), all timestamps are `TIMESTAMPTZ` in UTC, and all tenant-partitioned entities carry `workspace_scope VARCHAR(16) NOT NULL CHECK (workspace_scope IN ('live', 'demo'))`.

### 2.1 Identity, Auth & Authorization (`8` tables)
1. `users`: `id`, `workspace_scope`, `email` (unique per scope), `password_hash` (`Argon2id`), `full_name`, `is_active`, `is_demo_persona`, `persona_label`, `failed_login_attempts`, `locked_until`, `acl_epoch` (`BIGINT DEFAULT 1`), `created_at`, `updated_at`.
2. `auth_sessions`: `id`, `user_id` (FK), `refresh_token_hash` (SHA-256), `jti` (UUID), `ip_address`, `user_agent`, `expires_at`, `revoked_at`, `created_at`.
3. `departments`: `id`, `workspace_scope`, `code` (`HR`, `OPS`, `ENG`, `FIN`, `SALES`), `name`, `hr_contact_label`, `hr_contact_email`.
4. `roles`: `id`, `code` (`employee`, `manager`, `hr_personnel`, `operations_personnel`, `admin`, `document_owner`, `reviewer`), `name`, `description`.
5. `user_roles`: `user_id` (FK), `role_id` (FK), `assigned_by`, `assigned_at` (PK: `user_id, role_id`).
6. `groups` & `group_memberships`: Synchronized organizational security groups (`all-employees`, `people-managers`, `hr-confidential`, `ops-procurement`, `country-ng`, `country-gb`, `country-us`).
7. `user_attribute_snapshots`: `user_id` (PK/FK), `workspace_scope`, `department_code`, `grade` (`L1`–`L6`), `employee_category` (`permanent`, `contract`), `legal_entity`, `country` (`NG`, `GB`, `US`), `manager_user_id`, `employment_status` (`active`, `terminated`, `on_leave`), `source_system`, `synced_at`.
8. `access_policies` & `break_glass_grants`:
   - `access_policies`: `id`, `workspace_scope`, `slug`, `name`, `allow_roles` (`TEXT[]`), `allow_groups` (`TEXT[]`), `attribute_rules` (`JSONB`), `deny_rules` (`JSONB`), `is_public_all_employees` (`BOOLEAN`), `acl_version` (`INT DEFAULT 1`), `last_reviewed_at`, `owner_id`.
   - `break_glass_grants`: `id`, `user_id`, `approved_by_id`, `access_policy_id`, `reason`, `expires_at`, `revoked_at`, `created_at` (`CHECK (user_id <> approved_by_id)`).

### 2.2 Document Lifecycle, Parsing, Tables & Vectors (`10` tables)
9. `documents`: `id`, `workspace_scope`, `slug`, `title`, `department_code`, `domain` (`hr`, `operations`), `document_type` (`statutory`, `policy`, `procedure`, `guideline`, `faq`), `authority_tier` (`SMALLINT CHECK 1..5`), `is_exception_or_supplement` (`BOOLEAN DEFAULT FALSE`), `high_stakes_eligible` (`BOOLEAN DEFAULT FALSE`), `owner_id` (FK), `active_version_id` (nullable FK), `created_at`, `updated_at`.
10. `document_permissions`: `document_id` (FK), `access_policy_id` (FK), `assigned_by`, `assigned_at`.
11. `document_versions`: `id`, `workspace_scope`, `document_id` (FK), `version_number` (`VARCHAR(32)`), `status` (`DRAFT`, `PENDING_APPROVAL`, `APPROVED`, `ACTIVE`, `SUPERSEDED`, `EXPIRED`, `ARCHIVED`), `file_checksum_sha256`, `mime_type`, `original_filename`, `storage_key`, `file_size_bytes`, `page_count`, `applicability` (`JSONB`: `entities`, `countries`, `employee_categories`, `grades`, `departments`), `effective_date` (`DATE`), `expiry_date` (`DATE`), `supersedes_version_id` (nullable self-FK), `uploaded_by_id` (FK), `approved_by_id` (nullable FK), `approved_at`, `activated_at`, `parser_version`, `parse_quality_score` (`NUMERIC(4,3)`), `created_at` (`CHECK (approved_by_id IS NULL OR approved_by_id <> uploaded_by_id)`).
12. `ingestion_jobs`: `id`, `workspace_scope`, `document_version_id` (FK), `celery_task_id`, `stage` (`validating`, `scanning`, `parsing`, `quality_gate`, `chunking`, `embedding`, `indexing`, `completed`, `failed`), `error_code`, `error_detail`, `attempt_count`, `started_at`, `completed_at`.
13. `parse_reports`: `id`, `document_version_id` (unique FK), `extracted_pages`, `text_coverage_ratio`, `heading_detection_rate`, `table_count`, `min_table_confidence`, `ocr_used` (`BOOLEAN`), `ocr_confidence`, `entitlement_tables_verified` (`BOOLEAN`), `passed_gate` (`BOOLEAN`), `warnings` (`JSONB`), `instruction_injection_flags` (`JSONB`), `created_at`.
14. `parse_overrides`: `id`, `document_version_id` (FK), `target_type` (`heading`, `section`, `table_cell`, `footnote`), `target_locator` (`JSONB`), `override_payload` (`JSONB`), `reviewer_id` (FK), `created_at`.
15. `table_artifacts`: `id`, `workspace_scope`, `document_version_id` (FK), `table_index`, `page_number`, `caption`, `headers_json` (`JSONB`), `rows_json` (`JSONB`), `footnotes_json` (`JSONB`), `markdown_repr` (`TEXT`), `is_entitlement_bearing` (`BOOLEAN`), `confidence_score` (`NUMERIC(4,3)`), `verified_by_id` (nullable FK), `verified_at`.
16. `document_chunks`: `id`, `workspace_scope`, `document_id` (FK), `document_version_id` (FK), `table_artifact_id` (nullable FK), `chunk_type` (`text`, `table_row`, `table`, `table_group`, `list`, `procedure`), `chunk_index`, `section_title`, `heading_path` (`TEXT[]`), `page_number`, `display_content` (`TEXT`), `embedded_content` (`TEXT`), `search_tsv` (`TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', embedded_content)) STORED`), `token_count`, `authority_tier` (`SMALLINT`), `is_exception_or_supplement` (`BOOLEAN`), `high_stakes_eligible` (`BOOLEAN`), `applicability` (`JSONB`), `access_policy_id` (FK), `acl_version` (`INT`), `version_status` (`VARCHAR(24)`), `effective_date` (`DATE`), `expiry_date` (`DATE`), `created_at`.
17. `index_versions`: `id`, `workspace_scope`, `name`, `embedding_provider`, `embedding_model`, `dimensions` (`INT`), `chunker_version`, `parser_version`, `is_active` (`BOOLEAN`), `activated_at`, `created_at`.
18. `chunk_embeddings`: `id`, `workspace_scope`, `chunk_id` (FK), `index_version_id` (FK), `embedding` (`VECTOR(768)`), `model_id`, `created_at` (`UNIQUE (chunk_id, index_version_id)`).

### 2.3 Policy Authority, Conflicts & Glossary (`3` tables)
19. `conflict_records`: `id`, `workspace_scope`, `subject_summary`, `domain`, `doc_version_a_id` (FK), `chunk_a_id` (nullable FK), `doc_version_b_id` (FK), `chunk_b_id` (nullable FK), `detected_at_stage` (`ingestion`, `query`), `status` (`open`, `resolved`, `accepted_exception`), `owner_id` (FK), `due_date`, `resolution_note`, `resolved_at`, `created_at`.
20. `precedence_overrides`: `id`, `workspace_scope`, `conflict_record_id` (FK), `winning_doc_version_id` (FK), `losing_doc_version_id` (FK), `applicability_scope` (`JSONB`), `rationale`, `approved_by_id` (FK), `is_active` (`BOOLEAN`), `created_at`.
21. `glossary_terms`: `id`, `workspace_scope`, `term`, `acronym`, `synonyms` (`TEXT[]`), `canonical_expansion`, `domain`, `owner_id` (FK), `version` (`INT`), `is_active` (`BOOLEAN`).

### 2.4 Conversations, Verification, Review & Incidents (`5` tables)
22. `conversations`: `id`, `workspace_scope`, `user_id` (FK), `title`, `summary_cache` (`TEXT`), `is_archived` (`BOOLEAN`), `deleted_at`, `created_at`, `updated_at`.
23. `messages`: `id`, `workspace_scope`, `conversation_id` (FK), `role` (`user`, `assistant`), `content` (`TEXT`), `rewritten_query` (`TEXT`), `question_class` (`informational`, `personal_data`, `high_stakes`, `out_of_domain`, `adversarial`), `classifier_confidence` (`NUMERIC(4,3)`), `response_status` (`answered`, `clarification_needed`, `abstained`, `conflict`, `restricted`, `refused`), `evidence_sufficient` (`BOOLEAN`), `assumptions` (`JSONB`), `notices` (`JSONB`), `verifier_report` (`JSONB`), `index_version_id` (nullable FK), `prompt_version` (`VARCHAR(32)`), `model_id` (`VARCHAR(64)`), `input_tokens` (`INT`), `output_tokens` (`INT`), `latency_ms` (`INT`), `trace_id` (`VARCHAR(64)`), `created_at`.
24. `message_citations`: `id`, `message_id` (FK), `chunk_id` (FK), `document_id` (FK), `document_version_id` (FK), `citation_label`, `section_title`, `page_number`, `rank_position`, `rerank_score`.
25. `feedback`: `id`, `workspace_scope`, `message_id` (FK), `user_id` (FK), `rating` (`helpful`, `not_helpful`), `flag_reason`, `comment`, `escalated_to_hr` (`BOOLEAN`), `consent_to_share_identity` (`BOOLEAN`), `created_at`.
26. `answer_reviews` & `incidents`:
    - `answer_reviews`: `id`, `workspace_scope`, `message_id` (unique FK), `source` (`user_flag`, `high_stakes_sample`, `random_sample`, `escalation`), `masked_requester_code`, `revealed_user_id` (nullable FK — populated only when `consent_to_share_identity = true`), `assigned_domain`, `status` (`pending`, `in_review`, `resolved`), `verdict` (`correct`, `partially_correct`, `wrong`, `unsafe`), `root_cause` (`document_error`, `parse_error`, `chunk_or_retrieval_miss`, `ranking_error`, `conflict`, `missing_attribute`, `generation_error`, `permission_error`), `remediation_action`, `reviewer_id` (nullable FK), `promoted_golden_case_id` (nullable FK), `reviewed_at`, `created_at`.
    - `incidents`: `id`, `workspace_scope`, `severity` (`S1`, `S2`, `S3`, `S4`), `category` (`wrong_answer`, `security_exposure`, `sync_drift`, `availability`), `title`, `answer_review_id` (nullable FK), `kill_switch_activated` (`VARCHAR(128)`), `owner_id` (FK), `status` (`open`, `contained`, `pir_pending`, `closed`), `pir_summary`, `opened_at`, `closed_at`.

### 2.5 Evaluation, Feature Flags, Sync & Audit (`4` tables)
27. `golden_cases` & `golden_case_versions`: `id`, `workspace_scope`, `case_code` (e.g., `GC-R0-001`), `split` (`dev`, `locked_test`), `category`, `domain`, `severity_if_wrong` (`S1`–`S4`), `user_profile` (`JSONB`), `conversation_history` (`JSONB`), `question`, `expected_behavior` (`answer`, `clarify`, `abstain`, `conflict`, `refuse`, `route_hris`), `expected_exact_values` (`JSONB`), `expected_evidence_anchors` (`JSONB`: list of `{doc_slug, section, anchor_text}`), `dependent_doc_slugs` (`TEXT[]`), `is_stale` (`BOOLEAN DEFAULT FALSE`), `author`, `validator_one`, `validator_two`, `validated_at`, `version` (`INT`).
28. `evaluation_runs` & `evaluation_results`: Stores full suite scores (`recall_at_5`, `mrr`, `ndcg_at_5`, `faithfulness`, `citation_correctness`, `table_exact_match`, `abstention_accuracy`, `high_stakes_recall`, `unsupported_numbers_count`, `unauthorized_retrievals_count`, `passed_gate`) and per-case outcomes.
29. `feature_flags`: `key` (PK), `workspace_scope`, `is_enabled` (`BOOLEAN`), `flag_type` (`release_slice`, `kill_switch_global`, `kill_switch_topic`, `kill_switch_doc`, `capability`), `scope_filter` (`JSONB`), `description`, `owner`, `removal_date`, `updated_by`, `updated_at`.
30. `sync_runs` & `audit_logs`:
    - `sync_runs`: `id`, `workspace_scope`, `source` (`hris_sync`, `nightly_reconciliation`), `users_checked`, `drift_count`, `stale_count`, `status`, `started_at`, `completed_at`.
    - `audit_logs`: `id`, `workspace_scope`, `event_type`, `actor_user_id`, `actor_role`, `target_type`, `target_id`, `correlation_id`, `ip_address`, `metadata_json` (`JSONB`), `created_at` (Append-only trigger forbids `UPDATE`/`DELETE`).

---

## 3. High-Performance Indexes & PostgreSQL RLS

### 3.1 Critical Indexes
```sql
-- 1. HNSW Cosine Similarity Index per Embedding Table
CREATE INDEX idx_chunk_embeddings_hnsw
    ON chunk_embeddings USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);

-- 2. Full-Text Search GIN Index
CREATE INDEX idx_document_chunks_tsv
    ON document_chunks USING gin (search_tsv);

-- 3. Partial Composite Index for Active Access-Aware Retrieval
CREATE INDEX idx_chunks_active_lookup
    ON document_chunks (workspace_scope, access_policy_id, effective_date)
    WHERE version_status = 'ACTIVE';

-- 4. JSONB Applicability GIN Index
CREATE INDEX idx_chunks_applicability_gin
    ON document_chunks USING gin (applicability jsonb_path_ops);
```

### 3.2 PostgreSQL Row-Level Security (Defense-in-Depth)
Every database transaction checkout sets session-scoped GUC parameters (`SET LOCAL app.workspace_scope = ...`, `SET LOCAL app.allowed_policy_ids = ...`, `SET LOCAL app.user_id = ...`):

```sql
ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;

CREATE POLICY chunks_scope_and_acl_isolation ON document_chunks
    FOR SELECT
    USING (
        workspace_scope = current_setting('app.workspace_scope', true)
        AND (
            current_setting('app.bypass_rls_for_ingestion_worker', true) = 'true'
            OR access_policy_id = ANY (
                string_to_array(current_setting('app.allowed_policy_ids', true), ',')::uuid[]
            )
        )
    );

ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;

CREATE POLICY conversations_owner_only ON conversations
    FOR ALL
    USING (
        workspace_scope = current_setting('app.workspace_scope', true)
        AND user_id = current_setting('app.user_id', true)::uuid
    );
```
