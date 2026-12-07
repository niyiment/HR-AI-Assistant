# ADR-008, ADR-009 & ADR-013: Email/Password Authentication, Hybrid RBAC/ABAC & HR Attribute Sync

- **Covers:** ADR-008 (Authentication), ADR-009 (RBAC/ABAC & RLS), ADR-013 (Identity & HR Sync)
- **Status:** Approved
- **Owner:** Security Lead & Engineering Lead

## Context
Section 12.1 of the baseline specification proposed external corporate OIDC. For a self-contained, portfolio-ready enterprise system that anyone can evaluate locally or deploy without an external IdP subscription—while still enforcing enterprise-grade session revocation, RBAC, ABAC, and joiner/mover/leaver propagation—we require native credential authentication paired with decoupled HR attribute synchronization.

## Decision

### 1. ADR-008 — Native Email & Password Authentication + Session Control
- Authenticate users via **Email & Password** (`Argon2id` password hashing via `pwdlib`/`argon2-cffi`, minimum password entropy policy, per-account and per-IP brute-force lockout via Redis).
- Issue short-lived **JWT Access Tokens** (`15 minutes`, HS256/RS256, carrying `sub`, `jti`, `workspace_scope`, `acl_epoch`) and rotating **`HttpOnly`, `SameSite=Lax`, `Secure` Refresh Tokens** (`7 days`) persisted as SHA-256 hashes in `auth_sessions`.
- **Immediate Revocation:** Every authenticated API call checks a fast Redis set (`revoked_jti:{jti}` and `user_status:{user_id}`) so leaver deactivation or logout terminates access in `< 5 seconds`.
- Keep an `AuthIdentityAdapter` boundary so external OIDC can still be plugged in later without changing downstream RBAC/ABAC modules.

### 2. ADR-009 — Named Access Policies (RBAC + ABAC) & PostgreSQL RLS
- Implement the 7 canonical roles (`employee`, `manager`, `hr_personnel`, `operations_personnel`, `admin`, `document_owner`, `reviewer`).
- Documents and chunks reference a named **`access_policies`** record (`allow_roles`, `allow_groups`, `attribute_rules` JSON predicate, `deny_rules` taking strict precedence).
- Admin role (`admin`) **does not** grant access to `hr_restricted` documents; accessing restricted content outside policy requires time-limited, dual-party **Break-Glass Elevation** (`break_glass_grants`).
- Enable **PostgreSQL Row-Level Security (RLS)** keyed on `app.current_workspace_scope` and `app.allowed_policy_ids` session GUC variables as defense-in-depth behind SQL query filters.

### 3. ADR-013 — HR Attribute Snapshots, `acl_epoch` & 24h Staleness Fail-Closed
- User applicability dimensions (`country`, `legal_entity`, `department`, `grade`, `employee_category`, `employment_status`, `synced_at`) live in read-only `user_attribute_snapshots`.
- Any role, group, or snapshot mutation increments the user's `acl_epoch` in PostgreSQL and Redis, instantly invalidating prior cached authorization contexts and answer caches.
- If `now() - snapshot.synced_at > 24 hours` (configurable), authorization **fails closed** to baseline `all_employees_public` policies and surfaces a staleness banner.
