"""Feature Flags & Emergency Kill Switch Service (Section 4.6 & 11.5)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import WorkspaceScope
from app.core.exceptions import KillSwitchActiveError, ResourceNotFoundError
from app.infrastructure.cache import AsyncKeyValueStore
from app.infrastructure.models import FeatureFlag
from app.modules.audit.service import record_audit_event


class FeatureFlagService:
    def __init__(self, session: AsyncSession, cache: AsyncKeyValueStore) -> None:
        self._session = session
        self._cache = cache

    def _cache_key(self, workspace_scope: str, key: str) -> str:
        return f"ff:{workspace_scope}:{key}"

    async def is_enabled(
        self, key: str, workspace_scope: WorkspaceScope, default: bool = False
    ) -> bool:
        ck = self._cache_key(workspace_scope, key)
        cached = await self._cache.get(ck)
        if cached is not None:
            return str(cached) == "1"

        flag = await self._session.scalar(
            select(FeatureFlag).where(
                FeatureFlag.workspace_scope == workspace_scope,
                FeatureFlag.key == key,
            )
        )
        enabled = bool(flag.is_enabled) if flag is not None else default
        await self._cache.set(ck, "1" if enabled else "0", ex=300)
        return enabled

    async def assert_assistant_operational(
        self, workspace_scope: WorkspaceScope, topic: str | None = None
    ) -> None:
        """Raise RFC 9457 503 with human HR contact if global or topic kill switch is active."""
        if await self.is_enabled("kill_switch.global", workspace_scope, default=False):
            raise KillSwitchActiveError(
                "The HR & Operations AI Assistant is temporarily paused by administrator control. "
                "Please contact the HR Service Desk directly."
            )
        if topic and await self.is_enabled(
            f"kill_switch.topic.{topic}", workspace_scope, default=False
        ):
            raise KillSwitchActiveError(
                f"Automated policy responses for topic '{topic}' are temporarily paused for HR review. "
                "Please contact the HR Service Desk directly."
            )

    async def list_flags(self, workspace_scope: WorkspaceScope) -> list[FeatureFlag]:
        return list(
            (
                await self._session.scalars(
                    select(FeatureFlag)
                    .where(FeatureFlag.workspace_scope == workspace_scope)
                    .order_by(FeatureFlag.key)
                )
            ).all()
        )

    async def set_flag_state(
        self,
        *,
        key: str,
        workspace_scope: WorkspaceScope,
        is_enabled: bool,
        actor_user_id: uuid.UUID,
        actor_email: str,
        reason: str = "",
    ) -> FeatureFlag:
        flag = await self._session.scalar(
            select(FeatureFlag).where(
                FeatureFlag.workspace_scope == workspace_scope,
                FeatureFlag.key == key,
            )
        )
        if flag is None:
            raise ResourceNotFoundError(f"Feature flag '{key}' not found in scope '{workspace_scope}'.")

        previous = flag.is_enabled
        flag.is_enabled = is_enabled
        flag.updated_by = actor_email
        await self._cache.set(
            self._cache_key(workspace_scope, key), "1" if is_enabled else "0", ex=300
        )

        event_meta: dict[str, Any] = {
            "flag_key": key,
            "previous": previous,
            "new": is_enabled,
            "reason": reason,
        }
        await record_audit_event(
            self._session,
            workspace_scope=workspace_scope,
            event_type="FEATURE_FLAG_UPDATED",
            target_type="feature_flag",
            target_id=key,
            actor_user_id=actor_user_id,
            metadata=event_meta,
        )
        await self._session.commit()
        return flag
