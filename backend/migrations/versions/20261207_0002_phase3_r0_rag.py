"""Phase 3 (R0) Documents, Chunks, pgvector HNSW, FTS GIN, Conversations & Evaluation tables.

Revision ID: 20261207_0002
Revises: 20261207_0001
Create Date: 2026-12-07 15:50:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "20261207_0002"
down_revision = "20261207_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    embedding_col_type: sa.types.TypeEngine[object] = (
        Vector(768) if is_postgres else sa.JSON()
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("slug", sa.String(128), nullable=False),
        sa.Column("doc_code", sa.String(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("department_code", sa.String(32), nullable=False),
        sa.Column("domain", sa.String(32), nullable=False),
        sa.Column("document_type", sa.String(32), nullable=False),
        sa.Column("authority_tier", sa.SmallInteger(), nullable=False, server_default="3"),
        sa.Column("is_exception_or_supplement", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("high_stakes_eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("access_policy_id", sa.Uuid(), sa.ForeignKey("access_policies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("active_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_scope", "slug", name="uq_documents_scope_slug"),
        sa.CheckConstraint("authority_tier BETWEEN 1 AND 5", name="ck_documents_valid_authority_tier"),
    )
    op.create_index("ix_documents_workspace_scope", "documents", ["workspace_scope"])
    op.create_index("ix_documents_access_policy_id", "documents", ["access_policy_id"])

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("file_checksum_sha256", sa.String(64), nullable=False),
        sa.Column("mime_type", sa.String(128), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("applicability", sa.JSON(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("supersedes_version_id", sa.Uuid(), sa.ForeignKey("document_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("parser_version", sa.String(32), nullable=False, server_default="r0.1"),
        sa.Column("parse_quality_score", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("parse_warnings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "version_number", name="uq_doc_versions_doc_ver"),
    )
    op.create_index("ix_document_versions_status", "document_versions", ["status"])
    op.create_index("ix_document_versions_checksum", "document_versions", ["file_checksum_sha256"])

    op.create_table(
        "index_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(64), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False, server_default="768"),
        sa.Column("chunker_version", sa.String(32), nullable=False, server_default="r0.1"),
        sa.Column("parser_version", sa.String(32), nullable=False, server_default="r0.1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_scope", "name", name="uq_index_versions_scope_name"),
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_type", sa.String(32), nullable=False, server_default="text"),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_title", sa.String(255), nullable=False),
        sa.Column("heading_path", sa.JSON(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("display_content", sa.Text(), nullable=False),
        sa.Column("embedded_content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("authority_tier", sa.SmallInteger(), nullable=False),
        sa.Column("is_exception_or_supplement", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("high_stakes_eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("applicability", sa.JSON(), nullable=False),
        sa.Column("access_policy_id", sa.Uuid(), sa.ForeignKey("access_policies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("acl_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("version_status", sa.String(32), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_chunks_scope_acl_status",
        "document_chunks",
        ["workspace_scope", "access_policy_id", "version_status", "effective_date"],
    )

    op.create_table(
        "chunk_embeddings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("index_version_id", sa.Uuid(), sa.ForeignKey("index_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("embedding", embedding_col_type, nullable=False),
        sa.Column("model_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("chunk_id", "index_version_id", name="uq_chunk_emb_chunk_index"),
    )

    if is_postgres:
        op.execute(
            """
            CREATE INDEX idx_chunk_embeddings_hnsw
            ON chunk_embeddings USING hnsw (embedding vector_cosine_ops)
            WITH (m = 16, ef_construction = 128);

            CREATE INDEX idx_document_chunks_fts
            ON document_chunks USING gin (to_tsvector('english', embedded_content));
            """
        )

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_conversations_scope_user", "conversations", ["workspace_scope", "user_id"])

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("rewritten_query", sa.Text(), nullable=True),
        sa.Column("question_class", sa.String(32), nullable=True),
        sa.Column("classifier_confidence", sa.Float(), nullable=True),
        sa.Column("response_status", sa.String(32), nullable=True),
        sa.Column("evidence_sufficient", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("assumptions", sa.JSON(), nullable=False),
        sa.Column("notices", sa.JSON(), nullable=False),
        sa.Column("verifier_report", sa.JSON(), nullable=False),
        sa.Column("index_version_id", sa.Uuid(), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("model_id", sa.String(64), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("trace_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])

    op.create_table(
        "message_citations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_title", sa.String(255), nullable=False),
        sa.Column("version_number", sa.String(32), nullable=False),
        sa.Column("section_title", sa.String(255), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("rank_position", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("score", sa.Float(), nullable=False, server_default="0.0"),
    )

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_scope", sa.String(16), nullable=False),
        sa.Column("split", sa.String(32), nullable=False),
        sa.Column("index_version_id", sa.Uuid(), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("total_cases", sa.Integer(), nullable=False),
        sa.Column("recall_at_5", sa.Float(), nullable=False),
        sa.Column("mrr_at_5", sa.Float(), nullable=False),
        sa.Column("ndcg_at_5", sa.Float(), nullable=False),
        sa.Column("citation_correctness", sa.Float(), nullable=False),
        sa.Column("exact_value_accuracy", sa.Float(), nullable=False),
        sa.Column("behavior_accuracy", sa.Float(), nullable=False),
        sa.Column("abstention_accuracy", sa.Float(), nullable=False),
        sa.Column("high_stakes_recall", sa.Float(), nullable=False),
        sa.Column("unauthorized_retrieval_count", sa.Integer(), nullable=False),
        sa.Column("passed_r0_gate", sa.Boolean(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("evaluation_runs")
    op.drop_table("message_citations")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("chunk_embeddings")
    op.drop_table("document_chunks")
    op.drop_table("index_versions")
    op.drop_table("document_versions")
    op.drop_table("documents")
