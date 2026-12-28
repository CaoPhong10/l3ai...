"""Strict Pydantic v2 output contract for P01 (Acceptance Criteria Extraction).

Includes hallucination-guard fields:
- `status`: "extracted" | "insufficient_context"
- `source_quote`: verbatim quote from the supplied specification document
- `"unknown / not in context"` sentinel allowed for optional metadata not stated in source
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

UNKNOWN_SENTINEL = "unknown / not in context"


class AcceptanceCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        ...,
        pattern=r"^AC-\d{2}$",
        description="Sequential identifier formatted as AC-01, AC-02, etc.",
    )
    title: str = Field(..., min_length=3, max_length=120)
    given: str = Field(..., min_length=3, description="Precondition stated in or grounded by the document.")
    when: str = Field(..., min_length=3, description="Triggering user or system action.")
    then: str = Field(..., min_length=3, description="Observable, testable expected outcome.")
    priority: Literal["must", "should", "could"]
    source_quote: str = Field(
        ...,
        min_length=5,
        description="Verbatim quote from the supplied document grounding this criterion.",
    )


class AcceptanceCriteriaExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(..., min_length=1)
    feature_name: str = Field(..., min_length=2)
    status: Literal["extracted", "insufficient_context"]
    target_release: str = Field(
        ...,
        description=f"Release version/milestone if stated in document, else exact string '{UNKNOWN_SENTINEL}'.",
    )
    acceptance_criteria: list[AcceptanceCriterion] = Field(default_factory=list)
    open_questions: list[str] = Field(
        default_factory=list,
        description="Missing or ambiguous requirements noticed in the document.",
    )
    unanswerable_reason: str | None = Field(
        default=None,
        description="Required when status is 'insufficient_context'; null when status is 'extracted'.",
    )

    @model_validator(mode="after")
    def validate_hallucination_guard_contract(self) -> "AcceptanceCriteriaExtraction":
        if self.status == "extracted" and len(self.acceptance_criteria) == 0:
            raise ValueError(
                "When status is 'extracted', acceptance_criteria must contain at least 1 item."
            )
        if self.status == "insufficient_context":
            if len(self.acceptance_criteria) != 0:
                raise ValueError(
                    "When status is 'insufficient_context', acceptance_criteria must be an empty list []."
                )
            if not self.unanswerable_reason or len(self.unanswerable_reason.strip()) < 5:
                raise ValueError(
                    "When status is 'insufficient_context', unanswerable_reason must explain what is missing."
                )
        return self
