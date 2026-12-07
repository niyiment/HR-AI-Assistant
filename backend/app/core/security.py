"""Cryptographic Security Utilities — Argon2id Password Hashing & JWT Tokens (ADR-008)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import Settings, WorkspaceScope
from app.core.exceptions import AuthenticationError

# OWASP-recommended Argon2id parameters (m=64 MiB, t=3, p=4)
_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_opaque_token(raw_token: str) -> str:
    """SHA-256 digest for storing refresh tokens without plaintext persistence."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AccessTokenClaims:
    sub: str
    jti: str
    workspace_scope: WorkspaceScope
    acl_epoch: int
    roles: tuple[str, ...]
    demo_persona_email: str | None
    exp: int


def create_access_token(
    *,
    settings: Settings,
    user_id: uuid.UUID,
    workspace_scope: WorkspaceScope,
    acl_epoch: int,
    roles: list[str],
    demo_persona_email: str | None = None,
) -> tuple[str, str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": jti,
        "type": "access",
        "workspace_scope": workspace_scope,
        "acl_epoch": acl_epoch,
        "roles": roles,
        "demo_persona_email": demo_persona_email,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, jti, expires_at


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "jti", "exp", "workspace_scope", "acl_epoch"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired access token.") from exc

    if payload.get("type") != "access":
        raise AuthenticationError("Token type mismatch.")

    scope = payload.get("workspace_scope")
    if scope not in ("live", "demo"):
        raise AuthenticationError("Invalid workspace_scope claim in token.")

    return AccessTokenClaims(
        sub=str(payload["sub"]),
        jti=str(payload["jti"]),
        workspace_scope=scope,
        acl_epoch=int(payload["acl_epoch"]),
        roles=tuple(payload.get("roles") or ()),
        demo_persona_email=payload.get("demo_persona_email"),
        exp=int(payload["exp"]),
    )
