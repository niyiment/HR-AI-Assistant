# ADR-007 & ADR-012: Modular Monolith Architecture & Containerized Deployment

- **Covers:** ADR-007 (Modular Monolith vs. Microservices) & ADR-012 (Deployment Infrastructure)
- **Status:** Approved
- **Owner:** Engineering Lead & SRE

## Context
Prematurely splitting ingestion, auth, retrieval, verification, and review into separate microservices introduces distributed transaction failure modes, network latency overhead, and operational burden disproportionate to initial and Standard-tier enterprise scale.

## Decision

### 1. ADR-007 — Modular Monolith with Async Workers
- Build the backend as a **FastAPI Modular Monolith** (`backend/app/modules/*`) where each domain module (`auth`, `users`, `identity_sync`, `documents`, `ingestion`, `parsing`, `authority`, `classification`, `retrieval`, `generation`, `verification`, `conversations`, `review`, `evaluation`, `audit`) exposes explicit service interfaces and DTOs rather than cross-importing private ORM internals.
- Heavy CPU/IO tasks (PDF/DOCX parsing, batch embedding, blue/green re-indexing, nightly HR reconciliation, offline evaluation suites) run out-of-band in **Celery workers** backed by Redis.
- Service extraction occurs **only** if a Section 18.6 trigger fires (worker CPU contention despite container isolation, > 5M vectors, or independent team deployment cadence).

### 2. ADR-012 — Containerized Infrastructure
- Ship a reproducible `docker-compose.yml` stack comprising:
  1. `postgres`: `pgvector/pgvector:pg16` with automated init scripts.
  2. `redis`: `redis:7-alpine` (Celery broker, `acl_epoch`/revocation cache, rate limiter).
  3. `minio`: S3-compatible private object storage for raw PDFs/DOCXs and processed parse JSON artifacts (using presigned/proxied short-lived streams).
  4. `api`: FastAPI async ASGI server (`uvicorn`).
  5. `worker` & `beat`: Celery worker + scheduled task beat (effective-date policy activation, reconciliation, retention cleanup).
  6. `frontend`: Next.js 15 TypeScript application.
