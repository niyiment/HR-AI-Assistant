"""Celery Asynchronous Task Queue Bootstrap (Section 4.3)."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "hr_ai_assistant",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(name="system.ping")  # type: ignore[untyped-decorator]
def ping_worker() -> dict[str, str]:
    return {"status": "ok"}
