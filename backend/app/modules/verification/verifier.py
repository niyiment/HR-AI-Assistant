"""Answer Verifier — Citation Integrity, Numeric Exact-Match & High-Stakes Notice Checks (Section 9.6)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from app.modules.classification.classifier import HIGH_STAKES_NOTICE, QuestionClass
from app.modules.retrieval.service import RetrievedChunkItem

# Extract standalone numeric tokens (integers, decimals, percentages, comma-grouped thousands)
_NUMBER_TOKEN_RE = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?%?\b")
# Strip structural identifiers like `Section 2.1`, `POL-HR-001`, `v2026.1`, `L1`..`L6` before checking numbers
_DOC_META_STRIP_RE = re.compile(
    r"\b(?:Section\s+\d+(?:\.\d+)*|Page\s+\d+|Tier\s+[1-5]|Stage\s+[1-3]|L[1-6]|v?\d{4}\.\d+|[A-Z]{2,4}-[A-Z]{2,4}-\d{3})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    valid_cited_chunk_ids: list[uuid.UUID]
    unsupported_numbers: list[str] = field(default_factory=list)
    high_stakes_notice_present: bool = True
    failure_reasons: list[str] = field(default_factory=list)


def _normalize_number(token: str) -> str:
    return token.replace(",", "").rstrip("%")


def verify_generated_answer(
    *,
    answer_text: str,
    cited_chunk_ids: list[str],
    authorized_evidence: list[RetrievedChunkItem],
    question_class: QuestionClass,
    notices: list[str],
) -> VerificationReport:
    evidence_by_id = {str(c.chunk_id): c for c in authorized_evidence}
    failures: list[str] = []

    # 1. Citation Check: Every cited chunk MUST map to an authorized retrieved chunk
    valid_uuids: list[uuid.UUID] = []
    for raw_id in cited_chunk_ids:
        if raw_id in evidence_by_id:
            valid_uuids.append(evidence_by_id[raw_id].chunk_id)
        else:
            failures.append(f"Invalid or unauthorized citation reference: {raw_id}")

    if not valid_uuids:
        failures.append("Answer cited zero valid authorized evidence chunks.")

    # 2. Numeric Check: Every numeric value in the answer must appear in the cited evidence text
    cited_text_corpus = " ".join(
        evidence_by_id[str(uid)].display_content for uid in valid_uuids
    )
    cited_text_with_versions = (
        cited_text_corpus
        + " "
        + " ".join(evidence_by_id[str(uid)].version_number for uid in valid_uuids)
    )
    allowed_numbers = {
        _normalize_number(tok)
        for tok in _NUMBER_TOKEN_RE.findall(cited_text_with_versions)
    }

    cleaned_answer = _DOC_META_STRIP_RE.sub(" ", answer_text)
    answer_numbers = [
        tok for tok in _NUMBER_TOKEN_RE.findall(cleaned_answer)
    ]
    unsupported = sorted(
        {
            tok
            for tok in answer_numbers
            if _normalize_number(tok) not in allowed_numbers
        }
    )
    if unsupported:
        failures.append(
            f"Unsupported numeric values not found in cited evidence: {', '.join(unsupported)}"
        )

    # 3. High-Stakes Notice Check (Section 11.2)
    notice_ok = True
    if question_class == "high_stakes" and HIGH_STAKES_NOTICE not in notices:
        notice_ok = False
        failures.append("High-stakes answer missing mandatory HR/Legal escalation notice.")

    return VerificationReport(
        passed=(len(failures) == 0),
        valid_cited_chunk_ids=valid_uuids,
        unsupported_numbers=unsupported,
        high_stakes_notice_present=notice_ok,
        failure_reasons=failures,
    )
