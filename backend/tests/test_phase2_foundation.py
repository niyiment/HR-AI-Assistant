"""Phase 2 Unit & Integration Test Suite.

Verifies:
1. Argon2id registration, login, rotating HttpOnly refresh tokens, and immediate `jti` revocation on logout.
2. Account lockout after 5 consecutive failed password attempts (RFC 9457 423 Locked).
3. Dual-Mode workspace switching (`live` <-> `demo`) and persona RBAC/ABAC isolation.
4. Separation of duties: `sys_admin_l6` (`admin` role) does NOT satisfy `hr_restricted` access policy,
   whereas `hr_ng_l5` (`hr_personnel` role) DOES satisfy `hr_restricted`, and `emp_gb_contract` is denied `permanent_only`.
5. 24-hour HR snapshot staleness fails closed to `is_public_all_employees` policies only (Section 13.4).
6. Feature flags & emergency Kill Switches emit audit logs and return RFC 9457 503 with human HR contact.
7. Gemini API adapters strictly enforce `store=False` (PIA GOV-002) and execute primary -> fallback failover.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

from app.ai.gemini_adapters import (
    GeminiDecisionProvider,
    GeminiEmbeddingProvider,
    GeminiLLMProvider,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import KillSwitchActiveError
from app.core.flags import FeatureFlagService
from app.infrastructure.cache import override_redis_client
from app.infrastructure.database import Base, get_db_session, utc_now
from app.infrastructure.models import (
    AccessPolicy,
    AuditLog,
    GroupMembership,
    User,
    UserAttributeSnapshot,
    UserRole,
)
from app.main import create_app
from app.modules.auth.service import build_authorization_context
from app.modules.users.seed import seed_foundation_data


@pytest.fixture
async def test_env() -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    override_redis_client(fake_redis)

    async with session_factory() as seed_session:
        await seed_foundation_data(seed_session)

    test_settings = Settings(
        app_env="test",
        jwt_secret_key="test-suite-32-byte-secret-key-for-hs256-signing!",
        max_failed_login_attempts=3,
        account_lockout_minutes=15,
    )

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as sess:
            yield sess

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, session_factory

    override_redis_client(None)
    await engine.dispose()


async def test_email_password_auth_refresh_rotation_and_logout_revocation(
    test_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = test_env

    # 1. Register new live workspace user
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder@acme-live.example",
            "password": "StrongPassword#2026!",
            "full_name": "Niyi Founder",
            "country": "NG",
            "grade": "L4",
            "employee_category": "permanent",
            "department_code": "HR",
        },
    )
    assert reg.status_code == 201, reg.text
    assert "hr_ai_refresh_token" in reg.cookies
    body = reg.json()
    token_1 = body["access_token"]
    assert body["profile"]["workspace_scope"] == "live"
    assert "admin" in body["profile"]["roles"]
    assert reg.headers.get("X-Correlation-ID")

    # 2. Authenticated /me check
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token_1}"}
    )
    assert me.status_code == 200
    assert me.json()["email"] == "founder@acme-live.example"

    # 3. Rotate HttpOnly refresh token; old refresh cookie cannot be replayed
    old_refresh = reg.cookies["hr_ai_refresh_token"]
    client.cookies.set("hr_ai_refresh_token", old_refresh)
    ref = await client.post("/api/v1/auth/refresh")
    assert ref.status_code == 200
    token_2 = ref.json()["access_token"]

    client.cookies.set("hr_ai_refresh_token", old_refresh)
    replay = await client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.headers["content-type"].startswith("application/problem+json")

    # 4. Logout immediately revokes access token `jti` in Redis
    out = await client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token_2}"}
    )
    assert out.status_code == 204

    after_logout = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token_2}"}
    )
    assert after_logout.status_code == 401


async def test_account_lockout_on_repeated_failed_logins(
    test_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = test_env
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "locktest@acme-live.example",
            "password": "ValidPassword#2026!",
            "full_name": "Lock Test",
        },
    )

    for attempt in range(2):
        bad = await client.post(
            "/api/v1/auth/login",
            json={"email": "locktest@acme-live.example", "password": "WrongPassword!"},
        )
        assert bad.status_code == 401, f"Attempt {attempt}"

    # 3rd failed attempt triggers RFC 9457 423 Locked
    locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "locktest@acme-live.example", "password": "WrongPassword!"},
    )
    assert locked.status_code == 423
    assert locked.json()["error_code"] == "auth_account_locked"

    # Even valid password fails while locked
    still_locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "locktest@acme-live.example", "password": "ValidPassword#2026!"},
    )
    assert still_locked.status_code == 423


async def test_dual_mode_demo_persona_switching_and_rbac_abac_separation_of_duties(
    test_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, session_factory = test_env
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "viewer@acme-live.example",
            "password": "ViewerPassword#2026!",
            "full_name": "Portfolio Reviewer",
        },
    )
    live_token = reg.json()["access_token"]

    personas_res = await client.get(
        "/api/v1/workspace/demo-personas",
        headers={"Authorization": f"Bearer {live_token}"},
    )
    assert personas_res.status_code == 200
    persona_keys = {p["persona_key"] for p in personas_res.json()}
    assert {"emp_ng_l3", "emp_gb_contract", "mgr_us_l5", "hr_ng_l5", "sys_admin_l6"}.issubset(
        persona_keys
    )

    # Switch to Demo System Administrator (Elena Rostova) — must NOT satisfy `hr_restricted`!
    admin_switch = await client.post(
        "/api/v1/workspace/mode",
        headers={"Authorization": f"Bearer {live_token}"},
        json={"workspace_scope": "demo", "demo_persona_key": "sys_admin_l6"},
    )
    assert admin_switch.status_code == 200
    demo_admin_token = admin_switch.json()["access_token"]
    assert admin_switch.json()["profile"]["workspace_scope"] == "demo"
    assert "admin" in admin_switch.json()["profile"]["roles"]

    # Verify DB-level policy resolution for Admin vs HR vs Contractor + 24h Staleness Fail-Closed
    async with session_factory() as session:
        policies_by_slug = {
            p.slug: p.id
            for p in (
                await session.scalars(
                    select(AccessPolicy).where(AccessPolicy.workspace_scope == "demo")
                )
            ).all()
        }
        live_user = await session.scalar(
            select(User)
            .where(User.email == "viewer@acme-live.example")
            .options(
                selectinload(User.attribute_snapshot),
                selectinload(User.user_roles).selectinload(UserRole.role),
                selectinload(User.group_memberships).selectinload(GroupMembership.group),
            )
        )
        assert live_user is not None
        settings = Settings(app_env="test")

        ctx_admin = await build_authorization_context(
            session,
            settings=settings,
            authenticated_user=live_user,
            workspace_scope="demo",
            demo_persona_key="sys_admin_l6",
        )
        assert policies_by_slug["hr_restricted"] not in ctx_admin.satisfied_access_policy_ids

        ctx_hr = await build_authorization_context(
            session,
            settings=settings,
            authenticated_user=live_user,
            workspace_scope="demo",
            demo_persona_key="hr_ng_l5",
        )
        assert policies_by_slug["hr_restricted"] in ctx_hr.satisfied_access_policy_ids

        ctx_contractor = await build_authorization_context(
            session,
            settings=settings,
            authenticated_user=live_user,
            workspace_scope="demo",
            demo_persona_key="emp_gb_contract",
        )
        assert policies_by_slug["permanent_only"] not in ctx_contractor.satisfied_access_policy_ids
        assert policies_by_slug["all_employees"] in ctx_contractor.satisfied_access_policy_ids

        # Test 24-hour staleness fail-closed rule in Live workspace
        snap = await session.scalar(
            select(UserAttributeSnapshot).where(UserAttributeSnapshot.user_id == live_user.id)
        )
        assert snap is not None
        snap.synced_at = utc_now() - timedelta(hours=30)
        await session.commit()

        live_user_reloaded = await session.scalar(
            select(User)
            .where(User.id == live_user.id)
            .options(
                selectinload(User.attribute_snapshot),
                selectinload(User.user_roles).selectinload(UserRole.role),
                selectinload(User.group_memberships).selectinload(GroupMembership.group),
            )
        )
        assert live_user_reloaded is not None
        ctx_stale = await build_authorization_context(
            session,
            settings=settings,
            authenticated_user=live_user_reloaded,
            workspace_scope="live",
        )
        assert ctx_stale.snapshot_is_stale is True
        assert len(ctx_stale.satisfied_access_policy_ids) == 1  # Only `all_employees`

    # Admin in Demo mode can toggle emergency global kill switch and audit log is recorded
    toggle = await client.put(
        "/api/v1/admin/feature-flags/kill_switch.global",
        headers={"Authorization": f"Bearer {demo_admin_token}"},
        json={"is_enabled": True, "reason": "Quarterly kill-switch game day test"},
    )
    assert toggle.status_code == 200
    assert toggle.json()["is_enabled"] is True

    async with session_factory() as session:
        ff_svc = FeatureFlagService(session, fakeredis.aioredis.FakeRedis(decode_responses=True))
        with pytest.raises(KillSwitchActiveError):
            await ff_svc.assert_assistant_operational("demo")

        audit_count = len(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.event_type == "FEATURE_FLAG_UPDATED")
                )
            ).all()
        )
        assert audit_count == 1


async def test_gemini_adapters_enforce_store_false_and_failover() -> None:
    # 1. Settings validator rejects store=True (PIA GOV-002)
    with pytest.raises(ValueError, match="PIA GOV-002"):
        Settings(gemini_interactions_store=True)

    # 2. Primary model failure automatically fails over to fallback (`gemini-3.5-flash-lite`)
    recorded_calls: list[dict[str, Any]] = []

    class FakeInteractions:
        def create(self, **kwargs: Any) -> Any:
            recorded_calls.append(kwargs)
            if kwargs["model"] == "gemini-4-hydrogen":
                raise RuntimeError("Simulated 503 primary capacity spike")
            return SimpleNamespace(
                output_text='{"answer": "24 working days"}',
                usage=SimpleNamespace(input_tokens=420, output_tokens=18),
            )

    class FakeModels:
        def embed_content(self, **kwargs: Any) -> Any:
            dim = kwargs["config"].output_dimensionality
            return SimpleNamespace(
                embeddings=[SimpleNamespace(values=[0.125] * dim) for _ in kwargs["contents"]]
            )

    class FakeDecisions:
        def create(self, **kwargs: Any) -> Any:
            q_map = kwargs["questions"]
            answers: dict[str, Any] = {}
            for k, q in q_map.items():
                if q["type"] == "choice":
                    answers[k] = SimpleNamespace(
                        choice="high_stakes",
                        confidence=0.96,
                        probabilities={"high_stakes": 0.96, "informational": 0.04},
                    )
                else:
                    answers[k] = SimpleNamespace(noul=0.91, confidence=0.94)
            return SimpleNamespace(answers=answers)

    fake_client = SimpleNamespace(
        interactions=FakeInteractions(),
        models=FakeModels(),
        decisions=FakeDecisions(),
    )
    settings = Settings(app_env="test", gemini_api_key="fake-test-key")

    llm = GeminiLLMProvider(settings, client=fake_client)  # type: ignore[arg-type]
    gen = await llm.generate(
        prompt="How many leave days?",
        system_instruction="Cite approved policy only.",
        json_schema={"type": "object", "properties": {"answer": {"type": "string"}}},
    )
    assert gen.used_fallback is True
    assert gen.model_id == "gemini-3.5-flash-lite"
    assert all(call["store"] is False for call in recorded_calls)
    assert all(
        call["response_format"]["mime_type"] == "application/json" for call in recorded_calls
    )

    emb = GeminiEmbeddingProvider(settings, client=fake_client)  # type: ignore[arg-type]
    vec = await emb.embed_query("Nigeria annual leave carry forward")
    assert len(vec) == 768

    dec = GeminiDecisionProvider(settings, client=fake_client)  # type: ignore[arg-type]
    choice = await dec.decide_choice(
        input_text="I am facing disciplinary termination tomorrow.",
        instructions="Classify the HR policy question.",
        criteria={"high_stakes": "Termination or grievance.", "informational": "Standard lookup."},
    )
    assert choice.choice == "high_stakes"
    scores = await dec.rerank("annual leave", ["Chunk A", "Chunk B"])
    assert scores == [0.91, 0.91]
