"""FastAPI Dependency Injection — Auth, RBAC Guard, Feature Flags & Services."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.flags import FeatureFlagService
from app.infrastructure.cache import RevocationStore, get_redis_client
from app.infrastructure.database import get_db_session
from app.modules.auth.service import AuthorizationContext, AuthService


def get_revocation_store() -> RevocationStore:
    return RevocationStore(get_redis_client())


def get_auth_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    revocation: RevocationStore = Depends(get_revocation_store),
) -> AuthService:
    return AuthService(session=session, settings=settings, revocation_store=revocation)


def get_feature_flag_service(
    session: AsyncSession = Depends(get_db_session),
) -> FeatureFlagService:
    return FeatureFlagService(session=session, cache=get_redis_client())


async def get_authenticated_token_meta(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> tuple[AuthorizationContext, str, int]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("Missing Bearer access token in Authorization header.")
    raw_token = authorization.split(" ", 1)[1].strip()
    if not raw_token:
        raise AuthenticationError("Empty Bearer access token.")
    return await auth_service.authenticate_bearer_token(raw_token)


async def get_current_context(
    meta: tuple[AuthorizationContext, str, int] = Depends(get_authenticated_token_meta),
) -> AuthorizationContext:
    return meta[0]


def require_roles(*allowed_roles: str) -> Callable[..., Awaitable[AuthorizationContext]]:
    allowed_set = set(allowed_roles)

    async def _guard(
        ctx: AuthorizationContext = Depends(get_current_context),
    ) -> AuthorizationContext:
        if not allowed_set.intersection(ctx.roles):
            raise PermissionDeniedError(
                f"Operation requires one of roles: {', '.join(sorted(allowed_set))}."
            )
        return ctx

    return _guard
