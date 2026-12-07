"""Foundation ORM Models — Identity, RBAC/ABAC, Feature Flags & Append-Only Audit Logs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.infrastructure.database import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "email", name="uq_users_scope_email"),
        CheckConstraint("workspace_scope IN ('live', 'demo')", name="valid_workspace_scope"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), default="live", nullable=False)
    email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo_persona: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    persona_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    persona_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acl_epoch: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)

    attribute_snapshot: Mapped[UserAttributeSnapshot | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    user_roles: Mapped[list[UserRole]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    group_memberships: Mapped[list[GroupMembership]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "auth_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    active_workspace_scope: Mapped[str] = mapped_column(String(16), default="live", nullable=False)
    active_demo_persona_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Department(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "code", name="uq_departments_scope_code"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    hr_contact_label: Mapped[str] = mapped_column(
        String(128), default="HR Service Desk", nullable=False
    )
    hr_contact_email: Mapped[str] = mapped_column(
        String(255), default="hr-servicedesk@vanguard-demo.example", nullable=False
    )


class Role(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped[User] = relationship(back_populates="user_roles")
    role: Mapped[Role] = relationship()


class Group(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "slug", name="uq_groups_scope_slug"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


class GroupMembership(Base):
    __tablename__ = "group_memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped[User] = relationship(back_populates="group_memberships")
    group: Mapped[Group] = relationship()


class UserAttributeSnapshot(Base):
    __tablename__ = "user_attribute_snapshots"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    department_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    grade: Mapped[str | None] = mapped_column(String(16), nullable=True)
    employee_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    legal_entity: Mapped[str | None] = mapped_column(String(64), nullable=True)
    country: Mapped[str | None] = mapped_column(String(8), nullable=True)
    employment_status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    source_system: Mapped[str] = mapped_column(String(64), default="hris_seed", nullable=False)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped[User] = relationship(back_populates="attribute_snapshot")


class AccessPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "access_policies"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "slug", name="uq_access_policies_scope_slug"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    allow_roles: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allow_groups: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    attribute_rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    deny_rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_public_all_employees: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acl_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    workspace_scope: Mapped[str] = mapped_column(String(16), primary_key=True, default="live")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_filter: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    owner: Mapped[str] = mapped_column(String(128), nullable=False)
    removal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class AuditLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "audit_logs"

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )


class EmbeddingVectorType(TypeDecorator[list[float]]):
    """Uses native `pgvector` `VECTOR(768)` on PostgreSQL and JSON array on SQLite tests."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimensions: int = 768) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dimensions))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: list[float] | None, dialect: Any) -> Any:
        if value is None:
            return None
        return [float(x) for x in value]

    def process_result_value(self, value: Any, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        return [float(x) for x in value]


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "slug", name="uq_documents_scope_slug"),
        CheckConstraint("authority_tier BETWEEN 1 AND 5", name="valid_authority_tier"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    doc_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    department_code: Mapped[str] = mapped_column(String(32), nullable=False)
    domain: Mapped[str] = mapped_column(String(32), nullable=False)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    authority_tier: Mapped[int] = mapped_column(SmallInteger, default=3, nullable=False)
    is_exception_or_supplement: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    high_stakes_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    access_policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("access_policies.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    access_policy: Mapped[AccessPolicy] = relationship()


class DocumentVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "version_number", name="uq_doc_versions_doc_ver"
        ),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    file_checksum_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    applicability: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    supersedes_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    parser_version: Mapped[str] = mapped_column(String(32), default="r0.1", nullable=False)
    parse_quality_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    parse_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="versions")
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document_version", cascade="all, delete-orphan"
    )


class IndexVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "index_versions"
    __table_args__ = (
        UniqueConstraint("workspace_scope", "name", name="uq_index_versions_scope_name"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(64), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, default=768, nullable=False)
    chunker_version: Mapped[str] = mapped_column(String(32), default="r0.1", nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), default="r0.1", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    activated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DocumentChunk(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_chunks"

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_type: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_title: Mapped[str] = mapped_column(String(255), nullable=False)
    heading_path: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    display_content: Mapped[str] = mapped_column(Text, nullable=False)
    embedded_content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    authority_tier: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_exception_or_supplement: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    high_stakes_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    applicability: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    access_policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("access_policies.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    acl_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    version_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document_version: Mapped[DocumentVersion] = relationship(back_populates="chunks")
    embeddings: Mapped[list[ChunkEmbedding]] = relationship(
        back_populates="chunk", cascade="all, delete-orphan"
    )


class ChunkEmbedding(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        UniqueConstraint("chunk_id", "index_version_id", name="uq_chunk_emb_chunk_index"),
    )

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    index_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("index_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVectorType(768), nullable=False)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    chunk: Mapped[DocumentChunk] = relationship(back_populates="embeddings")


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )


class Message(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "messages"

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    rewritten_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    question_class: Mapped[str | None] = mapped_column(String(32), nullable=True)
    classifier_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    evidence_sufficient: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    notices: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    verifier_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    index_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    citations: Mapped[list[MessageCitation]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
        order_by="MessageCitation.rank_position",
    )


class MessageCitation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "message_citations"

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    document_title: Mapped[str] = mapped_column(String(255), nullable=False)
    version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    section_title: Mapped[str] = mapped_column(String(255), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    snippet: Mapped[str] = mapped_column(Text, nullable=False)
    rank_position: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    message: Mapped[Message] = relationship(back_populates="citations")


class EvaluationRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation_runs"

    workspace_scope: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    split: Mapped[str] = mapped_column(String(32), nullable=False)
    index_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False)
    recall_at_5: Mapped[float] = mapped_column(Float, nullable=False)
    mrr_at_5: Mapped[float] = mapped_column(Float, nullable=False)
    ndcg_at_5: Mapped[float] = mapped_column(Float, nullable=False)
    citation_correctness: Mapped[float] = mapped_column(Float, nullable=False)
    exact_value_accuracy: Mapped[float] = mapped_column(Float, nullable=False)
    behavior_accuracy: Mapped[float] = mapped_column(Float, nullable=False)
    abstention_accuracy: Mapped[float] = mapped_column(Float, nullable=False)
    high_stakes_recall: Mapped[float] = mapped_column(Float, nullable=False)
    unauthorized_retrieval_count: Mapped[int] = mapped_column(Integer, nullable=False)
    passed_r0_gate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
