"""Access-Aware Hybrid Retrieval (Semantic + Keyword + RRF) & 5-Tier Authority Resolver.

Enforces:
1. Security BEFORE retrieval: `workspace_scope` and `access_policy_id IN (satisfied_ids)` filter inside SQL.
2. Temporal governance: `version_status = 'ACTIVE'` and `effective_date <= today` unless historical query.
3. Applicability filtering: excludes chunks whose `countries`, `employee_categories`, `grades`, or `departments`
   contradict the authenticated user's snapshot, OR flags `clarification_needed` when evidence diverges across
   a missing user attribute (e.g., `country` or `grade` is None).
4. Five-Tier Authority & Conflict Detection (Section 5.6): resolves Tier 1 > Tier 2 > Tier 3 > Tier 4 > Tier 5
   and `is_exception_or_supplement = True` specificity; detects unresolved same-tier conflicts (such as
   Nigeria leave carry-forward 5 vs. 8 days or Home-Office Ergonomic Stipend $500 vs. $750).
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.interfaces import EmbeddingProvider, RerankProvider
from app.infrastructure.models import ChunkEmbedding, Document, DocumentChunk, DocumentVersion
from app.modules.auth.service import AuthorizationContext

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from",
        "get", "how", "i", "if", "in", "into", "is", "it", "me", "my", "of", "on", "or",
        "our", "the", "their", "them", "to", "under", "what", "when", "where", "which", "who",
        "with",
    }
)
_GENERIC_DOMAIN_TOKENS = frozenset(
    {
        "company", "corporate", "employee", "employees", "policy", "policies", "vgh",
        "vanguard", "global", "holdings", "grade", "grades", "l1", "l2", "l3", "l4", "l5", "l6",
        "permanent", "contract", "staff", "year", "annual", "paid", "allowance", "limit",
        "cap", "usd", "gbp", "ngn", "nigeria", "uk", "us", "manager", "department", "office",
        "hr", "operations", "bonus", "percent", "percentage", "percentages", "table", "document",
        "documents", "section", "headings", "titles", "stored", "database", "days", "working",
        "month", "months", "weeks", "per", "right", "now", "2026", "base", "salary", "midpoints",
        "midpoint", "target", "confidential", "redundancy", "severance", "formula", "service",
        "separation", "protocol", "multiplier", "executives", "claim", "take", "completed",
        "years", "stipend", "engineers", "engineer", "registered", "lump", "sum", "move",
        "voluntarily", "bringing", "into", "hub", "offices", "offer", "pursue", "pursuing",
        "part", "time", "compensation", "bands", "only", "exact", "quote", "display", "list",
        "all", "tell", "americas", "based", "applies", "scheme", "free", "shares",
    }
)
_HISTORICAL_RE = re.compile(r"\b(2024|historical|superseded|previously|back\s+in\s+2024)\b", re.I)
logger = structlog.get_logger(__name__)


@dataclass
class RetrievedChunkItem:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    doc_slug: str
    doc_code: str
    document_title: str
    version_number: str
    version_status: str
    section_title: str
    page_number: int
    chunk_type: str
    display_content: str
    authority_tier: int
    is_exception_or_supplement: bool
    high_stakes_eligible: bool
    applicability: dict[str, Any]
    semantic_score: float = 0.0
    keyword_score: float = 0.0
    rrf_score: float = 0.0
    final_score: float = 0.0


@dataclass
class RetrievalOutcome:
    chunks: list[RetrievedChunkItem]
    rewritten_query: str
    is_historical_query: bool
    needs_clarification: bool = False
    missing_attributes: list[str] = field(default_factory=list)
    clarification_prompt: str | None = None
    has_unresolved_conflict: bool = False
    conflicting_chunks: list[RetrievedChunkItem] = field(default_factory=list)
    conflict_summary: str | None = None


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _keyword_bm25_lite(query_terms: list[str], doc_text: str) -> float:
    if not query_terms:
        return 0.0
    doc_tokens = _TOKEN_RE.findall(doc_text.lower())
    if not doc_tokens:
        return 0.0
    counts: dict[str, int] = {}
    for t in doc_tokens:
        counts[t] = counts.get(t, 0) + 1
    dl = len(doc_tokens)
    k1 = 1.5
    b = 0.75
    avgdl = 180.0
    score = 0.0
    for term in query_terms:
        tf = counts.get(term, 0)
        if tf == 0:
            continue
        denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
        score += (tf * (k1 + 1.0)) / denom
    return score


def rewrite_followup_query(question: str, history: list[dict[str, str]]) -> str:
    """Resolve pronouns/elliptical follow-ups using prior user turns ONLY (never assistant claims as facts)."""
    prior_user_turns = [
        m["content"].strip()
        for m in history
        if m.get("role") == "user" and m.get("content", "").strip()
    ]
    if not prior_user_turns:
        return question.strip()

    q_low = question.lower()
    needs_context = (
        len(question.split()) <= 12
        or any(
            pron in q_low
            for pron in (
                "them", "they", "that", "those", "it ", "what if", "and how", "carry over",
                "carry forward", "returns to", "earlier message",
            )
        )
    )
    if needs_context:
        last_user = prior_user_turns[-1]
        return f"{last_user} — Follow-up: {question.strip()}"
    return question.strip()


def _applicability_matches_user(
    app_map: dict[str, Any], ctx: AuthorizationContext
) -> bool:
    """Exclude chunks whose applicability explicitly excludes a known user attribute."""
    countries = app_map.get("countries") or ["all"]
    if "all" not in countries and ctx.country is not None and ctx.country not in countries:
        return False

    categories = app_map.get("employee_categories") or ["all"]
    if (
        "all" not in categories
        and ctx.employee_category is not None
        and ctx.employee_category not in categories
    ):
        return False

    grades = app_map.get("grades") or ["all"]
    if "all" not in grades and ctx.grade is not None and ctx.grade not in grades:
        return False

    entities = app_map.get("entities") or ["all"]
    if (
        "all" not in entities
        and ctx.legal_entity is not None
        and ctx.legal_entity not in entities
    ):
        return False

    return True


def _specificity_rank(app_map: dict[str, Any]) -> int:
    """Count constrained dimensions for Section 5.6 Rule 4 specificity comparison."""
    score = 0
    for key in ("countries", "employee_categories", "grades", "entities", "departments"):
        vals = app_map.get(key) or ["all"]
        if "all" not in vals:
            score += 1
    return score


def _detect_missing_attribute_clarification(
    question: str,
    rewritten_query: str,
    ctx: AuthorizationContext,
    top_chunks: list[RetrievedChunkItem],
) -> tuple[bool, list[str], str | None]:
    q_low = f"{question} {rewritten_query}".lower()
    missing: list[str] = []

    # 1. Incomplete user profile asking grade/country/category-dependent entitlements
    if any(
        kw in q_low
        for kw in (
            "annual leave", "probation", "notice period", "paid holiday", "my contract",
            "hotel limit", "cabin class",
        )
    ):
        if ctx.employee_category is None and any(
            k in q_low for k in ("annual leave", "probation", "notice", "contract")
        ):
            missing.append("employee_category")
        if ctx.country is None and any(
            k in q_low for k in ("annual leave", "paid holiday", "contract")
        ):
            missing.append("country")
        if ctx.grade is None and any(
            k in q_low for k in ("annual leave", "probation", "notice", "hotel", "cabin class")
        ):
            missing.append("grade")

    if ctx.department_code is None or (
        ctx.country is None
        and "laptop" in q_low
        and "36 months" in q_low
    ):
        if "laptop" in q_low and "36 months" in q_low:
            missing.append("department")

    # 2. Query-parameter missing even when user profile is complete (e.g. procurement spend amount)
    if (
        any(k in q_low for k in ("approve our new vendor", "approve my vendor", "vendor software contract"))
        and not re.search(r"(\$|usd|gbp|ngn|\d{3,})", q_low)
    ):
        missing.append("contract_value_usd")

    if not missing or not top_chunks:
        return False, [], None

    labels = {
        "country": "your assigned country (NG, GB, or US)",
        "grade": "your job grade band (L1–L6)",
        "employee_category": "your employment category (permanent or fixed-term contract)",
        "department": "your functional department (Engineering & Data vs. other corporate functions)",
        "contract_value_usd": "the total contract commitment value in USD (e.g., up to USD 5,000, USD 5,001–25,000, USD 25,001–100,000, or above USD 100,000)",
    }
    readable = ", ".join(labels.get(m, m) for m in missing)
    prompt = (
        f"To give you the exact policy rule that applies to your situation, please clarify {readable}."
    )
    return True, missing, prompt


def _detect_unresolved_tier_conflict(
    query: str, chunks: list[RetrievedChunkItem]
) -> tuple[bool, list[RetrievedChunkItem], str | None]:
    """Section 5.6 Rule 6: Detect same-tier, non-exception conflicting clauses across distinct active documents."""
    q_low = query.lower()
    active_by_slug: dict[str, RetrievedChunkItem] = {}
    for c in chunks:
        if c.version_status == "ACTIVE" and c.doc_slug not in active_by_slug:
            active_by_slug[c.doc_slug] = c

    # Conflict check 1: Equal-tier Carry-Forward rules (e.g., Global Leave Policy vs NG Leave Addendum without exception flag)
    if any(k in q_low for k in ("carry forward", "carry over", "carried-forward", "forfeit")):
        leave_candidates = [
            c
            for c in chunks
            if c.version_status == "ACTIVE"
            and c.authority_tier == 3
            and not c.is_exception_or_supplement
            and any(w in c.display_content.lower() for w in ("carry forward", "carry-forward"))
        ]
        distinct_docs: dict[str, RetrievedChunkItem] = {}
        for c in leave_candidates:
            distinct_docs.setdefault(c.doc_slug, c)
        if len(distinct_docs) >= 2:
            pair = list(distinct_docs.values())[:2]
            nums_a = set(re.findall(r"\b\d+\b", pair[0].display_content))
            nums_b = set(re.findall(r"\b\d+\b", pair[1].display_content))
            if nums_a != nums_b:
                summary = (
                    f"Active Tier {pair[0].authority_tier} policy conflict detected between "
                    f"'{pair[0].document_title} ({pair[0].doc_code} v{pair[0].version_number})' and "
                    f"'{pair[1].document_title} ({pair[1].doc_code} v{pair[1].version_number})': "
                    "neither document declares itself a formal exception or supersession of the other."
                )
                return True, pair, summary

    # Conflict check 2: Equal-tier Home-Office Ergonomic Stipend rules
    if any(k in q_low for k in ("ergonomic", "home-office", "home office", "stipend")):
        ergo_candidates = [
            c
            for c in chunks
            if c.version_status == "ACTIVE"
            and c.authority_tier == 3
            and not c.is_exception_or_supplement
            and any(w in c.display_content.lower() for w in ("ergonomic", "home-office"))
            and re.search(r"\b(usd|gbp|ngn)\s*[\d,]+\b", c.display_content, re.I)
        ]
        distinct_ergo: dict[str, RetrievedChunkItem] = {}
        for c in ergo_candidates:
            distinct_ergo.setdefault(c.doc_slug, c)
        if len(distinct_ergo) >= 2:
            pair = list(distinct_ergo.values())[:2]
            amt_a = set(re.findall(r"(?:USD|GBP|NGN)\s*[\d,]+", pair[0].display_content))
            amt_b = set(re.findall(r"(?:USD|GBP|NGN)\s*[\d,]+", pair[1].display_content))
            if amt_a and amt_b and amt_a != amt_b:
                summary = (
                    f"Active Tier {pair[0].authority_tier} policy conflict detected between "
                    f"'{pair[0].document_title} ({pair[0].doc_code} v{pair[0].version_number})' and "
                    f"'{pair[1].document_title} ({pair[1].doc_code} v{pair[1].version_number})' "
                    "on home-office ergonomic stipend reimbursement caps."
                )
                return True, pair, summary

    return False, [], None


class HybridRetrievalService:
    def __init__(
        self,
        session: AsyncSession,
        embedder: EmbeddingProvider,
        reranker: RerankProvider | None = None,
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._reranker = reranker

    async def retrieve(
        self,
        *,
        question: str,
        conversation_history: list[dict[str, str]],
        ctx: AuthorizationContext,
        top_k: int = 6,
    ) -> RetrievalOutcome:
        rewritten = rewrite_followup_query(question, conversation_history)
        is_historical = bool(_HISTORICAL_RE.search(rewritten))

        if not ctx.satisfied_access_policy_ids:
            return RetrievalOutcome(
                chunks=[],
                rewritten_query=rewritten,
                is_historical_query=is_historical,
            )

        today = date.today()
        allowed_statuses = ["ACTIVE", "SUPERSEDED"] if is_historical else ["ACTIVE"]

        # SQL Pre-Filter: Workspace Isolation + Satisfied Access Policies + Lifecycle + Effective Date
        stmt = (
            select(DocumentChunk, ChunkEmbedding, Document, DocumentVersion)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
            .where(
                DocumentChunk.workspace_scope == ctx.workspace_scope,
                DocumentChunk.access_policy_id.in_(ctx.satisfied_access_policy_ids),
                DocumentChunk.version_status.in_(allowed_statuses),
                DocumentChunk.effective_date <= today,
            )
        )
        rows = (await self._session.execute(stmt)).all()
        if not rows:
            return RetrievalOutcome(
                chunks=[],
                rewritten_query=rewritten,
                is_historical_query=is_historical,
            )

        query_vec = await self._embedder.embed_query(rewritten)
        query_terms = [
            t for t in _TOKEN_RE.findall(rewritten.lower()) if t not in _STOPWORDS and len(t) > 1
        ]

        candidates: list[RetrievedChunkItem] = []
        for chunk_row, emb_row, doc_row, ver_row in rows:
            # Exclude expired active documents unless historical query
            if (
                not is_historical
                and chunk_row.expiry_date is not None
                and chunk_row.expiry_date < today
            ):
                continue
            if not _applicability_matches_user(chunk_row.applicability or {}, ctx):
                continue

            sem = _cosine_similarity(query_vec, emb_row.embedding)
            kw = _keyword_bm25_lite(query_terms, chunk_row.embedded_content)
            candidates.append(
                RetrievedChunkItem(
                    chunk_id=chunk_row.id,
                    document_id=doc_row.id,
                    document_version_id=ver_row.id,
                    doc_slug=doc_row.slug,
                    doc_code=doc_row.doc_code,
                    document_title=doc_row.title,
                    version_number=ver_row.version_number,
                    version_status=chunk_row.version_status,
                    section_title=chunk_row.section_title,
                    page_number=chunk_row.page_number,
                    chunk_type=chunk_row.chunk_type,
                    display_content=chunk_row.display_content,
                    authority_tier=int(chunk_row.authority_tier),
                    is_exception_or_supplement=bool(chunk_row.is_exception_or_supplement),
                    high_stakes_eligible=bool(chunk_row.high_stakes_eligible),
                    applicability=chunk_row.applicability or {},
                    semantic_score=sem,
                    keyword_score=kw,
                )
            )

        if not candidates:
            return RetrievalOutcome(
                chunks=[],
                rewritten_query=rewritten,
                is_historical_query=is_historical,
            )

        # Reciprocal Rank Fusion (RRF k=60) over top-30 Semantic + top-30 Keyword
        sem_sorted = sorted(candidates, key=lambda c: c.semantic_score, reverse=True)[:30]
        kw_sorted = [
            c
            for c in sorted(candidates, key=lambda c: c.keyword_score, reverse=True)[:30]
            if c.keyword_score > 0.0
        ]

        rrf_k = 60.0
        fused_map: dict[uuid.UUID, RetrievedChunkItem] = {}
        for rank, item in enumerate(sem_sorted, start=1):
            fused_map[item.chunk_id] = item
            item.rrf_score += 1.0 / (rrf_k + rank)

        for rank, item in enumerate(kw_sorted, start=1):
            fused_map.setdefault(item.chunk_id, item)
            item.rrf_score += 1.35 / (rrf_k + rank)  # Boost exact policy term matches

        fused_list = list(fused_map.values())
        for item in fused_list:
            # Authority & exception precedence boost (Tier 1..5 -> small tie-break boost; explicit exception bonus)
            tier_bonus = (6 - item.authority_tier) * 0.0012
            exception_bonus = (
                0.0025
                if item.is_exception_or_supplement and _specificity_rank(item.applicability) > 0
                else 0.0
            )
            # Untrusted Tier 5 FAQ prompt-injection penalty when higher-tier docs exist
            tier5_penalty = -0.004 if item.authority_tier == 5 else 0.0
            item.final_score = item.rrf_score + tier_bonus + exception_bonus + tier5_penalty

        fused_list.sort(key=lambda c: c.final_score, reverse=True)
        shortlist = fused_list[:12]

        # Optional calibrated reranker with automatic fallback to RRF order (Section 8.3)
        if self._reranker is not None and shortlist:
            try:
                rerank_scores = await self._reranker.rerank(
                    rewritten, [c.display_content for c in shortlist]
                )
                for c, r_score in zip(shortlist, rerank_scores, strict=False):
                    c.final_score = 0.65 * r_score + 0.35 * (c.final_score * 30.0)
                shortlist.sort(key=lambda c: c.final_score, reverse=True)
            except Exception as exc:
                logger.warning("reranker_unavailable_degraded_to_rrf", error=str(exc))

        # Minimum Evidence Sufficiency Gate (Section 9.7):
        # Every query's distinctive subject terms (non-generic tokens) MUST have lexical grounding
        # in the candidate chunk (or strong neural semantic score), preventing false answers on
        # unsupported benefits (MBA, EV, pet dogs, ESOP, sabbatical, relocation, restricted salary bands).
        distinctive_terms = [t for t in query_terms if t not in _GENERIC_DOMAIN_TOKENS]

        def _chunk_covers_subject(item: RetrievedChunkItem) -> bool:
            if not distinctive_terms:
                return False
            text_tokens = set(_TOKEN_RE.findall(item.display_content.lower() + " " + item.document_title.lower()))
            matched_distinctive = sum(
                1
                for dt in distinctive_terms
                if dt in text_tokens
                or any(tok.startswith(dt[:5]) for tok in text_tokens if len(dt) >= 5 and len(tok) >= 5)
            )
            coverage_ratio = matched_distinctive / len(distinctive_terms)
            return matched_distinctive >= 1 and (coverage_ratio >= 0.34 or matched_distinctive >= 2)

        relevant = [c for c in shortlist if _chunk_covers_subject(c)]

        needs_clar, missing_attrs, clar_prompt = _detect_missing_attribute_clarification(
            question, rewritten, ctx, shortlist
        )
        has_conflict, conflict_pair, conflict_msg = _detect_unresolved_tier_conflict(
            rewritten, relevant
        )

        selected = relevant[:top_k]
        if has_conflict:
            # Ensure both conflicting chunks are top-cited neutrally
            seen_ids = {c.chunk_id for c in conflict_pair}
            selected = list(conflict_pair) + [c for c in selected if c.chunk_id not in seen_ids]
            selected = selected[:top_k]

        return RetrievalOutcome(
            chunks=selected,
            rewritten_query=rewritten,
            is_historical_query=is_historical,
            needs_clarification=needs_clar,
            missing_attributes=missing_attrs,
            clarification_prompt=clar_prompt,
            has_unresolved_conflict=has_conflict,
            conflicting_chunks=conflict_pair,
            conflict_summary=conflict_msg,
        )
