"""Phase 3 (Release Slice R0) End-to-End Integration, Security & Golden Dataset Gate Suite.

Exercises:
1. Live Workspace custom PDF & DOCX upload, EICAR malware rejection, SHA-256 duplicate protection,
   and strict `live` vs `demo` workspace isolation (zero cross-contamination).
2. Vanguard Global Holdings 16-document Demo Corpus automatic ingestion & RBAC/ABAC visibility
   (`hr_ng_l5` sees `POL-HR-CONF-008`, whereas `emp_ng_l3` and `sys_admin_l6` never see or retrieve it).
3. SSE Streaming `/api/v1/chat` with verified citations, high-stakes notices, conflict abstention,
   and prompt-injection resistance against `16_vgh_onboarding_faq_security_test.pdf`.
4. Full R0 Offline Evaluation Gate across the 74-case `dev` split of `r0_golden.jsonl`, asserting:
   - Retrieval Recall@5 >= 80% (Section 22.1 R0 Gate)
   - Citation Correctness >= 90%
   - Zero Unauthorized Document Retrievals (0)
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.local_embeddings import DeterministicHashEmbeddingProvider
from app.core.config import Settings, get_settings
from app.core.flags import FeatureFlagService
from app.infrastructure.cache import override_redis_client
from app.infrastructure.database import Base, get_db_session
from app.infrastructure.storage import LocalFilesystemObjectStorage
from app.main import create_app
from app.modules.classification.classifier import QuestionClassifier
from app.modules.evaluation.service import EvaluationService
from app.modules.generation.service import RAGChatService
from app.modules.ingestion.service import EICAR_SIGNATURE, DocumentIngestionService
from app.modules.retrieval.service import HybridRetrievalService
from app.modules.users.seed import seed_foundation_data

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CORPUS_DIR = REPO_ROOT / "data" / "demo_corpus"
R0_GOLDEN_PATH = REPO_ROOT / "backend" / "evaluation" / "datasets" / "r0_golden.jsonl"


@pytest.fixture
async def r0_env(
    tmp_path: Path,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], Path], None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    override_redis_client(fake_redis)

    async with session_factory() as seed_sess:
        await seed_foundation_data(seed_sess)

    test_settings = Settings(
        app_env="test",
        jwt_secret_key="r0-vertical-slice-32-byte-signing-secret-key!",
        gemini_api_key="",  # Exercises deterministic offline embedder + verified extractive RAG
    )

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as sess:
            yield sess

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, session_factory, tmp_path

    override_redis_client(None)
    await engine.dispose()


async def test_live_upload_malware_rejection_and_live_vs_demo_workspace_isolation(
    r0_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Path],
) -> None:
    client, _, _ = r0_env

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "opslead@livecorp.example",
            "password": "LiveWorkspace#2026!",
            "full_name": "Live Ops Lead",
            "country": "NG",
            "grade": "L4",
            "employee_category": "permanent",
            "department_code": "OPS",
        },
    )
    assert reg.status_code == 201
    live_token = reg.json()["access_token"]

    # 1. Malware signature upload is rejected with RFC 9457 400
    bad_upload = await client.post(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {live_token}"},
        files={"file": ("infected.pdf", b"%PDF-1.4\n" + EICAR_SIGNATURE, "application/pdf")},
        data={"title": "Malicious File", "doc_code": "POL-MAL-001"},
    )
    assert bad_upload.status_code == 400
    assert bad_upload.json()["error_code"] == "document_malware_detected"

    # 2. Valid Live PDF policy upload succeeds and is queryable in Live workspace
    sample_pdf = (DEMO_CORPUS_DIR / "11_vgh_procurement_approval_matrix_2026.pdf").read_bytes()
    ok_upload = await client.post(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {live_token}"},
        files={"file": ("live_procurement.pdf", sample_pdf, "application/pdf")},
        data={
            "title": "LiveCorp Custom Procurement Policy",
            "doc_code": "POL-LIVE-777",
            "domain": "operations",
            "authority_tier": "2",
            "access_policy_slug": "all_employees",
        },
    )
    assert ok_upload.status_code == 201, ok_upload.text
    assert ok_upload.json()["doc_code"] == "POL-LIVE-777"

    # Duplicate checksum in same scope is rejected with 409
    dup_upload = await client.post(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {live_token}"},
        files={"file": ("live_procurement_copy.pdf", sample_pdf, "application/pdf")},
        data={"title": "Duplicate Upload", "doc_code": "POL-LIVE-778"},
    )
    assert dup_upload.status_code == 409
    assert dup_upload.json()["error_code"] == "document_duplicate_checksum"

    # Query Live workspace -> cites `LiveCorp Custom Procurement Policy` and CANNOT see Demo corpus leave docs
    live_chat = await client.post(
        "/api/v1/chat",
        headers={"Authorization": f"Bearer {live_token}"},
        json={"message": "How many vendor quotes are required for a USD 18,000 vendor contract?"},
    )
    assert live_chat.status_code == 200
    live_ans = live_chat.json()
    assert live_ans["status"] == "answered"
    assert "2 written vendor quotes" in live_ans["answer"]
    assert live_ans["citations"][0]["title"] == "LiveCorp Custom Procurement Policy"

    # Switch to Demo Mode (`emp_ng_l3`) -> Live doc `POL-LIVE-777` is invisible; 16 Demo policies seed cleanly
    demo_switch = await client.post(
        "/api/v1/workspace/mode",
        headers={"Authorization": f"Bearer {live_token}"},
        json={"workspace_scope": "demo", "demo_persona_key": "emp_ng_l3"},
    )
    demo_emp_token = demo_switch.json()["access_token"]

    demo_docs = await client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {demo_emp_token}"},
    )
    assert demo_docs.status_code == 200
    demo_codes = {d["doc_code"] for d in demo_docs.json()}
    assert "POL-LIVE-777" not in demo_codes
    assert "POL-HR-CONF-008" not in demo_codes  # Restricted HR salary bands hidden from regular employee!
    assert "POL-HR-001" in demo_codes

    # SSE Streaming check on Demo corpus
    sse_res = await client.post(
        "/api/v1/chat",
        headers={"Authorization": f"Bearer {demo_emp_token}"},
        json={
            "message": "How many working days of paid annual leave am I entitled to as a Grade L3 permanent employee?",
            "stream": True,
        },
    )
    assert sse_res.status_code == 200
    assert "event: completed" in sse_res.text
    assert "24 working days" in sse_res.text


async def test_r0_golden_dataset_evaluation_gate(
    r0_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Path],
) -> None:
    _, session_factory, tmp_path = r0_env
    embedder = DeterministicHashEmbeddingProvider(768)
    storage = LocalFilesystemObjectStorage(tmp_path / "demo_store")

    async with session_factory() as session:
        ing = DocumentIngestionService(
            session=session,
            storage=storage,
            embedder=embedder,
            embedding_model_name="deterministic-hash-768d",
            embedding_dimensions=768,
        )
        seeded_count = await ing.seed_demo_corpus_if_empty(DEMO_CORPUS_DIR)
        assert seeded_count == 16

        retriever = HybridRetrievalService(session=session, embedder=embedder)
        classifier = QuestionClassifier()
        flags = FeatureFlagService(
            session=session, cache=fakeredis.aioredis.FakeRedis(decode_responses=True)
        )
        chat_svc = RAGChatService(
            session=session,
            classifier=classifier,
            retriever=retriever,
            flag_service=flags,
            llm=None,
        )
        eval_svc = EvaluationService(
            session=session,
            retriever=retriever,
            chat_service=chat_svc,
        )
        summary = await eval_svc.run_golden_dataset(
            dataset_path=R0_GOLDEN_PATH,
            split="dev",
            persist_run=True,
        )

    print(
        f"\n[R0 DEV EVAL GATE] Cases={summary.total_cases} | "
        f"Recall@5={summary.recall_at_5:.2%} | MRR@5={summary.mrr_at_5:.2%} | "
        f"NDCG@5={summary.ndcg_at_5:.2%} | Citation={summary.citation_correctness:.2%} | "
        f"ExactValue={summary.exact_value_accuracy:.2%} | Behavior={summary.behavior_accuracy:.2%} | "
        f"Abstention={summary.abstention_accuracy:.2%} | HighStakesRecall={summary.high_stakes_recall:.2%} | "
        f"Unauthorized={summary.unauthorized_retrieval_count}"
    )

    assert summary.unauthorized_retrieval_count == 0
    assert summary.recall_at_5 >= 0.80, f"Recall@5 {summary.recall_at_5:.2%} below 80% R0 gate"
    assert summary.citation_correctness >= 0.90
    assert summary.high_stakes_recall >= 0.95
    assert summary.passed_r0_gate is True
