"""Pydantic Request & Response Schemas for Auth, Workspace Mode & Feature Flags."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field

from app.core.config import WorkspaceScope


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    country: str = Field(default="NG", min_length=2, max_length=4)
    grade: str = Field(default="L3", pattern=r"^L[1-6]$")
    employee_category: str = Field(default="permanent", pattern=r"^(permanent|contract)$")
    department_code: str = Field(default="HR", min_length=2, max_length=16)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class WorkspaceSwitchRequest(BaseModel):
    workspace_scope: WorkspaceScope
    demo_persona_key: str | None = None


class UserProfileResponse(BaseModel):
    authenticated_user_id: str
    effective_user_id: str
    email: str
    full_name: str
    workspace_scope: WorkspaceScope
    is_demo_mode: bool
    demo_persona_key: str | None
    demo_persona_label: str | None
    roles: list[str]
    groups: list[str]
    acl_epoch: int
    country: str | None
    legal_entity: str | None
    grade: str | None
    employee_category: str | None
    department_code: str | None
    snapshot_is_stale: bool
    satisfied_access_policy_count: int


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    profile: UserProfileResponse


class DemoPersonaItem(BaseModel):
    persona_key: str
    email: str
    full_name: str
    label: str
    roles: list[str]
    country: str | None
    grade: str | None
    employee_category: str | None
    department_code: str | None


class FeatureFlagItem(BaseModel):
    key: str
    workspace_scope: str
    is_enabled: bool
    flag_type: str
    description: str
    owner: str
    updated_by: str | None
    updated_at: datetime


class UpdateFeatureFlagRequest(BaseModel):
    is_enabled: bool
    reason: str = Field(default="", max_length=500)


class DocumentSummaryItem(BaseModel):
    document_id: str
    slug: str
    doc_code: str
    title: str
    domain: str
    department_code: str
    document_type: str
    authority_tier: int
    is_exception_or_supplement: bool
    high_stakes_eligible: bool
    access_policy_slug: str
    version_number: str
    status: str
    effective_date: str | None
    page_count: int
    parse_quality_score: float
    parse_warnings: list[str]


class ChatRequest(BaseModel):
    message: str = Field(min_length=2, max_length=4000)
    conversation_id: str | None = None
    stream: bool = False


class CitationItem(BaseModel):
    chunk_id: str
    document_id: str
    document_version_id: str
    doc_code: str
    title: str
    version: str
    section: str
    page: int
    snippet: str
    score: float


class ChatResponsePayload(BaseModel):
    message_id: str
    conversation_id: str
    answer: str
    citations: list[CitationItem]
    status: str
    question_class: str
    evidence_sufficient: bool
    assumptions: dict[str, str | None]
    notices: list[str]
    human_contact: dict[str, str]
    verifier_passed: bool
    latency_ms: int


class ConversationSummaryItem(BaseModel):
    conversation_id: str
    title: str
    updated_at: str


class ConversationMessageItem(BaseModel):
    message_id: str
    role: str
    content: str
    status: str | None
    question_class: str | None
    evidence_sufficient: bool
    assumptions: dict[str, Any]
    notices: list[str]
    created_at: str
    citations: list[dict[str, Any]]
