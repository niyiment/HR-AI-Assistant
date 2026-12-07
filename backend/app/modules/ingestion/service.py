"""Document Ingestion, Validation, Malware Signature Gate, Indexing & Demo Corpus Seeding Service."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.interfaces import EmbeddingProvider
from app.core.config import WorkspaceScope
from app.core.exceptions import AppError, ConflictStateError, ResourceNotFoundError
from app.infrastructure.database import utc_now
from app.infrastructure.models import (
    AccessPolicy,
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentVersion,
    IndexVersion,
    User,
)
from app.infrastructure.storage import ObjectStorage
from app.modules.audit.service import record_audit_event
from app.modules.parsing.parser import (
    chunk_parsed_document,
    parse_docx_bytes,
    parse_pdf_bytes,
)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
ALLOWED_MIME_BY_EXT: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ValidationFailedError(AppError):
    def __init__(self, detail: str, error_code: str = "document_validation_failed") -> None:
        super().__init__(
            status_code=400,
            error_code=error_code,
            title="Document Validation Failed",
            detail=detail,
        )


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s[:120] or f"doc-{uuid.uuid4().hex[:8]}"


def _validate_upload_bytes(filename: str, data: bytes) -> tuple[str, str]:
    if not data:
        raise ValidationFailedError("Uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValidationFailedError(
            f"Uploaded file exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if EICAR_SIGNATURE in data:
        raise ValidationFailedError(
            "Malware signature scan rejected the uploaded file.",
            error_code="document_malware_detected",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise ValidationFailedError(
            "Unsupported document format. Only PDF (.pdf) and Word (.docx) files are supported in R0."
        )
    # Magic-byte verification (PDF starts with %PDF-, DOCX is a PK zip container)
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise ValidationFailedError("File extension is .pdf but file header is not a valid PDF.")
    if ext == ".docx" and not data.startswith(b"PK\x03\x04"):
        raise ValidationFailedError("File extension is .docx but file header is not a valid OOXML archive.")

    return ext, ALLOWED_MIME_BY_EXT[ext]


class DocumentIngestionService:
    def __init__(
        self,
        session: AsyncSession,
        storage: ObjectStorage,
        embedder: EmbeddingProvider,
        embedding_model_name: str,
        embedding_dimensions: int = 768,
    ) -> None:
        self._session = session
        self._storage = storage
        self._embedder = embedder
        self._embedding_model_name = embedding_model_name
        self._dimensions = embedding_dimensions

    async def get_or_create_active_index_version(
        self, workspace_scope: WorkspaceScope
    ) -> IndexVersion:
        index_name = f"idx-{self._embedding_model_name}-{self._dimensions}d-r0"
        existing = await self._session.scalar(
            select(IndexVersion).where(
                IndexVersion.workspace_scope == workspace_scope,
                IndexVersion.name == index_name,
            )
        )
        if existing is not None:
            return existing

        idx = IndexVersion(
            workspace_scope=workspace_scope,
            name=index_name,
            embedding_model=self._embedding_model_name,
            dimensions=self._dimensions,
            chunker_version="r0.1",
            parser_version="r0.1",
            is_active=True,
            activated_at=utc_now(),
        )
        self._session.add(idx)
        await self._session.flush()
        return idx

    async def ingest_document(
        self,
        *,
        workspace_scope: WorkspaceScope,
        filename: str,
        raw_bytes: bytes,
        title: str,
        doc_code: str,
        department_code: str = "HR",
        domain: str = "hr",
        document_type: str = "policy",
        authority_tier: int = 3,
        version_number: str = "2026.1",
        status: str = "ACTIVE",
        effective_date: date | None = None,
        expiry_date: date | None = None,
        access_policy_slug: str = "all_employees",
        applicability: dict[str, Any] | None = None,
        is_exception_or_supplement: bool = False,
        high_stakes_eligible: bool = False,
        uploaded_by_id: uuid.UUID | None = None,
        approved_by_id: uuid.UUID | None = None,
        slug_override: str | None = None,
    ) -> DocumentVersion:
        ext, mime_type = _validate_upload_bytes(filename, raw_bytes)
        sha256 = hashlib.sha256(raw_bytes).hexdigest()

        dup = await self._session.scalar(
            select(DocumentVersion).where(
                DocumentVersion.workspace_scope == workspace_scope,
                DocumentVersion.file_checksum_sha256 == sha256,
            )
        )
        if dup is not None:
            raise ConflictStateError(
                detail=f"A document version with identical SHA-256 checksum ({sha256[:12]}...) already exists.",
                error_code="document_duplicate_checksum",
            )

        policy = await self._session.scalar(
            select(AccessPolicy).where(
                AccessPolicy.workspace_scope == workspace_scope,
                AccessPolicy.slug == access_policy_slug,
            )
        )
        if policy is None:
            raise ResourceNotFoundError(
                f"Access policy '{access_policy_slug}' not found in workspace '{workspace_scope}'."
            )

        parsed = parse_pdf_bytes(raw_bytes) if ext == ".pdf" else parse_docx_bytes(raw_bytes)
        if parsed.quality_score < 0.50 or not parsed.blocks:
            raise ValidationFailedError(
                "Parse quality gate rejected document: insufficient extractable text or structure.",
                error_code="document_parse_quality_failed",
            )

        slug = slug_override or _slugify(f"{doc_code}-{title}")
        doc = await self._session.scalar(
            select(Document).where(
                Document.workspace_scope == workspace_scope,
                Document.slug == slug,
            )
        )
        if doc is None:
            doc = Document(
                workspace_scope=workspace_scope,
                slug=slug,
                doc_code=doc_code,
                title=title,
                department_code=department_code,
                domain=domain.lower(),
                document_type=document_type,
                authority_tier=authority_tier,
                is_exception_or_supplement=is_exception_or_supplement,
                high_stakes_eligible=high_stakes_eligible,
                access_policy_id=policy.id,
                owner_id=uploaded_by_id,
            )
            self._session.add(doc)
            await self._session.flush()

        eff_date = effective_date or date.today()
        app_rules = applicability or {
            "entities": ["all"],
            "countries": ["all"],
            "employee_categories": ["permanent", "contract"],
            "grades": ["all"],
            "departments": ["all"],
        }

        storage_key = f"{workspace_scope}/{doc.slug}/{version_number}/{Path(filename).name}"
        await self._storage.put_bytes(storage_key, raw_bytes, mime_type)

        all_warnings = list(parsed.warnings) + list(parsed.injection_warnings)
        doc_ver = DocumentVersion(
            workspace_scope=workspace_scope,
            document_id=doc.id,
            version_number=version_number,
            status=status,
            file_checksum_sha256=sha256,
            mime_type=mime_type,
            original_filename=Path(filename).name,
            storage_key=storage_key,
            file_size_bytes=len(raw_bytes),
            page_count=parsed.page_count,
            applicability=app_rules,
            effective_date=eff_date,
            expiry_date=expiry_date,
            uploaded_by_id=uploaded_by_id,
            approved_by_id=approved_by_id,
            approved_at=utc_now() if status in ("APPROVED", "ACTIVE") else None,
            activated_at=utc_now() if status == "ACTIVE" else None,
            parser_version="r0.1",
            parse_quality_score=parsed.quality_score,
            parse_warnings=all_warnings,
        )
        self._session.add(doc_ver)
        await self._session.flush()

        if status == "ACTIVE":
            doc.active_version_id = doc_ver.id

        chunk_candidates = chunk_parsed_document(
            parsed,
            document_title=doc.title,
            version_number=version_number,
            doc_code=doc.doc_code,
        )

        index_ver = await self.get_or_create_active_index_version(workspace_scope)
        emb_result = await self._embedder.embed_documents(
            [c.embedded_content for c in chunk_candidates]
        )

        for cand, vector in zip(chunk_candidates, emb_result.vectors, strict=True):
            chunk_row = DocumentChunk(
                workspace_scope=workspace_scope,
                document_id=doc.id,
                document_version_id=doc_ver.id,
                chunk_type=cand.chunk_type,
                chunk_index=cand.chunk_index,
                section_title=cand.section_title,
                heading_path=cand.heading_path,
                page_number=cand.page_number,
                display_content=cand.display_content,
                embedded_content=cand.embedded_content,
                token_count=cand.token_count,
                authority_tier=doc.authority_tier,
                is_exception_or_supplement=doc.is_exception_or_supplement,
                high_stakes_eligible=doc.high_stakes_eligible,
                applicability=app_rules,
                access_policy_id=policy.id,
                acl_version=policy.acl_version,
                version_status=status,
                effective_date=eff_date,
                expiry_date=expiry_date,
            )
            self._session.add(chunk_row)
            await self._session.flush()

            self._session.add(
                ChunkEmbedding(
                    workspace_scope=workspace_scope,
                    chunk_id=chunk_row.id,
                    index_version_id=index_ver.id,
                    embedding=vector,
                    model_id=emb_result.model_id,
                )
            )

        await record_audit_event(
            self._session,
            workspace_scope=workspace_scope,
            event_type="DOCUMENT_INGESTED",
            target_type="document_version",
            target_id=str(doc_ver.id),
            actor_user_id=uploaded_by_id,
            metadata={
                "doc_code": doc_code,
                "version": version_number,
                "status": status,
                "chunk_count": len(chunk_candidates),
                "injection_warnings": len(parsed.injection_warnings),
            },
        )
        await self._session.commit()
        return doc_ver

    async def seed_demo_corpus_if_empty(self, corpus_dir: Path) -> int:
        """Idempotently ingest all 16 Vanguard Global Holdings PDF/DOCX policies into `demo` scope."""
        manifest_path = corpus_dir / "manifest.json"
        if not manifest_path.exists():
            return 0

        existing_count = len(
            (
                await self._session.scalars(
                    select(DocumentVersion.id).where(
                        DocumentVersion.workspace_scope == "demo"
                    )
                )
            ).all()
        )
        if existing_count > 0:
            return existing_count

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        demo_users = {
            u.email: u.id
            for u in (
                await self._session.scalars(
                    select(User).where(User.workspace_scope == "demo")
                )
            ).all()
        }

        ingested = 0
        for entry in manifest["documents"]:
            file_path = corpus_dir / entry["filename"]
            if not file_path.exists():
                continue
            raw_bytes = file_path.read_bytes()
            eff = date.fromisoformat(entry["effective_date"])
            exp = date.fromisoformat(entry["expiry_date"]) if entry.get("expiry_date") else None
            owner_id = demo_users.get(entry.get("owner_persona_email", ""))
            approver_id = demo_users.get(entry.get("approver_persona_email", ""))

            await self.ingest_document(
                workspace_scope="demo",
                filename=entry["filename"],
                raw_bytes=raw_bytes,
                title=entry["title"],
                doc_code=entry["doc_code"],
                department_code=entry["department_code"],
                domain=entry["domain"],
                document_type=entry["document_type"],
                authority_tier=int(entry["authority_tier"]),
                version_number=entry["version_number"],
                status=entry["status"],
                effective_date=eff,
                expiry_date=exp,
                access_policy_slug=entry["access_policy_slug"],
                applicability=entry["applicability"],
                is_exception_or_supplement=bool(entry.get("is_exception_or_supplement", False)),
                high_stakes_eligible=bool(entry.get("high_stakes_eligible", False)),
                uploaded_by_id=owner_id,
                approved_by_id=approver_id,
                slug_override=entry["slug"],
            )
            ingested += 1
        return ingested

    async def list_authorized_documents(
        self,
        *,
        workspace_scope: WorkspaceScope,
        satisfied_policy_ids: tuple[uuid.UUID, ...],
    ) -> list[dict[str, Any]]:
        if not satisfied_policy_ids:
            return []
        docs = (
            await self._session.scalars(
                select(Document)
                .where(
                    Document.workspace_scope == workspace_scope,
                    Document.access_policy_id.in_(satisfied_policy_ids),
                )
                .options(
                    selectinload(Document.versions),
                    selectinload(Document.access_policy),
                )
                .order_by(Document.authority_tier, Document.doc_code)
            )
        ).all()

        results: list[dict[str, Any]] = []
        for d in docs:
            latest_ver = sorted(d.versions, key=lambda v: v.created_at, reverse=True)[0] if d.versions else None
            results.append(
                {
                    "document_id": str(d.id),
                    "slug": d.slug,
                    "doc_code": d.doc_code,
                    "title": d.title,
                    "domain": d.domain,
                    "department_code": d.department_code,
                    "document_type": d.document_type,
                    "authority_tier": d.authority_tier,
                    "is_exception_or_supplement": d.is_exception_or_supplement,
                    "high_stakes_eligible": d.high_stakes_eligible,
                    "access_policy_slug": d.access_policy.slug if d.access_policy else "all_employees",
                    "version_number": latest_ver.version_number if latest_ver else "1.0",
                    "status": latest_ver.status if latest_ver else "DRAFT",
                    "effective_date": latest_ver.effective_date.isoformat() if latest_ver else None,
                    "page_count": latest_ver.page_count if latest_ver else 0,
                    "parse_quality_score": latest_ver.parse_quality_score if latest_ver else 0.0,
                    "parse_warnings": latest_ver.parse_warnings if latest_ver else [],
                }
            )
        return results
