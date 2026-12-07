"""Foundation ORM Models — Identity, RBAC/ABAC, Feature Flags & Append-Only Audit Logs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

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
