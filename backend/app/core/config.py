"""Externalized Application Configuration (Pydantic Settings v2)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WorkspaceScope = Literal["live", "demo"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "Enterprise HR & Operations AI Assistant"
    app_version: str = "0.2.0"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # Security & Authentication (ADR-008)
    jwt_secret_key: str = Field(
        default="dev-only-change-me-32-byte-minimum-secret-key-2026!",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    auth_cookie_name: str = "hr_ai_refresh_token"
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    max_failed_login_attempts: int = 5
    account_lockout_minutes: int = 15
    hr_snapshot_max_staleness_hours: int = 24

    # Database & Redis
    database_url: str = (
        "postgresql+asyncpg://hr_ai:hr_ai_dev_password@localhost:5432/hr_ai_assistant"
    )
    redis_url: str = "redis://localhost:6379/0"

    # Object Storage (MinIO / S3)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key_id: str = "minioadmin"
    s3_secret_access_key: str = "minioadmin_secret"
    s3_bucket_documents: str = "hr-ai-documents"
    s3_region: str = "us-east-1"

    # Google Gemini API (ADR-003 & ADR-004 — google-genai >= 3.5.0)
    gemini_api_key: str = ""
    gemini_primary_llm_model: str = "gemini-4-hydrogen"
    gemini_fallback_llm_model: str = "gemini-3.5-flash-lite"
    gemini_judge_llm_model: str = "gemini-4-argon"
    gemini_decision_model: str = "gemini-decision-1"
    gemini_embedding_model: str = "gemini-embedding-2"
    gemini_embedding_fallback_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768
    gemini_interactions_store: bool = False
    ai_request_timeout_seconds: float = 30.0

    # Reranking (ADR-005)
    rerank_provider: Literal["gemini_decision", "noop"] = "gemini_decision"

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    @model_validator(mode="after")
    def enforce_zero_retention_store_flag(self) -> Settings:
        """PIA GOV-002 Mandate: Gemini Interactions API store MUST remain False."""
        if self.gemini_interactions_store is not False:
            raise ValueError(
                "PIA GOV-002 violation: GEMINI_INTERACTIONS_STORE must be False "
                "to prevent server-side retention of policy excerpts and employee prompts."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
