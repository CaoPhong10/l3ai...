"""Strict Pydantic v2 output contract for P02 (Bug Report Classification)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["P0_critical", "P1_high", "P2_medium", "P3_low"]
BugCategory = Literal[
    "security_auth",
    "data_integrity",
    "performance_reliability",
    "functional_logic",
    "ui_ux",
    "insufficient_info",
]
AssignedTeam = Literal[
    "platform_security",
    "core_backend",
    "payments_billing",
    "frontend_web",
    "triage_support",
]


class BugClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str = Field(..., min_length=1)
    severity: Severity
    category: BugCategory
    assigned_team: AssignedTeam
    needs_more_info: bool
    evidence_quote: str = Field(
        ...,
        min_length=5,
        description="Verbatim quote from the bug report justifying this classification.",
    )
    rationale: str = Field(
        ...,
        min_length=10,
        max_length=400,
        description="Concise justification mapping the evidence to severity, category, and team.",
    )


class BugClassificationWithCoT(BugClassification):
    """Schema variant for v3_few_shot_cot with explicit step-by-step reasoning."""

    model_config = ConfigDict(extra="forbid")

    reasoning_steps: list[str] = Field(
        ...,
        min_length=3,
        max_length=5,
        description=(
            "Ordered diagnostic steps: (1) check repro completeness, "
            "(2) assess blast radius & security/data risk, (3) map to severity/category/team."
        ),
    )
