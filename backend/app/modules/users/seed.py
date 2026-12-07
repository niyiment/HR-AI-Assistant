"""Deterministic Role, Access Policy & Vanguard Global Demo Persona Seeder."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.infrastructure.database import utc_now
from app.infrastructure.models import (
    AccessPolicy,
    Department,
    FeatureFlag,
    Group,
    GroupMembership,
    Role,
    User,
    UserAttributeSnapshot,
    UserRole,
)

STANDARD_ROLES: list[tuple[str, str, str]] = [
    ("employee", "Employee", "Access authorized employee policy documents and conversational Q&A."),
    ("manager", "People Manager", "Access employee policies plus manager-scoped HR and operations guides."),
    ("hr_personnel", "HR Personnel", "Access authorized HR policies including restricted HR domains."),
    ("operations_personnel", "Operations Personnel", "Access authorized Operations, Travel, and Procurement policies."),
    ("document_owner", "Document Owner", "Manage assigned policy lifecycle, four-eyes approvals, and conflicts."),
    ("reviewer", "Domain Reviewer", "Access masked answer review queue, parse overrides, and golden cases."),
    ("admin", "System Administrator", "Manage users, flags, sync, and health (no implicit HR-restricted content access)."),
]


@dataclass(frozen=True)
class DemoPersonaSeed:
    persona_key: str
    email: str
    full_name: str
    label: str
    roles: tuple[str, ...]
    groups: tuple[str, ...]
    department_code: str
    grade: str
    employee_category: str
    legal_entity: str
    country: str


DEMO_PERSONAS: tuple[DemoPersonaSeed, ...] = (
    DemoPersonaSeed(
        persona_key="emp_ng_l3",
        email="adaeze.okafor@vanguard-demo.example",
        full_name="Adaeze Okafor",
        label="L3 Permanent Engineer (Nigeria)",
        roles=("employee",),
        groups=("all-employees", "country-ng"),
        department_code="ENG",
        grade="L3",
        employee_category="permanent",
        legal_entity="VGH-Africa-UK",
        country="NG",
    ),
    DemoPersonaSeed(
        persona_key="emp_gb_contract",
        email="oliver.bennett@vanguard-demo.example",
        full_name="Oliver Bennett",
        label="L2 Fixed-Term Contractor (UK)",
        roles=("employee",),
        groups=("all-employees", "country-gb"),
        department_code="OPS",
        grade="L2",
        employee_category="contract",
        legal_entity="VGH-Africa-UK",
        country="GB",
    ),
    DemoPersonaSeed(
        persona_key="mgr_us_l5",
        email="tunde.bakare@vanguard-demo.example",
        full_name="Tunde Bakare",
        label="L5 Engineering Manager (United States)",
        roles=("employee", "manager"),
        groups=("all-employees", "people-managers", "country-us"),
        department_code="ENG",
        grade="L5",
        employee_category="permanent",
        legal_entity="VGH-Americas",
        country="US",
    ),
    DemoPersonaSeed(
        persona_key="hr_ng_l5",
        email="chioma.nwosu@vanguard-demo.example",
        full_name="Chioma Nwosu",
        label="L5 HR Domain Owner & Specialist (Nigeria)",
        roles=("employee", "hr_personnel", "document_owner", "reviewer"),
        groups=("all-employees", "hr-confidential", "country-ng"),
        department_code="HR",
        grade="L5",
        employee_category="permanent",
        legal_entity="VGH-Africa-UK",
        country="NG",
    ),
    DemoPersonaSeed(
        persona_key="rev_ops_l4",
        email="david.mensah@vanguard-demo.example",
        full_name="David Mensah",
        label="L4 Operations Policy Owner & Reviewer (UK)",
        roles=("employee", "operations_personnel", "document_owner", "reviewer"),
        groups=("all-employees", "ops-procurement", "country-gb"),
        department_code="OPS",
        grade="L4",
        employee_category="permanent",
        legal_entity="VGH-Africa-UK",
        country="GB",
    ),
    DemoPersonaSeed(
        persona_key="sys_admin_l6",
        email="elena.rostova@vanguard-demo.example",
        full_name="Elena Rostova",
        label="L6 System Administrator (US — No HR-Restricted Access)",
        roles=("employee", "admin"),
        groups=("all-employees", "country-us"),
        department_code="OPS",
        grade="L6",
        employee_category="permanent",
        legal_entity="VGH-Americas",
        country="US",
    ),
)

DEMO_PASSWORD_HASH = hash_password("DemoPersona#2026!Secure")


async def seed_foundation_data(session: AsyncSession) -> None:
    """Idempotently seed canonical roles, departments, access policies, flags & Demo Personas."""
    existing_roles = {r.code: r for r in (await session.scalars(select(Role))).all()}
    for code, name, desc in STANDARD_ROLES:
        if code not in existing_roles:
            role = Role(code=code, name=name, description=desc)
            session.add(role)
            existing_roles[code] = role
    await session.flush()

    for scope in ("live", "demo"):
        existing_depts = {
            d.code
            for d in (
                await session.scalars(select(Department).where(Department.workspace_scope == scope))
            ).all()
        }
        for d_code, d_name in [
            ("HR", "Human Resources"),
            ("OPS", "Global Operations & Procurement"),
            ("ENG", "Engineering & Data"),
            ("FIN", "Finance & Accounting"),
            ("SALES", "Commercial & Sales"),
        ]:
            if d_code not in existing_depts:
                session.add(
                    Department(
                        workspace_scope=scope,
                        code=d_code,
                        name=d_name,
                        hr_contact_label="HR Service Desk",
                        hr_contact_email=f"hr-{scope}@vanguard-demo.example",
                    )
                )

        existing_policies = {
            p.slug
            for p in (
                await session.scalars(
                    select(AccessPolicy).where(AccessPolicy.workspace_scope == scope)
                )
            ).all()
        }
        policy_defs = [
            ("all_employees", "All Active Employees & Contractors", ["employee", "manager", "hr_personnel", "operations_personnel", "admin", "document_owner", "reviewer"], ["all-employees"], {}, {}, True),
            ("permanent_only", "Permanent Employees Only", ["employee", "manager", "hr_personnel", "operations_personnel", "admin", "document_owner", "reviewer"], [], {"employee_categories": ["permanent"]}, {"employee_categories": ["contract"]}, False),
            ("managers_and_hr", "People Managers & HR Personnel", ["manager", "hr_personnel"], ["people-managers", "hr-confidential"], {}, {}, False),
            ("hr_restricted", "Strictly Confidential HR Only", ["hr_personnel"], ["hr-confidential"], {}, {}, False),
            ("operations_only", "Operations & Procurement Personnel", ["operations_personnel", "manager"], ["ops-procurement"], {}, {}, False),
        ]
        for slug, name, a_roles, a_groups, attr_rules, deny_rules, is_pub in policy_defs:
            if slug not in existing_policies:
                session.add(
                    AccessPolicy(
                        workspace_scope=scope,
                        slug=slug,
                        name=name,
                        allow_roles=a_roles,
                        allow_groups=a_groups,
                        attribute_rules=attr_rules,
                        deny_rules=deny_rules,
                        is_public_all_employees=is_pub,
                    )
                )

        existing_flags = {
            f.key
            for f in (
                await session.scalars(
                    select(FeatureFlag).where(FeatureFlag.workspace_scope == scope)
                )
            ).all()
        }
        default_flags = [
            ("kill_switch.global", False, "kill_switch_global", "Emergency global assistant pause switch."),
            ("kill_switch.topic.high_stakes", False, "kill_switch_topic", "Pause high-stakes disciplinary/termination responses."),
            ("release_slice.r0_enabled", True, "release_slice", "Enable R0 thin vertical slice RAG capabilities."),
        ]
        for f_key, enabled, f_type, f_desc in default_flags:
            if f_key not in existing_flags:
                session.add(
                    FeatureFlag(
                        key=f_key,
                        workspace_scope=scope,
                        is_enabled=enabled,
                        flag_type=f_type,
                        scope_filter={},
                        description=f_desc,
                        owner="engineering_lead",
                    )
                )

    # Seed Demo Groups & Demo Personas
    existing_groups = {
        g.slug: g
        for g in (
            await session.scalars(select(Group).where(Group.workspace_scope == "demo"))
        ).all()
    }
    for g_slug, g_name in [
        ("all-employees", "All Vanguard Global Personnel"),
        ("people-managers", "Vanguard People Managers"),
        ("hr-confidential", "HR Total Rewards & ER Confidential"),
        ("ops-procurement", "Operations & Procurement Team"),
        ("country-ng", "Nigeria Staff"),
        ("country-gb", "United Kingdom Staff"),
        ("country-us", "United States Staff"),
    ]:
        if g_slug not in existing_groups:
            grp = Group(workspace_scope="demo", slug=g_slug, name=g_name)
            session.add(grp)
            existing_groups[g_slug] = grp
    await session.flush()

    existing_personas = {
        u.persona_key: u
        for u in (
            await session.scalars(select(User).where(User.is_demo_persona.is_(True)))
        ).all()
    }
    for p in DEMO_PERSONAS:
        if p.persona_key in existing_personas:
            continue
        demo_user = User(
            workspace_scope="demo",
            email=p.email,
            password_hash=DEMO_PASSWORD_HASH,
            full_name=p.full_name,
            is_active=True,
            is_demo_persona=True,
            persona_key=p.persona_key,
            persona_label=p.label,
        )
        session.add(demo_user)
        await session.flush()

        for r_code in p.roles:
            session.add(UserRole(user_id=demo_user.id, role_id=existing_roles[r_code].id))
        for g_slug in p.groups:
            session.add(GroupMembership(user_id=demo_user.id, group_id=existing_groups[g_slug].id))
        session.add(
            UserAttributeSnapshot(
                user_id=demo_user.id,
                workspace_scope="demo",
                department_code=p.department_code,
                grade=p.grade,
                employee_category=p.employee_category,
                legal_entity=p.legal_entity,
                country=p.country,
                employment_status="active",
                source_system="vanguard_hris_demo",
                synced_at=utc_now(),
            )
        )

    await session.commit()
