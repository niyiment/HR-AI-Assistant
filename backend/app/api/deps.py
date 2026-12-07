"""FastAPI Dependency Injection — Auth, RBAC Guard, Feature Flags & Services."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gemini_adapters import (
    GeminiDecisionProvider,
    GeminiEmbeddingProvider,
    GeminiLLMProvider,
)
from app.ai.interfaces import (
    CalibratedDecisionProvider,
    EmbeddingProvider,
    LLMProvider,
    RerankProvider,
)
from app.ai.local_embeddings import DeterministicHashEmbeddingProvider
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.flags import FeatureFlagService
from app.infrastructure.cache import RevocationStore, get_redis_client
from app.infrastructure.database import get_db_session
from app.infrastructure.storage import ObjectStorage, S3CompatibleObjectStorage
from app.modules.auth.service import AuthorizationContext, AuthService
from app.modules.classification.classifier import QuestionClassifier
from app.modules.generation.service import RAGChatService
from app.modules.ingestion.service import DocumentIngestionService
from app.modules.retrieval.service import HybridRetrievalService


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


def _has_real_gemini_key(settings: Settings) -> bool:
    key = (settings.gemini_api_key or "").strip()
    return bool(key) and key != "your_gemini_api_key_here" and not key.startswith("UNSET")


def get_object_storage(
    settings: Settings = Depends(get_settings),
) -> ObjectStorage:
    return S3CompatibleObjectStorage(settings)


def get_embedding_provider(
    settings: Settings = Depends(get_settings),
) -> tuple[EmbeddingProvider, str]:
    if _has_real_gemini_key(settings):
        return GeminiEmbeddingProvider(settings), settings.gemini_embedding_model
    return (
        DeterministicHashEmbeddingProvider(settings.gemini_embedding_dimensions),
        f"deterministic-hash-{settings.gemini_embedding_dimensions}d",
    )


def get_ingestion_service(
    session: AsyncSession = Depends(get_db_session),
    storage: ObjectStorage = Depends(get_object_storage),
    emb_bundle: tuple[EmbeddingProvider, str] = Depends(get_embedding_provider),
    settings: Settings = Depends(get_settings),
) -> DocumentIngestionService:
    embedder, model_name = emb_bundle
    return DocumentIngestionService(
        session=session,
        storage=storage,
        embedder=embedder,
        embedding_model_name=model_name,
        embedding_dimensions=settings.gemini_embedding_dimensions,
    )


def get_rag_chat_service(
    session: AsyncSession = Depends(get_db_session),
    emb_bundle: tuple[EmbeddingProvider, str] = Depends(get_embedding_provider),
    flag_service: FeatureFlagService = Depends(get_feature_flag_service),
    settings: Settings = Depends(get_settings),
) -> RAGChatService:
    embedder, _ = emb_bundle
    has_key = _has_real_gemini_key(settings)
    decision_prov: CalibratedDecisionProvider | None = None
    rerank_prov: RerankProvider | None = None
    llm_prov: LLMProvider | None = None

    if has_key:
        gem_dec = GeminiDecisionProvider(settings)
        decision_prov = gem_dec
        if settings.rerank_provider == "gemini_decision":
            rerank_prov = gem_dec
        llm_prov = GeminiLLMProvider(settings)

    classifier = QuestionClassifier(decision_provider=decision_prov)
    retriever = HybridRetrievalService(
        session=session,
        embedder=embedder,
        reranker=rerank_prov,
    )
    return RAGChatService(
        session=session,
        classifier=classifier,
        retriever=retriever,
        flag_service=flag_service,
        llm=llm_prov,
    )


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
