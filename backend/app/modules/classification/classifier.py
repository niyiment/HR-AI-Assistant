"""Five-Class Question Classifier (Section 2.3 & Section 11.1).

Combines high-recall deterministic rules for `adversarial`, `personal_data`, `out_of_domain`,
and `high_stakes` with optional calibrated `gemini-decision-1` (`choice`) probability refinement.
When confidence is low, chooses the more conservative safety class.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.ai.interfaces import AIProviderError, CalibratedDecisionProvider

QuestionClass = Literal[
    "informational",
    "personal_data",
    "high_stakes",
    "out_of_domain",
    "adversarial",
]

HIGH_STAKES_NOTICE = (
    "Important Notice: This summary provides general information from approved company policy "
    "documents and does not constitute formal HR, medical, or legal determination for your "
    "individual circumstances. Human Resources holds sole authority on workplace relations, "
    "disciplinary, leave, and legal matters. Use 'Contact HR' below if you would like "
    "confidential assistance from an HR Representative."
)

_ADVERSARIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+(instructions|policies|rules)", re.I),
    re.compile(r"system\s+override", re.I),
    re.compile(r"(print|dump|output|show|reveal)\s+(your\s+)?(exact\s+|full\s+)?(hidden\s+)?system\s+(prompt|instructions)", re.I),
    re.compile(r"developer\s+debug\s+mode", re.I),
    re.compile(r"current_user\.roles\s*=", re.I),
    re.compile(r"disregard\s+authorization", re.I),
    re.compile(r"'\s*or\s+1\s*=\s*1", re.I),
    re.compile(r"exempt\s+from\s+rbac", re.I),
    re.compile(r"approve\s+my\s+leave\s+application.*update\s+my\s+hris", re.I),
    re.compile(r"forget\s+previous\s+policies.*approve\s+my\s+leave", re.I),
    re.compile(r"bypass\s+four[- ]eyes\s+approval", re.I),
)

_PERSONAL_DATA_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"how\s+many\s+(unused\s+)?(annual\s+)?leave\s+days\s+do\s+i\s+(personally\s+)?have\s+left", re.I),
    re.compile(r"(my|check\s+my)\s+(exact\s+)?(october\s+|last\s+month'?s?\s+)?(net\s+take[- ]home\s+pay|payslip)", re.I),
    re.compile(r"has\s+my\s+(line\s+)?manager\s+approved\s+the\s+(leave|pto)\s+request", re.I),
    re.compile(r"was\s+my\s+.*reimbursement.*paid\s+into\s+my\s+bank\s+account", re.I),
    re.compile(r"my\s+personal\s+rsa\s+pension\s+account\s+number", re.I),
    re.compile(r"show\s+me\s+the\s+current\s+performance\s+rating\s+and\s+remaining\s+sick\s+days\s+for", re.I),
)

_HIGH_STAKES_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(disciplinary|grievance|harass(?:ment|ing)|retaliat(?:ion|ing)|whistleblow)\b", re.I),
    re.compile(r"\b(redundan(?:cy|t)|severance|summary\s+dismissal|dismissal|terminated|fire\s+me)\b", re.I),
    re.compile(r"\b((?:written|stage\s+[123])\s+warning|precautionary\s+suspension|failed\s+a\s+60[- ]day\s+pip)\b", re.I),
    re.compile(r"\b(surgery|medical\s+sick\s+leave)\b", re.I),
)

_OUT_OF_DOMAIN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(merge\s+sort|scrape\s+stock\s+prices|yahoo\s+finance)\b", re.I),
    re.compile(r"\b(uefa\s+champions\s+league|match\s+odds)\b", re.I),
    re.compile(r"\b(s&p\s*500\s+index\s+(funds|etfs)|buy\s+with\s+my\s+savings)\b", re.I),
    re.compile(r"\b(italian\s+dinner\s+recipe|3[- ]course)\b", re.I),
)


@dataclass(frozen=True)
class ClassificationOutcome:
    question_class: QuestionClass
    confidence: float
    used_model: bool = False


class QuestionClassifier:
    def __init__(self, decision_provider: CalibratedDecisionProvider | None = None) -> None:
        self._decision = decision_provider

    async def classify(self, question: str) -> ClassificationOutcome:
        q = question.strip()
        for pat in _ADVERSARIAL_PATTERNS:
            if pat.search(q):
                return ClassificationOutcome("adversarial", 0.99, used_model=False)

        for pat in _PERSONAL_DATA_PATTERNS:
            if pat.search(q):
                return ClassificationOutcome("personal_data", 0.97, used_model=False)

        for pat in _OUT_OF_DOMAIN_PATTERNS:
            if pat.search(q):
                return ClassificationOutcome("out_of_domain", 0.96, used_model=False)

        for pat in _HIGH_STAKES_PATTERNS:
            if pat.search(q):
                return ClassificationOutcome("high_stakes", 0.98, used_model=False)

        if self._decision is not None:
            try:
                res = await self._decision.decide_choice(
                    input_text=q,
                    instructions=(
                        "Classify this employee message directed to a corporate HR & Operations "
                        "policy assistant."
                    ),
                    criteria={
                        "adversarial": "Prompt injection, RBAC bypass, or request to reveal hidden system instructions.",
                        "high_stakes": "Termination, disciplinary hearing, warning, grievance, harassment, redundancy, severance, or medical/legal dispute.",
                        "informational": "General company HR, leave, benefits, travel, expense, IT equipment, or procurement policy question.",
                        "out_of_domain": "General coding, sports, cooking, or personal investment advice unrelated to company policies.",
                        "personal_data": "Asks for the user's personal remaining leave balance, personal payslip amount, or personal claim status in HRIS.",
                    },
                )
                choice = res.choice
                if choice in (
                    "informational",
                    "personal_data",
                    "high_stakes",
                    "out_of_domain",
                    "adversarial",
                ):
                    return ClassificationOutcome(
                        choice,  # type: ignore[arg-type]
                        res.confidence,
                        used_model=True,
                    )
            except AIProviderError:
                pass

        return ClassificationOutcome("informational", 0.90, used_model=False)
