"""Quote-first Pydantic schemas, escape-hatch invariants, business-rule code checks,
and tagged `<thinking>` / `<answer>` parser for P04.

Covers Rubric Items 4, 7, 8, and 9.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from src.core.runner import extract_json_payload

T = TypeVar("T", bound=BaseModel)

MIN_LATENCY_MS = 10
MAX_LATENCY_MS = 60000
MIN_EXTRACTED_CRITERIA = 1
MAX_EXTRACTED_CRITERIA = 8


class QuoteFirstCriterion(BaseModel):
    """Acceptance criterion placing `source_quote` first for grounded extraction (PE 14)."""

    model_config = ConfigDict(extra="forbid")

    # Declared first intentionally so structured generation quotes evidence before deriving fields.
    source_quote: str = Field(min_length=8, max_length=320)
    id: str = Field(pattern=r"^AC-\d{2}$")
    given: str = Field(min_length=4)
    when: str = Field(min_length=4)
    then: str = Field(min_length=4)
    priority: Literal["P0", "P1", "P2", "unknown"]
    max_latency_ms: int | None = None


class ProductionSpecExtraction(BaseModel):
    """Structured spec extraction with explicit escape-hatch status values (PE 12, PE 16)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["extracted", "cannot_extract", "insufficient_evidence"]
    feature_name: str = Field(min_length=2)
    target_release: str = Field(min_length=2)
    summary: str = Field(min_length=5, max_length=240)
    confidence: float = Field(ge=0.0, le=1.0)
    abstention_reason: str = Field(min_length=4)
    criteria: list[QuoteFirstCriterion]


class FastTriageDecision(BaseModel):
    """Direct machine-read JSON schema for low-latency triage route (no <thinking> tag)."""

    model_config = ConfigDict(extra="forbid")

    severity: Literal["P0", "P1", "P2", "unknown"]
    owner_team: Literal["payments", "auth", "frontend", "infra", "unknown"]
    escalate_immediately: bool
    summary: str = Field(min_length=5, max_length=160)


class AuditableRiskAssessment(BaseModel):
    """High-stakes risk review schema paired with `<thinking>` / `<answer>` tagged reasoning."""

    model_config = ConfigDict(extra="forbid")

    evidence_quotes: list[str]
    decision: Literal["approve", "approve_with_conditions", "block", "insufficient_evidence"]
    blocking_factors: list[str]
    missing_information: list[str]
    summary: str = Field(min_length=5, max_length=220)


@dataclass(frozen=True)
class BusinessRuleReport:
    passed: bool
    violations: list[str]
    grounded_quotes: int
    strict_substring_quotes: int
    total_quotes: int


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _is_quote_grounded(quote: str, source_doc: str) -> tuple[bool, bool]:
    """Return `(grounded, strict_substring_match)`."""
    norm_quote = _normalize_text(quote)
    norm_doc = _normalize_text(source_doc)
    if norm_quote and norm_quote in norm_doc:
        return True, True

    quote_tokens = _tokenize(quote)
    if not quote_tokens:
        return False, False
    doc_tokens = _tokenize(source_doc)
    overlap = len(quote_tokens & doc_tokens) / len(quote_tokens)
    return overlap >= 0.85, False


def validate_extraction_business_rules(
    extraction: ProductionSpecExtraction,
    source_document: str,
) -> BusinessRuleReport:
    """Enforce deterministic range, ID-order, escape-hatch, and citation rules in code."""
    violations: list[str] = []
    grounded_quotes = 0
    strict_quotes = 0
    total_quotes = len(extraction.criteria)

    # 1. Escape-hatch invariants
    if extraction.status in ("cannot_extract", "insufficient_evidence"):
        if len(extraction.criteria) != 0:
            violations.append(
                f"Abstained status '{extraction.status}' must have 0 criteria, got {len(extraction.criteria)}."
            )
        reason_norm = extraction.abstention_reason.strip().lower()
        if reason_norm in ("none", "n/a", "") or len(extraction.abstention_reason.strip()) < 10:
            violations.append(
                f"Abstained status '{extraction.status}' requires an abstention_reason >= 10 chars."
            )
    else:
        if not (MIN_EXTRACTED_CRITERIA <= len(extraction.criteria) <= MAX_EXTRACTED_CRITERIA):
            violations.append(
                f"Extracted criterion count {len(extraction.criteria)} outside "
                f"[{MIN_EXTRACTED_CRITERIA}, {MAX_EXTRACTED_CRITERIA}]."
            )
        if extraction.abstention_reason.strip().lower() != "none":
            violations.append(
                f"Extracted status requires abstention_reason='none', got {extraction.abstention_reason!r}."
            )
        if extraction.confidence < 0.5:
            violations.append(
                f"Extracted status requires confidence >= 0.5, got {extraction.confidence}."
            )

    # 2. Sequential contiguous IDs & uniqueness
    expected_ids = [f"AC-{i:02d}" for i in range(1, len(extraction.criteria) + 1)]
    actual_ids = [c.id for c in extraction.criteria]
    if actual_ids != expected_ids:
        violations.append(
            f"Criterion IDs must be strictly sequential unique values {expected_ids}, got {actual_ids}."
        )

    # 3. Numeric range check & verbatim citation grounding
    for criterion in extraction.criteria:
        if criterion.max_latency_ms is not None and not (
            MIN_LATENCY_MS <= criterion.max_latency_ms <= MAX_LATENCY_MS
        ):
            violations.append(
                f"{criterion.id} max_latency_ms={criterion.max_latency_ms} outside "
                f"allowed range [{MIN_LATENCY_MS}, {MAX_LATENCY_MS}]."
            )
        grounded, strict = _is_quote_grounded(criterion.source_quote, source_document)
        if grounded:
            grounded_quotes += 1
        if strict:
            strict_quotes += 1
        if not grounded:
            violations.append(
                f"{criterion.id} source_quote not grounded in document: {criterion.source_quote!r}"
            )

    # 4. No fabricated target release
    release_norm = extraction.target_release.strip().lower()
    if release_norm not in ("unknown", "none"):
        if release_norm not in _normalize_text(source_document):
            violations.append(
                f"target_release {extraction.target_release!r} does not appear in source document."
            )

    return BusinessRuleReport(
        passed=len(violations) == 0,
        violations=violations,
        grounded_quotes=grounded_quotes,
        strict_substring_quotes=strict_quotes,
        total_quotes=total_quotes,
    )


def parse_tagged_reasoning(raw_text: str, schema_cls: type[T]) -> tuple[str, T]:
    """Extract `<thinking>` audit trace separately from validated JSON inside `<answer>`."""
    thinking_match = re.search(r"<thinking>(.*?)</thinking>", raw_text, flags=re.DOTALL | re.IGNORECASE)
    answer_match = re.search(r"<answer>(.*?)</answer>", raw_text, flags=re.DOTALL | re.IGNORECASE)

    if not thinking_match:
        raise ValueError("Missing <thinking>...</thinking> tag in auditable route response.")
    if not answer_match:
        raise ValueError("Missing <answer>...</answer> tag in auditable route response.")

    thinking_trace = thinking_match.group(1).strip()
    if not thinking_trace:
        raise ValueError("<thinking> trace must be non-empty on auditable route.")

    answer_body = answer_match.group(1).strip()
    json_str = extract_json_payload(answer_body)
    payload = json.loads(json_str)
    parsed = schema_cls.model_validate(payload)
    return thinking_trace, parsed
