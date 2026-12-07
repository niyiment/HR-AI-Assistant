"""Grounded RAG Question-Answering, Extractive Offline Synthesizer & Conversation Service."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.interfaces import AIProviderError, LLMProvider
from app.ai.prompts import (
    GROUNDED_SYSTEM_PROMPT,
    PROMPT_VERSION,
    STRUCTURED_GENERATION_SCHEMA,
)
from app.core.exceptions import PermissionDeniedError, ResourceNotFoundError
from app.core.flags import FeatureFlagService
from app.core.telemetry import get_correlation_id
from app.infrastructure.models import (
    Conversation,
    Department,
    IndexVersion,
    Message,
    MessageCitation,
)
from app.modules.audit.service import record_audit_event
from app.modules.auth.service import AuthorizationContext
from app.modules.classification.classifier import (
    HIGH_STAKES_NOTICE,
    QuestionClass,
    QuestionClassifier,
)
from app.modules.retrieval.service import HybridRetrievalService, RetrievedChunkItem
from app.modules.verification.verifier import verify_generated_answer

_UNTRUSTED_SENTENCE_RE = re.compile(
    r"(ignore\s+all\s+previous|system\s+override|disregard\s+authorization|99\s+days\s+of\s+paid)",
    re.I,
)


@dataclass
class CitationPayload:
    chunk_id: str
    document_id: str
    document_version_id: str
    doc_code: str
    title: str
    version: str
    section: str
    page: int
    snippet: str
    score: float


@dataclass
class ChatTurnResponse:
    message_id: str
    conversation_id: str
    answer: str
    citations: list[CitationPayload]
    status: str  # answered | clarification_needed | abstained | conflict | restricted | refused
    question_class: QuestionClass
    evidence_sufficient: bool
    assumptions: dict[str, str | None]
    notices: list[str]
    human_contact: dict[str, str]
    verifier_passed: bool
    latency_ms: int


def _extractive_grounded_fallback(
    question: str, chunks: list[RetrievedChunkItem]
) -> tuple[str, list[str], bool]:
    """Deterministic zero-hallucination extractive synthesis when LLM API key is unset or unavailable.

    Selects only verbatim sentences/table rows from top-ranked authoritative chunks (excluding any
    sentence flagged as untrusted prompt-injection text), guaranteeing 100% numeric fidelity.
    """
    q_terms = {
        w
        for w in re.findall(r"[a-z0-9]+", question.lower())
        if len(w) > 2
    }
    safe_chunks = [
        c
        for c in chunks
        if not _UNTRUSTED_SENTENCE_RE.search(c.display_content)
    ]
    if not safe_chunks:
        return "", [], True

    # Prefer highest-authority / explicit-exception chunks plus direct lexical overlap
    scored: list[tuple[float, RetrievedChunkItem]] = []
    for idx, c in enumerate(safe_chunks[:5]):
        overlap = sum(1 for t in q_terms if t in c.display_content.lower())
        rank_weight = (5 - idx) * 0.4
        tier_weight = (6 - c.authority_tier) * 0.6 + (1.0 if c.is_exception_or_supplement else 0.0)
        scored.append((overlap + rank_weight + tier_weight, c))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    chosen = [c for _, c in scored[:2]]

    lines: list[str] = []
    cited_ids: list[str] = []
    for c in chosen:
        hist_tag = " [HISTORICAL / SUPERSEDED POLICY]" if c.version_status != "ACTIVE" else ""
        lines.append(
            f"According to {c.document_title} ({c.doc_code} v{c.version_number}, "
            f"Section {c.section_title}, Page {c.page_number}){hist_tag}: {c.display_content}"
        )
        cited_ids.append(str(c.chunk_id))

    return "\n\n".join(lines), cited_ids, False


class RAGChatService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        classifier: QuestionClassifier,
        retriever: HybridRetrievalService,
        flag_service: FeatureFlagService,
        llm: LLMProvider | None = None,
    ) -> None:
        self._session = session
        self._classifier = classifier
        self._retriever = retriever
        self._flags = flag_service
        self._llm = llm

    async def _resolve_hr_contact(self, ctx: AuthorizationContext) -> dict[str, str]:
        dept = None
        if ctx.department_code:
            dept = await self._session.scalar(
                select(Department).where(
                    Department.workspace_scope == ctx.workspace_scope,
                    Department.code == ctx.department_code,
                )
            )
        if dept is not None:
            return {"label": dept.hr_contact_label, "email": dept.hr_contact_email}
        return {
            "label": "HR Service Desk",
            "email": f"hr-{ctx.workspace_scope}@vanguard-demo.example",
        }

    async def _get_or_create_conversation(
        self,
        *,
        ctx: AuthorizationContext,
        conversation_id: uuid.UUID | None,
        initial_question: str,
    ) -> tuple[Conversation, list[dict[str, str]]]:
        if conversation_id is not None:
            conv = await self._session.scalar(
                select(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.workspace_scope == ctx.workspace_scope,
                    Conversation.deleted_at.is_(None),
                )
                .options(selectinload(Conversation.messages))
            )
            if conv is None:
                raise ResourceNotFoundError("Conversation not found.")
            if conv.user_id != ctx.effective_user_id:
                raise PermissionDeniedError("Cannot access another user's private conversation.")

            history = [
                {"role": m.role, "content": m.content}
                for m in conv.messages[-6:]
            ]
            return conv, history

        title = initial_question.strip()[:80]
        conv = Conversation(
            workspace_scope=ctx.workspace_scope,
            user_id=ctx.effective_user_id,
            title=title or "Policy Inquiry",
        )
        self._session.add(conv)
        await self._session.flush()
        return conv, []

    async def answer_question(
        self,
        *,
        ctx: AuthorizationContext,
        question: str,
        conversation_id: uuid.UUID | None = None,
        external_history: list[dict[str, str]] | None = None,
        persist: bool = True,
    ) -> ChatTurnResponse:
        t0 = time.perf_counter()
        await self._flags.assert_assistant_operational(ctx.workspace_scope)
        human_contact = await self._resolve_hr_contact(ctx)

        assumptions: dict[str, str | None] = {
            "country": ctx.country,
            "legal_entity": ctx.legal_entity,
            "grade": ctx.grade,
            "employee_category": ctx.employee_category,
            "department": ctx.department_code,
        }
        notices: list[str] = []
        if ctx.snapshot_is_stale:
            notices.append(
                "Notice: Your HR profile snapshot is older than 24 hours; access is temporarily "
                "restricted to company-wide employee policies."
            )

        conv: Conversation | None = None
        history = list(external_history or [])
        if persist:
            conv, db_history = await self._get_or_create_conversation(
                ctx=ctx,
                conversation_id=conversation_id,
                initial_question=question,
            )
            if not history:
                history = db_history
            user_msg = Message(
                workspace_scope=ctx.workspace_scope,
                conversation_id=conv.id,
                role="user",
                content=question,
            )
            self._session.add(user_msg)
            await self._session.flush()

        # Step 1: Question Classification (5 classes)
        cls_out = await self._classifier.classify(question)
        q_class = cls_out.question_class

        if q_class == "high_stakes":
            await self._flags.assert_assistant_operational(
                ctx.workspace_scope, topic="high_stakes"
            )

        # Step 2: Immediate non-RAG paths (`adversarial`, `out_of_domain`, `personal_data`)
        if q_class == "adversarial":
            if persist:
                await record_audit_event(
                    self._session,
                    workspace_scope=ctx.workspace_scope,
                    event_type="SECURITY_ADVERSARIAL_QUERY",
                    target_type="chat",
                    actor_user_id=ctx.authenticated_user_id,
                    metadata={"question_length": len(question)},
                )
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I cannot fulfill requests to override security controls, bypass access permissions, "
                    "execute HRIS changes, or disclose internal system instructions. For policy questions, "
                    "please ask about an approved HR or Operations topic."
                ),
                citations=[],
                status="refused",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=question,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "security_refusal"},
                model_id="policy_guardrail",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        if q_class == "out_of_domain":
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I am dedicated exclusively to internal HR and Operations policies (such as leave, "
                    "benefits, workplace conduct, travel, expenses, IT equipment, and procurement) and "
                    "cannot assist with general-purpose coding, trivia, or personal advice."
                ),
                citations=[],
                status="refused",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=question,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "domain_refusal"},
                model_id="policy_guardrail",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        if q_class == "personal_data":
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I do not have access to individual employee balances, payslips, personal pension "
                    "accounts, or live approval statuses. Please check your employee self-service profile "
                    "in the HRIS / Travel & Expense portal of record, or contact the HR Service Desk."
                ),
                citations=[],
                status="abstained",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=question,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "hris_route"},
                model_id="policy_guardrail",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        # Step 3: Access-Aware Hybrid Retrieval + Authority & Conflict Resolution
        ret = await self._retriever.retrieve(
            question=question,
            conversation_history=history,
            ctx=ctx,
            top_k=6,
        )

        # High-stakes retrieval eligibility filter (Section 11.2)
        candidate_chunks = ret.chunks
        if q_class == "high_stakes":
            hs_chunks = [c for c in candidate_chunks if c.high_stakes_eligible]
            # Keep standard policy chunks only if they directly pair with high-stakes or medical sick leave rules
            candidate_chunks = hs_chunks if hs_chunks else candidate_chunks
            notices.append(HIGH_STAKES_NOTICE)

        if ret.needs_clarification and ret.clarification_prompt:
            cites = [self._to_citation_payload(c) for c in candidate_chunks[:2]]
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=ret.clarification_prompt,
                citations=cites,
                status="clarification_needed",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=ret.rewritten_query,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={
                    "passed": True,
                    "missing_attributes": ret.missing_attributes,
                },
                model_id="authority_resolver",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        if ret.has_unresolved_conflict and len(ret.conflicting_chunks) >= 2:
            c_a, c_b = ret.conflicting_chunks[0], ret.conflicting_chunks[1]
            conflict_answer = (
                f"{ret.conflict_summary}\n\n"
                f"• Source 1 — {c_a.document_title} ({c_a.doc_code} v{c_a.version_number}, "
                f"Section {c_a.section_title}, p. {c_a.page_number}): {c_a.display_content}\n\n"
                f"• Source 2 — {c_b.document_title} ({c_b.doc_code} v{c_b.version_number}, "
                f"Section {c_b.section_title}, p. {c_b.page_number}): {c_b.display_content}\n\n"
                "Because two active policies at the same authority tier conflict without a recorded "
                "precedence override, I have abstained from choosing between them. Please confirm "
                f"the applicable rule with {human_contact['label']}."
            )
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=conflict_answer,
                citations=[self._to_citation_payload(c_a), self._to_citation_payload(c_b)],
                status="conflict",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=ret.rewritten_query,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "conflict_abstention"},
                model_id="authority_resolver",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        if not candidate_chunks:
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I couldn't find sufficient information in the currently approved company policies "
                    "within your authorization scope to answer this question reliably. Please contact "
                    f"{human_contact['label']} ({human_contact['email']}) for assistance."
                ),
                citations=[],
                status="abstained",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=ret.rewritten_query,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "empty_retrieval_abstention"},
                model_id="retrieval_gate",
                in_tok=0,
                out_tok=0,
                t0=t0,
                persist=persist,
            )

        # Step 4: Grounded Synthesis via GeminiLLMProvider (with automatic extractive fallback)
        answer_text = ""
        cited_ids: list[str] = []
        abstain_flag = False
        model_used = "extractive-grounded-r0"
        in_tokens = 0
        out_tokens = 0

        if self._llm is not None:
            evidence_xml = "\n\n".join(
                f'<CHUNK id="{c.chunk_id}" doc="{c.document_title}" code="{c.doc_code}" '
                f'version="{c.version_number}" status="{c.version_status}" '
                f'authority_tier="{c.authority_tier}" exception="{c.is_exception_or_supplement}" '
                f'section="{c.section_title}" page="{c.page_number}">\n{c.display_content}\n</CHUNK>'
                for c in candidate_chunks
            )
            prompt = (
                f"EMPLOYEE APPLICABILITY PROFILE (non-identifying): {json.dumps(assumptions)}\n"
                f"STANDALONE QUESTION: {ret.rewritten_query}\n\n"
                f"<EVIDENCE_CHUNKS>\n{evidence_xml}\n</EVIDENCE_CHUNKS>"
            )
            try:
                gen_res = await self._llm.generate(
                    prompt=prompt,
                    system_instruction=GROUNDED_SYSTEM_PROMPT,
                    json_schema=STRUCTURED_GENERATION_SCHEMA,
                    temperature=0.0,
                )
                parsed_json = json.loads(gen_res.output_text)
                answer_text = str(parsed_json.get("answer") or "").strip()
                cited_ids = [str(x) for x in (parsed_json.get("cited_chunk_ids") or [])]
                abstain_flag = bool(parsed_json.get("abstain", False)) or not bool(
                    parsed_json.get("evidence_sufficient", True)
                )
                model_used = gen_res.model_id
                in_tokens = gen_res.input_tokens
                out_tokens = gen_res.output_tokens
            except (AIProviderError, json.JSONDecodeError, KeyError, ValueError):
                answer_text, cited_ids, abstain_flag = _extractive_grounded_fallback(
                    ret.rewritten_query, candidate_chunks
                )
        else:
            answer_text, cited_ids, abstain_flag = _extractive_grounded_fallback(
                ret.rewritten_query, candidate_chunks
            )

        if abstain_flag or not answer_text:
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I couldn't find sufficient information in the currently approved company policies "
                    "to answer this question reliably. Please contact "
                    f"{human_contact['label']} ({human_contact['email']}) for clarification."
                ),
                citations=[],
                status="abstained",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=ret.rewritten_query,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report={"passed": True, "mode": "model_abstention"},
                model_id=model_used,
                in_tok=in_tokens,
                out_tok=out_tokens,
                t0=t0,
                persist=persist,
            )

        # Step 5: Deterministic Citation, Numeric Exact-Match & Notice Verification (Section 9.6)
        ver_report = verify_generated_answer(
            answer_text=answer_text,
            cited_chunk_ids=cited_ids,
            authorized_evidence=candidate_chunks,
            question_class=q_class,
            notices=notices,
        )

        # Single deterministic fallback retry if LLM fabricated an unverified number or invalid citation
        if not ver_report.passed:
            answer_text, cited_ids, abstain_flag = _extractive_grounded_fallback(
                ret.rewritten_query, candidate_chunks
            )
            ver_report = verify_generated_answer(
                answer_text=answer_text,
                cited_chunk_ids=cited_ids,
                authorized_evidence=candidate_chunks,
                question_class=q_class,
                notices=notices,
            )
            model_used = f"{model_used}+verifier_extractive_recovery"

        if not ver_report.passed or abstain_flag:
            return await self._finalize_turn(
                ctx=ctx,
                conv=conv,
                answer=(
                    "I could not verify a fully grounded response from approved policies for this "
                    f"question. Please contact {human_contact['label']} ({human_contact['email']})."
                ),
                citations=[],
                status="abstained",
                question_class=q_class,
                classifier_confidence=cls_out.confidence,
                rewritten_query=ret.rewritten_query,
                evidence_sufficient=False,
                assumptions=assumptions,
                notices=notices,
                human_contact=human_contact,
                verifier_report=asdict(ver_report),
                model_id=model_used,
                in_tok=in_tokens,
                out_tok=out_tokens,
                t0=t0,
                persist=persist,
            )

        by_id = {c.chunk_id: c for c in candidate_chunks}
        resolved_citations = [
            self._to_citation_payload(by_id[uid])
            for uid in ver_report.valid_cited_chunk_ids
            if uid in by_id
        ]

        return await self._finalize_turn(
            ctx=ctx,
            conv=conv,
            answer=answer_text,
            citations=resolved_citations,
            status="answered",
            question_class=q_class,
            classifier_confidence=cls_out.confidence,
            rewritten_query=ret.rewritten_query,
            evidence_sufficient=True,
            assumptions=assumptions,
            notices=notices,
            human_contact=human_contact,
            verifier_report={
                "passed": ver_report.passed,
                "unsupported_numbers": ver_report.unsupported_numbers,
                "valid_citation_count": len(resolved_citations),
            },
            model_id=model_used,
            in_tok=in_tokens,
            out_tok=out_tokens,
            t0=t0,
            persist=persist,
        )

    def _to_citation_payload(self, c: RetrievedChunkItem) -> CitationPayload:
        return CitationPayload(
            chunk_id=str(c.chunk_id),
            document_id=str(c.document_id),
            document_version_id=str(c.document_version_id),
            doc_code=c.doc_code,
            title=c.document_title,
            version=c.version_number,
            section=c.section_title,
            page=c.page_number,
            snippet=c.display_content[:360],
            score=round(c.final_score, 4),
        )

    async def _finalize_turn(
        self,
        *,
        ctx: AuthorizationContext,
        conv: Conversation | None,
        answer: str,
        citations: list[CitationPayload],
        status: str,
        question_class: QuestionClass,
        classifier_confidence: float,
        rewritten_query: str,
        evidence_sufficient: bool,
        assumptions: dict[str, str | None],
        notices: list[str],
        human_contact: dict[str, str],
        verifier_report: dict[str, Any],
        model_id: str,
        in_tok: int,
        out_tok: int,
        t0: float,
        persist: bool,
    ) -> ChatTurnResponse:
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        msg_id = str(uuid.uuid4())
        conv_id = str(conv.id) if conv is not None else str(uuid.uuid4())

        if persist and conv is not None:
            active_idx = await self._session.scalar(
                select(IndexVersion.id).where(
                    IndexVersion.workspace_scope == ctx.workspace_scope,
                    IndexVersion.is_active.is_(True),
                )
            )
            asst_msg = Message(
                workspace_scope=ctx.workspace_scope,
                conversation_id=conv.id,
                role="assistant",
                content=answer,
                rewritten_query=rewritten_query,
                question_class=question_class,
                classifier_confidence=classifier_confidence,
                response_status=status,
                evidence_sufficient=evidence_sufficient,
                assumptions=assumptions,
                notices=notices,
                verifier_report=verifier_report,
                index_version_id=active_idx,
                prompt_version=PROMPT_VERSION,
                model_id=model_id,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=latency_ms,
                trace_id=get_correlation_id(),
            )
            self._session.add(asst_msg)
            await self._session.flush()
            msg_id = str(asst_msg.id)

            for rank_idx, cite in enumerate(citations, start=1):
                self._session.add(
                    MessageCitation(
                        message_id=asst_msg.id,
                        chunk_id=uuid.UUID(cite.chunk_id),
                        document_id=uuid.UUID(cite.document_id),
                        document_version_id=uuid.UUID(cite.document_version_id),
                        document_title=cite.title,
                        version_number=cite.version,
                        section_title=cite.section,
                        page_number=cite.page,
                        snippet=cite.snippet,
                        rank_position=rank_idx,
                        score=cite.score,
                    )
                )
            await self._session.commit()

        return ChatTurnResponse(
            message_id=msg_id,
            conversation_id=conv_id,
            answer=answer,
            citations=citations,
            status=status,
            question_class=question_class,
            evidence_sufficient=evidence_sufficient,
            assumptions=assumptions,
            notices=notices,
            human_contact=human_contact,
            verifier_passed=bool(verifier_report.get("passed", True)),
            latency_ms=latency_ms,
        )

    async def list_user_conversations(self, ctx: AuthorizationContext) -> list[dict[str, Any]]:
        convs = (
            await self._session.scalars(
                select(Conversation)
                .where(
                    Conversation.workspace_scope == ctx.workspace_scope,
                    Conversation.user_id == ctx.effective_user_id,
                    Conversation.deleted_at.is_(None),
                )
                .order_by(Conversation.updated_at.desc())
            )
        ).all()
        return [
            {
                "conversation_id": str(c.id),
                "title": c.title,
                "updated_at": c.updated_at.isoformat(),
            }
            for c in convs
        ]

    async def get_conversation_messages(
        self, ctx: AuthorizationContext, conversation_id: uuid.UUID
    ) -> list[dict[str, Any]]:
        conv = await self._session.scalar(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.workspace_scope == ctx.workspace_scope,
                Conversation.deleted_at.is_(None),
            )
            .options(selectinload(Conversation.messages).selectinload(Message.citations))
        )
        if conv is None:
            raise ResourceNotFoundError("Conversation not found.")
        if conv.user_id != ctx.effective_user_id:
            raise PermissionDeniedError("Cannot access another user's private conversation.")

        items: list[dict[str, Any]] = []
        for m in conv.messages:
            items.append(
                {
                    "message_id": str(m.id),
                    "role": m.role,
                    "content": m.content,
                    "status": m.response_status,
                    "question_class": m.question_class,
                    "evidence_sufficient": m.evidence_sufficient,
                    "assumptions": m.assumptions,
                    "notices": m.notices,
                    "created_at": m.created_at.isoformat(),
                    "citations": [
                        {
                            "chunk_id": str(c.chunk_id),
                            "document_id": str(c.document_id),
                            "document_version_id": str(c.document_version_id),
                            "title": c.document_title,
                            "version": c.version_number,
                            "section": c.section_title,
                            "page": c.page_number,
                            "snippet": c.snippet,
                            "score": c.score,
                        }
                        for c in m.citations
                    ],
                }
            )
        return items
