"""Email/Password Authentication, Authorization Context & Dual-Mode Workspace Service."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, WorkspaceScope
from app.core.exceptions import (
    AccountLockedError,
    AuthenticationError,
    ConflictStateError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_opaque_token,
    hash_password,
    verify_password,
)
from app.infrastructure.cache import RevocationStore
from app.infrastructure.database import utc_now
from app.infrastructure.models import (
    AccessPolicy,
    AuthSession,
    GroupMembership,
    Role,
    User,
    UserAttributeSnapshot,
    UserRole,
)
from app.modules.audit.service import record_audit_event


@dataclass(frozen=True)
class AuthorizationContext:
    """Resolved request-time authorization and applicability profile (Section 13.2)."""

    authenticated_user_id: uuid.UUID
    effective_user_id: uuid.UUID
    email: str
    full_name: str
    workspace_scope: WorkspaceScope
    is_demo_mode: bool
    demo_persona_key: str | None
    demo_persona_label: str | None
    roles: tuple[str, ...]
    groups: tuple[str, ...]
    acl_epoch: int
    country: str | None
    legal_entity: str | None
    grade: str | None
    employee_category: str | None
    department_code: str | None
    snapshot_is_stale: bool
    satisfied_access_policy_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class IssuedTokenBundle:
    access_token: str
    access_expires_at: datetime
    raw_refresh_token: str
    refresh_expires_at: datetime
    context: AuthorizationContext


def _policy_matches_context(
    policy: AccessPolicy,
    *,
    roles: set[str],
    groups: set[str],
    country: str | None,
    employee_category: str | None,
    grade: str | None,
    department_code: str | None,
    snapshot_is_stale: bool,
) -> bool:
    """Evaluate deny-first RBAC + ABAC rules with 24h staleness fail-closed protection."""
    if snapshot_is_stale:
        return bool(policy.is_public_all_employees)

    # 1. Explicit deny rules always win over allow rules (Section 13.2)
    deny = policy.deny_rules or {}
    if employee_category and employee_category in deny.get("employee_categories", []):
        return False
    if country and country in deny.get("countries", []):
        return False
    if roles.intersection(deny.get("roles", [])):
        return False

    # 2. Public employee policy
    if policy.is_public_all_employees:
        return True

    # 3. Role or Group match
    role_ok = bool(policy.allow_roles) and bool(roles.intersection(policy.allow_roles))
    group_ok = bool(policy.allow_groups) and bool(groups.intersection(policy.allow_groups))
    if not (role_ok or group_ok):
        return False

    # 4. Optional ABAC attribute constraints on the policy
    attr = policy.attribute_rules or {}
    if "employee_categories" in attr:
        if not employee_category or employee_category not in attr["employee_categories"]:
            return False
    if "countries" in attr:
        if not country or country not in attr["countries"]:
            return False
    if "grades" in attr:
        if not grade or grade not in attr["grades"]:
            return False
    if "departments" in attr:
        if not department_code or department_code not in attr["departments"]:
            return False

    return True


async def _load_user_with_relations(session: AsyncSession, user_id: uuid.UUID) -> User:
    stmt = (
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.attribute_snapshot),
            selectinload(User.user_roles).selectinload(UserRole.role),
            selectinload(User.group_memberships).selectinload(GroupMembership.group),
        )
    )
    user = await session.scalar(stmt)
    if user is None:
        raise AuthenticationError("Authenticated user account no longer exists.")
    return user


async def build_authorization_context(
    session: AsyncSession,
    *,
    settings: Settings,
    authenticated_user: User,
    workspace_scope: WorkspaceScope,
    demo_persona_key: str | None = None,
) -> AuthorizationContext:
    """Resolve effective identity, roles, HR attributes, staleness, and satisfied policy IDs."""
    effective_user = authenticated_user
    if workspace_scope == "demo":
        target_key = demo_persona_key or "emp_ng_l3"
        persona = await session.scalar(
            select(User)
            .where(User.is_demo_persona.is_(True), User.persona_key == target_key)
            .options(
                selectinload(User.attribute_snapshot),
                selectinload(User.user_roles).selectinload(UserRole.role),
                selectinload(User.group_memberships).selectinload(GroupMembership.group),
            )
        )
        if persona is None:
            raise ResourceNotFoundError(f"Demo persona '{target_key}' was not found.")
        effective_user = persona

    roles = tuple(sorted({ur.role.code for ur in effective_user.user_roles if ur.role}))
    groups = tuple(
        sorted({gm.group.slug for gm in effective_user.group_memberships if gm.group})
    )
    snap = effective_user.attribute_snapshot

    now = utc_now()
    snapshot_is_stale = True
    country: str | None = None
    legal_entity: str | None = None
    grade: str | None = None
    employee_category: str | None = None
    department_code: str | None = None

    if snap is not None:
        if snap.employment_status != "active":
            raise PermissionDeniedError("Employment status is not active.")
        synced_at = (
            snap.synced_at.replace(tzinfo=UTC)
            if snap.synced_at.tzinfo is None
            else snap.synced_at
        )
        age = now - synced_at
        # Demo persona snapshots are static fixtures and never expire unless simulated
        if workspace_scope == "demo":
            snapshot_is_stale = False
        else:
            snapshot_is_stale = age > timedelta(hours=settings.hr_snapshot_max_staleness_hours)
        country = snap.country
        legal_entity = snap.legal_entity
        grade = snap.grade
        employee_category = snap.employee_category
        department_code = snap.department_code

    policies = (
        await session.scalars(
            select(AccessPolicy).where(AccessPolicy.workspace_scope == workspace_scope)
        )
    ).all()

    role_set = set(roles)
    group_set = set(groups)
    satisfied_ids = tuple(
        p.id
        for p in policies
        if _policy_matches_context(
            p,
            roles=role_set,
            groups=group_set,
            country=country,
            employee_category=employee_category,
            grade=grade,
            department_code=department_code,
            snapshot_is_stale=snapshot_is_stale,
        )
    )

    return AuthorizationContext(
        authenticated_user_id=authenticated_user.id,
        effective_user_id=effective_user.id,
        email=effective_user.email,
        full_name=effective_user.full_name,
        workspace_scope=workspace_scope,
        is_demo_mode=(workspace_scope == "demo"),
        demo_persona_key=effective_user.persona_key if workspace_scope == "demo" else None,
        demo_persona_label=effective_user.persona_label if workspace_scope == "demo" else None,
        roles=roles,
        groups=groups,
        acl_epoch=int(authenticated_user.acl_epoch),
        country=country,
        legal_entity=legal_entity,
        grade=grade,
        employee_category=employee_category,
        department_code=department_code,
        snapshot_is_stale=snapshot_is_stale,
        satisfied_access_policy_ids=satisfied_ids,
    )


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        revocation_store: RevocationStore,
    ) -> None:
        self._session = session
        self._settings = settings
        self._revocation = revocation_store

    async def register_live_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        country: str = "NG",
        grade: str = "L3",
        employee_category: str = "permanent",
        department_code: str = "HR",
        grant_admin_if_first_live_user: bool = True,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedTokenBundle:
        norm_email = email.strip().lower()
        existing = await self._session.scalar(
            select(User).where(User.workspace_scope == "live", User.email == norm_email)
        )
        if existing is not None:
            raise ConflictStateError(
                detail="An account with this email address already exists.",
                error_code="auth_email_already_registered",
            )

        is_first_live = (
            await self._session.scalar(
                select(User.id).where(User.workspace_scope == "live").limit(1)
            )
        ) is None

        user = User(
            workspace_scope="live",
            email=norm_email,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            is_active=True,
            is_demo_persona=False,
            acl_epoch=1,
        )
        self._session.add(user)
        await self._session.flush()

        # Assign baseline employee role; first live registrant also gets admin + document_owner + hr_personnel for self-serve live uploads
        desired_role_codes = ["employee"]
        if grant_admin_if_first_live_user and is_first_live:
            desired_role_codes.extend(["admin", "document_owner", "hr_personnel", "reviewer"])

        roles = (
            await self._session.scalars(
                select(Role).where(Role.code.in_(desired_role_codes))
            )
        ).all()
        for r in roles:
            self._session.add(UserRole(user_id=user.id, role_id=r.id))

        self._session.add(
            UserAttributeSnapshot(
                user_id=user.id,
                workspace_scope="live",
                department_code=department_code,
                grade=grade,
                employee_category=employee_category,
                legal_entity="Live-Org",
                country=country,
                employment_status="active",
                source_system="live_registration",
                synced_at=utc_now(),
            )
        )
        await self._session.flush()

        await record_audit_event(
            self._session,
            workspace_scope="live",
            event_type="AUTH_USER_REGISTERED",
            target_type="user",
            target_id=str(user.id),
            actor_user_id=user.id,
            ip_address=ip_address,
            metadata={"roles_granted": desired_role_codes},
        )

        loaded_user = await _load_user_with_relations(self._session, user.id)
        bundle = await self._issue_session_tokens(
            user=loaded_user,
            workspace_scope="live",
            demo_persona_key=None,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self._session.commit()
        return bundle

    async def login_with_email_password(
        self,
        *,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedTokenBundle:
        norm_email = email.strip().lower()
        user = await self._session.scalar(
            select(User)
            .where(User.workspace_scope == "live", User.email == norm_email)
            .options(
                selectinload(User.attribute_snapshot),
                selectinload(User.user_roles).selectinload(UserRole.role),
                selectinload(User.group_memberships).selectinload(GroupMembership.group),
            )
        )
        if user is None:
            raise AuthenticationError("Invalid email address or password.")

        if not user.is_active or await self._revocation.is_user_deactivated(str(user.id)):
            raise PermissionDeniedError("This user account has been deactivated.")

        now = utc_now()
        if user.locked_until is not None:
            locked_until = (
                user.locked_until.replace(tzinfo=UTC)
                if user.locked_until.tzinfo is None
                else user.locked_until
            )
            if locked_until > now:
                raise AccountLockedError(
                    f"Account locked due to repeated failed attempts until {locked_until.isoformat()}."
                )
            user.locked_until = None
            user.failed_login_attempts = 0

        if not verify_password(password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= self._settings.max_failed_login_attempts:
                user.locked_until = now + timedelta(
                    minutes=self._settings.account_lockout_minutes
                )
            await record_audit_event(
                self._session,
                workspace_scope="live",
                event_type="AUTH_LOGIN_FAILED",
                target_type="user",
                target_id=str(user.id),
                actor_user_id=user.id,
                ip_address=ip_address,
                metadata={"failed_attempts": user.failed_login_attempts},
            )
            await self._session.commit()
            if user.locked_until is not None:
                raise AccountLockedError()
            raise AuthenticationError("Invalid email address or password.")

        user.failed_login_attempts = 0
        user.locked_until = None
        await self._revocation.set_cached_acl_epoch(str(user.id), int(user.acl_epoch))

        bundle = await self._issue_session_tokens(
            user=user,
            workspace_scope="live",
            demo_persona_key=None,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await record_audit_event(
            self._session,
            workspace_scope="live",
            event_type="AUTH_LOGIN_SUCCEEDED",
            target_type="user",
            target_id=str(user.id),
            actor_user_id=user.id,
            ip_address=ip_address,
        )
        await self._session.commit()
        return bundle

    async def rotate_refresh_token(
        self,
        *,
        raw_refresh_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedTokenBundle:
        token_hash = hash_opaque_token(raw_refresh_token)
        auth_sess = await self._session.scalar(
            select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
        )
        if auth_sess is None or auth_sess.revoked_at is not None:
            raise AuthenticationError("Refresh session is invalid or has already been rotated.")

        expires_at = (
            auth_sess.expires_at.replace(tzinfo=UTC)
            if auth_sess.expires_at.tzinfo is None
            else auth_sess.expires_at
        )
        if expires_at <= utc_now():
            raise AuthenticationError("Refresh session has expired.")

        auth_sess.revoked_at = utc_now()
        user = await _load_user_with_relations(self._session, auth_sess.user_id)
        if not user.is_active or await self._revocation.is_user_deactivated(str(user.id)):
            raise PermissionDeniedError("This user account has been deactivated.")

        scope: WorkspaceScope = (
            "demo" if auth_sess.active_workspace_scope == "demo" else "live"
        )
        bundle = await self._issue_session_tokens(
            user=user,
            workspace_scope=scope,
            demo_persona_key=auth_sess.active_demo_persona_key,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self._session.commit()
        return bundle

    async def switch_workspace_mode(
        self,
        *,
        authenticated_user_id: uuid.UUID,
        target_scope: WorkspaceScope,
        demo_persona_key: str | None = None,
        current_jti: str | None = None,
        current_exp: int | None = None,
        raw_refresh_token: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedTokenBundle:
        """Atomically switch between Live Upload Workspace and Vanguard Global Demo Mode."""
        user = await _load_user_with_relations(self._session, authenticated_user_id)
        if current_jti and current_exp:
            ttl = max(0, current_exp - int(utc_now().timestamp()))
            await self._revocation.revoke_jti(current_jti, ttl)

        if raw_refresh_token:
            old_sess = await self._session.scalar(
                select(AuthSession).where(
                    AuthSession.refresh_token_hash == hash_opaque_token(raw_refresh_token)
                )
            )
            if old_sess is not None:
                old_sess.revoked_at = utc_now()

        chosen_persona = (demo_persona_key or "emp_ng_l3") if target_scope == "demo" else None
        bundle = await self._issue_session_tokens(
            user=user,
            workspace_scope=target_scope,
            demo_persona_key=chosen_persona,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await record_audit_event(
            self._session,
            workspace_scope=target_scope,
            event_type="WORKSPACE_MODE_SWITCHED",
            target_type="workspace",
            target_id=target_scope,
            actor_user_id=user.id,
            ip_address=ip_address,
            metadata={"demo_persona_key": chosen_persona},
        )
        await self._session.commit()
        return bundle

    async def logout(
        self,
        *,
        current_jti: str,
        current_exp: int,
        raw_refresh_token: str | None,
        actor_user_id: uuid.UUID,
        workspace_scope: str,
    ) -> None:
        ttl = max(1, current_exp - int(utc_now().timestamp()))
        await self._revocation.revoke_jti(current_jti, ttl)
        if raw_refresh_token:
            sess = await self._session.scalar(
                select(AuthSession).where(
                    AuthSession.refresh_token_hash == hash_opaque_token(raw_refresh_token)
                )
            )
            if sess is not None:
                sess.revoked_at = utc_now()
        await record_audit_event(
            self._session,
            workspace_scope=workspace_scope,
            event_type="AUTH_LOGOUT",
            target_type="user",
            target_id=str(actor_user_id),
            actor_user_id=actor_user_id,
        )
        await self._session.commit()

    async def deactivate_user_immediately(
        self, *, target_user_id: uuid.UUID, actor_user_id: uuid.UUID
    ) -> None:
        """Leaver / instant revocation (< 5s propagation target in Section 13.3)."""
        target = await self._session.scalar(select(User).where(User.id == target_user_id))
        if target is None:
            raise ResourceNotFoundError("User not found.")
        target.is_active = False
        target.acl_epoch += 1
        await self._revocation.mark_user_deactivated(str(target.id))
        await self._revocation.set_cached_acl_epoch(str(target.id), int(target.acl_epoch))
        await record_audit_event(
            self._session,
            workspace_scope=target.workspace_scope,
            event_type="AUTH_USER_DEACTIVATED",
            target_type="user",
            target_id=str(target.id),
            actor_user_id=actor_user_id,
        )
        await self._session.commit()

    async def authenticate_bearer_token(
        self, token: str
    ) -> tuple[AuthorizationContext, str, int]:
        claims = decode_access_token(token, self._settings)
        if await self._revocation.is_jti_revoked(claims.jti):
            raise AuthenticationError("Access token has been revoked.")
        if await self._revocation.is_user_deactivated(claims.sub):
            raise PermissionDeniedError("User account is deactivated.")

        user_uuid = uuid.UUID(claims.sub)
        cached_epoch = await self._revocation.get_cached_acl_epoch(claims.sub)
        if cached_epoch is not None and claims.acl_epoch < cached_epoch:
            raise AuthenticationError("Permissions changed; please refresh your access token.")

        user = await _load_user_with_relations(self._session, user_uuid)
        if not user.is_active:
            raise PermissionDeniedError("User account is deactivated.")
        if claims.acl_epoch < int(user.acl_epoch):
            raise AuthenticationError("Permissions changed; please refresh your access token.")

        persona_key: str | None = None
        if claims.workspace_scope == "demo" and claims.demo_persona_email:
            p_user = await self._session.scalar(
                select(User).where(
                    User.is_demo_persona.is_(True),
                    User.email == claims.demo_persona_email,
                )
            )
            persona_key = p_user.persona_key if p_user else "emp_ng_l3"

        ctx = await build_authorization_context(
            self._session,
            settings=self._settings,
            authenticated_user=user,
            workspace_scope=claims.workspace_scope,
            demo_persona_key=persona_key,
        )
        return ctx, claims.jti, claims.exp

    async def list_demo_personas(self) -> list[dict[str, Any]]:
        personas = (
            await self._session.scalars(
                select(User)
                .where(User.is_demo_persona.is_(True))
                .options(
                    selectinload(User.attribute_snapshot),
                    selectinload(User.user_roles).selectinload(UserRole.role),
                )
                .order_by(User.persona_key)
            )
        ).all()
        items: list[dict[str, Any]] = []
        for p in personas:
            snap = p.attribute_snapshot
            items.append(
                {
                    "persona_key": p.persona_key,
                    "email": p.email,
                    "full_name": p.full_name,
                    "label": p.persona_label or p.full_name,
                    "roles": sorted(ur.role.code for ur in p.user_roles if ur.role),
                    "country": snap.country if snap else None,
                    "grade": snap.grade if snap else None,
                    "employee_category": snap.employee_category if snap else None,
                    "department_code": snap.department_code if snap else None,
                }
            )
        return items

    async def _issue_session_tokens(
        self,
        *,
        user: User,
        workspace_scope: WorkspaceScope,
        demo_persona_key: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> IssuedTokenBundle:
        ctx = await build_authorization_context(
            self._session,
            settings=self._settings,
            authenticated_user=user,
            workspace_scope=workspace_scope,
            demo_persona_key=demo_persona_key,
        )
        access_token, jti, access_exp = create_access_token(
            settings=self._settings,
            user_id=user.id,
            workspace_scope=workspace_scope,
            acl_epoch=int(user.acl_epoch),
            roles=list(ctx.roles),
            demo_persona_email=ctx.email if workspace_scope == "demo" else None,
        )
        raw_refresh = secrets.token_urlsafe(48)
        refresh_exp = utc_now() + timedelta(days=self._settings.refresh_token_expire_days)
        self._session.add(
            AuthSession(
                user_id=user.id,
                refresh_token_hash=hash_opaque_token(raw_refresh),
                jti=jti,
                active_workspace_scope=workspace_scope,
                active_demo_persona_key=ctx.demo_persona_key,
                ip_address=ip_address,
                user_agent=user_agent,
                expires_at=refresh_exp,
            )
        )
        await self._session.flush()
        return IssuedTokenBundle(
            access_token=access_token,
            access_expires_at=access_exp,
            raw_refresh_token=raw_refresh,
            refresh_expires_at=refresh_exp,
            context=ctx,
        )
