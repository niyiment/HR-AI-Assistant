"""Private Object Storage Adapter (MinIO / S3 with Local Filesystem Fallback for Dev/Tests)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    _HAS_BOTO3 = True
except ImportError:  # pragma: no cover - optional when running offline without S3 SDK
    boto3 = None
    BotoCoreError = OSError
    ClientError = OSError
    _HAS_BOTO3 = False


class ObjectStorage(Protocol):
    async def put_bytes(self, key: str, data: bytes, content_type: str) -> str: ...
    async def get_bytes(self, key: str) -> bytes: ...


class LocalFilesystemObjectStorage:
    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir
        self._root.mkdir(parents=True, exist_ok=True)

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        _ = content_type
        dest = self._root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(dest.write_bytes, data)
        return key

    async def get_bytes(self, key: str) -> bytes:
        target = self._root / key
        return await asyncio.to_thread(target.read_bytes)


class S3CompatibleObjectStorage:
    """Writes to MinIO/S3 private bucket, falling back to local `.storage_cache` if MinIO isn't running."""

    def __init__(self, settings: Settings, fallback_dir: Path | None = None) -> None:
        self._bucket = settings.s3_bucket_documents
        self._client: Any = (
            boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint_url,
                aws_access_key_id=settings.s3_access_key_id,
                aws_secret_access_key=settings.s3_secret_access_key,
                region_name=settings.s3_region,
            )
            if _HAS_BOTO3 and boto3 is not None
            else None
        )
        self._fallback = LocalFilesystemObjectStorage(
            fallback_dir or Path(".local_object_storage")
        )

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        if self._client is None:
            return await self._fallback.put_bytes(key, data, content_type)
        try:
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
            return key
        except (BotoCoreError, ClientError, OSError):
            return await self._fallback.put_bytes(key, data, content_type)

    async def get_bytes(self, key: str) -> bytes:
        if self._client is None:
            return await self._fallback.get_bytes(key)
        try:
            res = await asyncio.to_thread(
                self._client.get_object,
                Bucket=self._bucket,
                Key=key,
            )
            body = res["Body"].read()
            return bytes(body)
        except (BotoCoreError, ClientError, OSError):
            return await self._fallback.get_bytes(key)
