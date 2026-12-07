# ADR-001: PostgreSQL 16 + `pgvector` (HNSW) vs. Dedicated Vector Database

- **Status:** Approved
- **Owner:** Engineering Lead
- **Review Date:** Quarterly / Upon Section 18.6 Scale Trigger

## Context
The assistant requires transactional consistency across document versions, access policies (`access_policy_id`, `acl_version`), applicability JSONB attributes, full-text keyword indexes, and vector embeddings. Using a separate vector store introduces dual-write drift risks where an access revocation or document deactivation updates PostgreSQL before the external vector store, creating a security window for unauthorized retrieval.

## Alternatives Considered
1. **PostgreSQL 16 + `pgvector` (HNSW) + Native FTS (`tsvector`/GIN)** in a single ACID database.
2. **PostgreSQL + Qdrant / Pinecone / Weaviate** dual-store architecture.

## Decision
Use **PostgreSQL 16 with `pgvector`** (`HNSW` cosine index) and native PostgreSQL Full-Text Search (`GIN` on `tsvector`), reinforced by partial indexes on active/effective versions and PostgreSQL Row-Level Security (RLS).

## Consequences & Implementation Implications
- **Zero ACL Drift:** Document activation, rollback, and access policy edits commit atomically in a single ACID transaction.
- **Pre-Filtering Inside Retrieval:** SQL `WHERE` clauses filter `workspace_scope`, `access_policy_id`, `effective_date`, `expiry_date`, and JSONB applicability dimensions *during* candidate retrieval.
- **Scale Envelope:** At `768` dimensions, 800,000 chunks (20,000-employee Large tier) require ~5.9 GB of HNSW index RAM—well within a single 32 GB PostgreSQL instance.
- **Re-evaluation Trigger:** Revisit only if active vectors exceed 5 million or retrieval p95 exceeds 250 ms after HNSW `ef_search` and partial-index tuning.
