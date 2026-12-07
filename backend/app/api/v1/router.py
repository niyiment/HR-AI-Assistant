"""API v1 Routers — Health, Email/Password Auth, Dual-Mode Switcher & Admin Flags."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Cookie, Depends, File, Form, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.deps import (
    get_auth_service,
    get_authenticated_token_meta,
    get_current_context,
    get_feature_flag_service,
    get_ingestion_service,
    get_rag_chat_service,
    require_roles,
)
from app.api.v1.schemas import (
    AuthTokenResponse,
    ChatRequest,
    ChatResponsePayload,
    CitationItem,
    ConversationMessageItem,
    ConversationSummaryItem,
    DemoPersonaItem,
    DocumentSummaryItem,
    FeatureFlagItem,
    LoginRequest,
    RegisterRequest,
    UpdateFeatureFlagRequest,
    UserProfileResponse,
    WorkspaceSwitchRequest,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.flags import FeatureFlagService
from app.modules.auth.service import AuthorizationContext, AuthService, IssuedTokenBundle
from app.modules.generation.service import RAGChatService
from app.modules.ingestion.service import DocumentIngestionService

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


def _locate_demo_corpus_dir() -> Path:
    candidates = [
        Path("/workspace_data/demo_corpus"),
        Path(__file__).resolve().parents[4] / "data" / "demo_corpus",
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[1]


@api_v1_router.get(
    "/documents",
    response_model=list[DocumentSummaryItem],
    tags=["documents"],
)
async def list_documents(
    ctx: AuthorizationContext = Depends(get_current_context),
    ingestion_service: DocumentIngestionService = Depends(get_ingestion_service),
) -> list[DocumentSummaryItem]:
    if ctx.workspace_scope == "demo":
        await ingestion_service.seed_demo_corpus_if_empty(_locate_demo_corpus_dir())
    rows = await ingestion_service.list_authorized_documents(
        workspace_scope=ctx.workspace_scope,
        satisfied_policy_ids=ctx.satisfied_access_policy_ids,
    )
    return [DocumentSummaryItem(**r) for r in rows]


@api_v1_router.post(
    "/documents",
    response_model=DocumentSummaryItem,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=3, max_length=220),
    doc_code: str = Form(default="POL-LIVE-001", min_length=3, max_length=48),
    domain: str = Form(default="hr", pattern=r"^(hr|operations)$"),
    department_code: str = Form(default="HR", min_length=2, max_length=16),
    authority_tier: int = Form(default=3, ge=1, le=5),
    access_policy_slug: str = Form(default="all_employees"),
    high_stakes_eligible: bool = Form(default=False),
    is_exception_or_supplement: bool = Form(default=False),
    ctx: AuthorizationContext = Depends(
        require_roles("admin", "document_owner", "hr_personnel", "operations_personnel")
    ),
    ingestion_service: DocumentIngestionService = Depends(get_ingestion_service),
) -> DocumentSummaryItem:
    if ctx.workspace_scope == "demo":
        raise PermissionDeniedError(
            "Demo Mode uses the pre-seeded Vanguard Global Holdings corpus. "
            "Switch to your Live Workspace to upload custom PDF or DOCX policies."
        )

    raw_bytes = await file.read()
    ver = await ingestion_service.ingest_document(
        workspace_scope="live",
        filename=file.filename or "uploaded_policy.pdf",
        raw_bytes=raw_bytes,
        title=title,
        doc_code=doc_code,
        department_code=department_code,
        domain=domain,
        authority_tier=authority_tier,
        access_policy_slug=access_policy_slug,
        high_stakes_eligible=high_stakes_eligible,
        is_exception_or_supplement=is_exception_or_supplement,
        uploaded_by_id=ctx.authenticated_user_id,
        status="ACTIVE",
    )
    docs = await ingestion_service.list_authorized_documents(
        workspace_scope="live",
        satisfied_policy_ids=ctx.satisfied_access_policy_ids,
    )
    matched = next((d for d in docs if d["document_id"] == str(ver.document_id)), docs[0])
    return DocumentSummaryItem(**matched)


@api_v1_router.post(
    "/chat",
    response_model=ChatResponsePayload,
    tags=["chat"],
)
async def submit_chat_question(
    payload: ChatRequest,
    ctx: AuthorizationContext = Depends(get_current_context),
    ingestion_service: DocumentIngestionService = Depends(get_ingestion_service),
    chat_service: RAGChatService = Depends(get_rag_chat_service),
) -> Response | ChatResponsePayload:
    if ctx.workspace_scope == "demo":
        await ingestion_service.seed_demo_corpus_if_empty(_locate_demo_corpus_dir())

    conv_uuid = uuid.UUID(payload.conversation_id) if payload.conversation_id else None
    turn = await chat_service.answer_question(
        ctx=ctx,
        question=payload.message,
        conversation_id=conv_uuid,
        persist=True,
    )
    resp_obj = ChatResponsePayload(
        message_id=turn.message_id,
        conversation_id=turn.conversation_id,
        answer=turn.answer,
        citations=[CitationItem(**asdict(c)) for c in turn.citations],
        status=turn.status,
        question_class=turn.question_class,
        evidence_sufficient=turn.evidence_sufficient,
        assumptions=turn.assumptions,
        notices=turn.notices,
        human_contact=turn.human_contact,
        verifier_passed=turn.verifier_passed,
        latency_ms=turn.latency_ms,
    )

    if payload.stream:
        # Section 15.1: Stream verified answer tokens via Server-Sent Events + terminal complete packet
        async def _sse_generator() -> AsyncIterator[str]:
            words = resp_obj.answer.split(" ")
            step = 4
            for i in range(0, len(words), step):
                delta = " ".join(words[i : i + step]) + (
                    " " if i + step < len(words) else ""
                )
                yield f"event: delta\ndata: {json.dumps({'text': delta})}\n\n"
            yield f"event: completed\ndata: {resp_obj.model_dump_json()}\n\n"

        return StreamingResponse(_sse_generator(), media_type="text/event-stream")

    return resp_obj


@api_v1_router.get(
    "/conversations",
    response_model=list[ConversationSummaryItem],
    tags=["chat"],
)
async def list_conversations(
    ctx: AuthorizationContext = Depends(get_current_context),
    chat_service: RAGChatService = Depends(get_rag_chat_service),
) -> list[ConversationSummaryItem]:
    rows = await chat_service.list_user_conversations(ctx)
    return [ConversationSummaryItem(**r) for r in rows]


@api_v1_router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[ConversationMessageItem],
    tags=["chat"],
)
async def get_conversation_messages(
    conversation_id: uuid.UUID,
    ctx: AuthorizationContext = Depends(get_current_context),
    chat_service: RAGChatService = Depends(get_rag_chat_service),
) -> list[ConversationMessageItem]:
    rows = await chat_service.get_conversation_messages(ctx, conversation_id)
    return [ConversationMessageItem(**r) for r in rows]
