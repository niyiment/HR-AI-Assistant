"""Redis Client & Session Revocation / Epoch Store (ADR-008 & ADR-013)."""

from __future__ import annotations

from typing import Any, Protocol

from redis.asyncio import Redis

from app.core.config import get_settings


class AsyncKeyValueStore(Protocol):
    async def get(self, name: str) -> Any: ...
    async def set(self, name: str, value: str | int, ex: int | None = None) -> Any: ...
    async def incr(self, name: str) -> Any: ...
    async def delete(self, *names: str) -> Any: ...


_redis_client: AsyncKeyValueStore | None = None


def get_redis_client() -> AsyncKeyValueStore:
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        client: Any = Redis.from_url(settings.redis_url, decode_responses=True)
        _redis_client = client
    return _redis_client


def override_redis_client(client: AsyncKeyValueStore | None) -> None:
    """Used by integration tests with FakeRedis."""
    global _redis_client
    _redis_client = client


class RevocationStore:
    """Manages JWT `jti` blacklisting, account deactivation markers, and `acl_epoch`."""

    def __init__(self, store: AsyncKeyValueStore) -> None:
        self._store = store

    async def revoke_jti(self, jti: str, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            await self._store.set(f"revoked:jti:{jti}", "1", ex=ttl_seconds)

    async def is_jti_revoked(self, jti: str) -> bool:
        val = await self._store.get(f"revoked:jti:{jti}")
        return val is not None

    async def mark_user_deactivated(self, user_id: str) -> None:
        await self._store.set(f"deactivated:user:{user_id}", "1")

    async def clear_user_deactivated(self, user_id: str) -> None:
        await self._store.delete(f"deactivated:user:{user_id}")

    async def is_user_deactivated(self, user_id: str) -> bool:
        return (await self._store.get(f"deactivated:user:{user_id}")) is not None

    async def get_cached_acl_epoch(self, user_id: str) -> int | None:
        raw = await self._store.get(f"acl_epoch:user:{user_id}")
        return int(raw) if raw is not None else None

    async def set_cached_acl_epoch(self, user_id: str, epoch: int) -> None:
        await self._store.set(f"acl_epoch:user:{user_id}", str(epoch), ex=86400)
