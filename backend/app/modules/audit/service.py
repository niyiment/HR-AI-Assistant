"""Append-Only Security & Operational Audit Service (Section 12.7)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.telemetry import get_correlation_id
from app.infrastructure.models import AuditLog


async def record_audit_event(
    session: AsyncSession,
    *,
    workspace_scope: str,
    event_type: str,
    target_type: str,
    target_id: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_role: str | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        workspace_scope=workspace_scope,
        event_type=event_type,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        target_type=target_type,
        target_id=target_id,
        correlation_id=get_correlation_id(),
        ip_address=ip_address,
        metadata_json=metadata or {},
    )
    session.add(entry)
    await session.flush()
    return entry
