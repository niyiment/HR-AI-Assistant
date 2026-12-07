"""API v1 Routers — Health, Email/Password Auth, Dual-Mode Switcher & Admin Flags."""

from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from app.api.deps import (
    get_auth_service,
    get_authenticated_token_meta,
    get_current_context,
    get_feature_flag_service,
    require_roles,
)
from app.api.v1.schemas import (
    AuthTokenResponse,
    DemoPersonaItem,
    FeatureFlagItem,
    LoginRequest,
    RegisterRequest,
    UpdateFeatureFlagRequest,
    UserProfileResponse,
    WorkspaceSwitchRequest,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError
from app.core.flags import FeatureFlagService
from app.modules.auth.service import AuthorizationContext, AuthService, IssuedTokenBundle

api_v1_router = APIRouter()


def _ctx_to_profile(ctx: AuthorizationContext) -> UserProfileResponse:
    return UserProfileResponse(
        authenticated_user_id=str(ctx.authenticated_user_id),
        effective_user_id=str(ctx.effective_user_id),
        email=ctx.email,
        full_name=ctx.full_name,
        workspace_scope=ctx.workspace_scope,
        is_demo_mode=ctx.is_demo_mode,
        demo_persona_key=ctx.demo_persona_key,
        demo_persona_label=ctx.demo_persona_label,
        roles=list(ctx.roles),
        groups=list(ctx.groups),
        acl_epoch=ctx.acl_epoch,
        country=ctx.country,
        legal_entity=ctx.legal_entity,
        grade=ctx.grade,
        employee_category=ctx.employee_category,
        department_code=ctx.department_code,
        snapshot_is_stale=ctx.snapshot_is_stale,
        satisfied_access_policy_count=len(ctx.satisfied_access_policy_ids),
    )


def _set_refresh_cookie(response: Response, bundle: IssuedTokenBundle, settings: Settings) -> None:
    max_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=bundle.raw_refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/api/v1",
    )


@api_v1_router.get("/health", tags=["system"])
async def health_check(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }


@api_v1_router.post(
    "/auth/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["auth"],
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    bundle = await auth_service.register_live_user(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        country=payload.country,
        grade=payload.grade,
        employee_category=payload.employee_category,
        department_code=payload.department_code,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, bundle, settings)
    return AuthTokenResponse(
        access_token=bundle.access_token,
        expires_at=bundle.access_expires_at,
        profile=_ctx_to_profile(bundle.context),
    )


@api_v1_router.post("/auth/login", response_model=AuthTokenResponse, tags=["auth"])
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    bundle = await auth_service.login_with_email_password(
        email=payload.email,
        password=payload.password,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, bundle, settings)
    return AuthTokenResponse(
        access_token=bundle.access_token,
        expires_at=bundle.access_expires_at,
        profile=_ctx_to_profile(bundle.context),
    )


@api_v1_router.post("/auth/refresh", response_model=AuthTokenResponse, tags=["auth"])
async def refresh_session(
    request: Request,
    response: Response,
    hr_ai_refresh_token: str | None = Cookie(default=None),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    if not hr_ai_refresh_token:
        raise AuthenticationError("Missing HttpOnly refresh token cookie.")
    bundle = await auth_service.rotate_refresh_token(
        raw_refresh_token=hr_ai_refresh_token,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, bundle, settings)
    return AuthTokenResponse(
        access_token=bundle.access_token,
        expires_at=bundle.access_expires_at,
        profile=_ctx_to_profile(bundle.context),
    )


@api_v1_router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def logout(
    response: Response,
    hr_ai_refresh_token: str | None = Cookie(default=None),
    meta: tuple[AuthorizationContext, str, int] = Depends(get_authenticated_token_meta),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> None:
    ctx, jti, exp = meta
    await auth_service.logout(
        current_jti=jti,
        current_exp=exp,
        raw_refresh_token=hr_ai_refresh_token,
        actor_user_id=ctx.authenticated_user_id,
        workspace_scope=ctx.workspace_scope,
    )
    response.delete_cookie(key=settings.auth_cookie_name, path="/api/v1")


@api_v1_router.get("/auth/me", response_model=UserProfileResponse, tags=["auth"])
async def get_me(
    ctx: AuthorizationContext = Depends(get_current_context),
) -> UserProfileResponse:
    return _ctx_to_profile(ctx)


@api_v1_router.get(
    "/workspace/demo-personas",
    response_model=list[DemoPersonaItem],
    tags=["workspace"],
)
async def list_demo_personas(
    _ctx: AuthorizationContext = Depends(get_current_context),
    auth_service: AuthService = Depends(get_auth_service),
) -> list[DemoPersonaItem]:
    rows = await auth_service.list_demo_personas()
    return [DemoPersonaItem(**row) for row in rows]


@api_v1_router.post(
    "/workspace/mode",
    response_model=AuthTokenResponse,
    tags=["workspace"],
)
async def switch_workspace_mode(
    payload: WorkspaceSwitchRequest,
    request: Request,
    response: Response,
    hr_ai_refresh_token: str | None = Cookie(default=None),
    meta: tuple[AuthorizationContext, str, int] = Depends(get_authenticated_token_meta),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    ctx, jti, exp = meta
    bundle = await auth_service.switch_workspace_mode(
        authenticated_user_id=ctx.authenticated_user_id,
        target_scope=payload.workspace_scope,
        demo_persona_key=payload.demo_persona_key,
        current_jti=jti,
        current_exp=exp,
        raw_refresh_token=hr_ai_refresh_token,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, bundle, settings)
    return AuthTokenResponse(
        access_token=bundle.access_token,
        expires_at=bundle.access_expires_at,
        profile=_ctx_to_profile(bundle.context),
    )


@api_v1_router.get(
    "/admin/feature-flags",
    response_model=list[FeatureFlagItem],
    tags=["admin"],
)
async def list_feature_flags(
    ctx: AuthorizationContext = Depends(require_roles("admin")),
    flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> list[FeatureFlagItem]:
    flags = await flag_service.list_flags(ctx.workspace_scope)
    return [
        FeatureFlagItem(
            key=f.key,
            workspace_scope=f.workspace_scope,
            is_enabled=f.is_enabled,
            flag_type=f.flag_type,
            description=f.description,
            owner=f.owner,
            updated_by=f.updated_by,
            updated_at=f.updated_at,
        )
        for f in flags
    ]


@api_v1_router.put(
    "/admin/feature-flags/{flag_key:path}",
    response_model=FeatureFlagItem,
    tags=["admin"],
)
async def update_feature_flag(
    flag_key: str,
    payload: UpdateFeatureFlagRequest,
    ctx: AuthorizationContext = Depends(require_roles("admin")),
    flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> FeatureFlagItem:
    updated = await flag_service.set_flag_state(
        key=flag_key,
        workspace_scope=ctx.workspace_scope,
        is_enabled=payload.is_enabled,
        actor_user_id=ctx.authenticated_user_id,
        actor_email=ctx.email,
        reason=payload.reason,
    )
    return FeatureFlagItem(
        key=updated.key,
        workspace_scope=updated.workspace_scope,
        is_enabled=updated.is_enabled,
        flag_type=updated.flag_type,
        description=updated.description,
        owner=updated.owner,
        updated_by=updated.updated_by,
        updated_at=updated.updated_at,
    )
