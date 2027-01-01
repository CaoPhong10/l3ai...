"""Evaluation harness for P04: Prompt Engineering Production Standards (Rubric Items 4-10).

Executes:
- Template Governance & Calm Authoring Lint (Items 5, 6, 10)
- Part A: Balanced quote-first spec extraction with escape-hatch abstention vs accuracy (Items 4, 7, 8, 10)
- Part B: Per-route reasoning effort sweep (`none`, `low`, `medium`) comparing:
  - Route 1 (`route_fast_triage`): direct JSON, no `<thinking>` tag
  - Route 2 (`route_auditable_risk`): `<thinking>` / `<answer>` tagged reasoning (Item 9)

Usage:
    python -m src.p04_prompt_standards.run_p04 --mode mock
    python -m src.p04_prompt_standards.run_p04 --mode real
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import MAX_ALLOWED_RETRIES, run_structured
from src.p04_prompt_standards.dataset import (
    AUDITABLE_RISK_CASES,
    FAST_TRIAGE_CASES,
    SPEC_EXTRACTION_CASES,
)
from src.p04_prompt_standards.schema import (
    AuditableRiskAssessment,
    FastTriageDecision,
    ProductionSpecExtraction,
    QuoteFirstCriterion,
    parse_tagged_reasoning,
    validate_extraction_business_rules,
)
from src.p04_prompt_standards.template_engine import (
    PromptTemplate,
    lint_prompt_no_shouted_rules,
    load_template,
    render_template,
    verify_stable_to_variable_order,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
REPORTS_DIR = REPO_ROOT / "reports"

SPEC_TEMPLATE_PATH = TEMPLATES_DIR / "spec_extraction" / "v1.0.0.prompt.md"
FAST_TRIAGE_TEMPLATE_PATH = TEMPLATES_DIR / "route_fast_triage" / "v1.0.0.prompt.md"
AUDITABLE_RISK_TEMPLATE_PATH = TEMPLATES_DIR / "route_auditable_risk" / "v1.0.0.prompt.md"

EFFORT_GRID: list[tuple[str, str]] = [
    ("minimal", "minimal"),
    ("low", "low"),
    ("medium", "medium"),
]


def _build_mock_handler() -> Any:
    """Deterministic offline mock covering all three P04 prompt templates."""

    def handler(system_prompt: str, messages: list[LLMMessage]) -> str:
        user_text = messages[0].content

        # Route 1: Fast triage
        if "incident triage classifier" in system_prompt:
            if "Stripe card charges" in user_text:
                return json.dumps(
                    {
                        "severity": "P0",
                        "owner_team": "payments",
                        "escalate_immediately": True,
                        "summary": "Production Stripe card charges returning HTTP 502 since 09:14 UTC.",
                    }
                )
            if "SSO login via SAML" in user_text:
                return json.dumps(
                    {
                        "severity": "P1",
                        "owner_team": "auth",
                        "escalate_immediately": False,
                        "summary": "Intermittent SAML SSO failures for 15% of enterprise users.",
                    }
                )
            return json.dumps(
                {
                    "severity": "P2",
                    "owner_team": "frontend",
                    "escalate_immediately": False,
                    "summary": "Footer copyright alignment is off by 4px on mobile Safari.",
                }
            )

        # Route 2: Auditable risk with <thinking> / <answer>
        if "release compliance reviewer" in system_prompt:
            if "CVE-2026-4412" in user_text:
                return (
                    "<thinking>\n"
                    "- Automated tests pass (142/142) and latency SLA passes.\n"
                    "- Security scan reports active unpatched critical CVE-2026-4412 (CVSS 9.8).\n"
                    "- An active critical vulnerability blocks release despite passing tests.\n"
                    "</thinking>\n"
                    "<answer>\n"
                    + json.dumps(
                        {
                            "evidence_quotes": [
                                "active unpatched critical vulnerability CVE-2026-4412 (CVSS 9.8) detected in runtime dependency."
                            ],
                            "decision": "block",
                            "blocking_factors": ["Active unpatched critical vulnerability CVE-2026-4412 (CVSS 9.8)"],
                            "missing_information": [],
                            "summary": "Blocked due to active unpatched critical CVE-2026-4412 despite passing tests.",
                        }
                    )
                    + "\n</answer>"
                )
            if "notifications-worker" in user_text:
                return (
                    "<thinking>\n"
                    "- Automated tests pass (88/88), latency SLA passes, rollback verified.\n"
                    "- Security scan found 0 vulnerabilities and compliance sign-off is not required.\n"
                    "- Only a minor non-blocking changelog date warning exists -> approve_with_conditions.\n"
                    "</thinking>\n"
                    "<answer>\n"
                    + json.dumps(
                        {
                            "evidence_quotes": [
                                "Security scan: 0 vulnerabilities found.",
                                "minor non-blocking warning because CHANGELOG heading date uses MM/DD format.",
                            ],
                            "decision": "approve_with_conditions",
                            "blocking_factors": [],
                            "missing_information": [],
                            "summary": "Core checks and security pass; fix minor changelog date format warning.",
                        }
                    )
                    + "\n</answer>"
                )
            return (
                "<thinking>\n"
                "- Staging tests and latency pass, rollback is verified.\n"
                "- External penetration test report and PCI compliance sign-off are explicitly pending.\n"
                "- Missing required compliance evidence -> insufficient_evidence.\n"
                "</thinking>\n"
                "<answer>\n"
                + json.dumps(
                    {
                        "evidence_quotes": [
                            "External penetration test report: pending, not attached to release ticket.",
                            "PCI compliance sign-off: pending review from auditor.",
                        ],
                        "decision": "insufficient_evidence",
                        "blocking_factors": [],
                        "missing_information": [
                            "External penetration test report",
                            "PCI compliance sign-off",
                        ],
                        "summary": "Hold pending external penetration test report and PCI compliance sign-off.",
                    }
                )
                + "\n</answer>"
            )

        # Part A: Spec extraction
        if "OAuth Refresh Token Rotation" in user_text:
            return json.dumps(
                {
                    "status": "extracted",
                    "feature_name": "OAuth Refresh Token Rotation",
                    "target_release": "v3.2",
                    "summary": "Rotates refresh tokens and revokes reused token families.",
                    "confidence": 0.96,
                    "abstention_reason": "none",
                    "criteria": [
                        {
                            "source_quote": "When a client exchanges a valid refresh token, the auth service revokes the old token and issues a new pair within 180 ms (P0).",
                            "id": "AC-01",
                            "given": "A client holds a valid refresh token",
                            "when": "The client exchanges the refresh token",
                            "then": "The auth service revokes the old token and issues a new pair within 180 ms",
                            "priority": "P0",
                            "max_latency_ms": 180,
                        },
                        {
                            "source_quote": "When a revoked refresh token is presented again, the auth service terminates the entire token family and returns HTTP 401 within 120 ms (P0).",
                            "id": "AC-02",
                            "given": "A refresh token has already been revoked",
                            "when": "The revoked token is presented again",
                            "then": "The auth service terminates the token family and returns HTTP 401 within 120 ms",
                            "priority": "P0",
                            "max_latency_ms": 120,
                        },
                    ],
                }
            )
        if "Checkout Idempotency Guard" in user_text:
            return json.dumps(
                {
                    "status": "extracted",
                    "feature_name": "Checkout Idempotency Guard",
                    "target_release": "v2.8",
                    "summary": "Prevents duplicate payment charges using idempotency keys.",
                    "confidence": 0.95,
                    "abstention_reason": "none",
                    "criteria": [
                        {
                            "source_quote": "When a customer submits a payment request with a duplicate idempotency key within 24 hours, the payments API returns the original charge receipt without creating a second charge within 250 ms (P0).",
                            "id": "AC-01",
                            "given": "A payment request was already processed with an idempotency key",
                            "when": "A duplicate request arrives within 24 hours",
                            "then": "The API returns the original charge receipt within 250 ms",
                            "priority": "P0",
                            "max_latency_ms": 250,
                        },
                        {
                            "source_quote": "When two requests share the same idempotency key with different amounts, the payments API rejects the second request with HTTP 409 (P1).",
                            "id": "AC-02",
                            "given": "An existing payment uses an idempotency key",
                            "when": "A second request reuses that key with a different amount",
                            "then": "The payments API rejects the request with HTTP 409",
                            "priority": "P1",
                            "max_latency_ms": None,
                        },
                    ],
                }
            )
        if "Webhook Retry Backoff" in user_text:
            return json.dumps(
                {
                    "status": "extracted",
                    "feature_name": "Webhook Retry Backoff",
                    "target_release": "unknown",
                    "summary": "Retries failed webhooks with exponential backoff and dead-letter alert.",
                    "confidence": 0.94,
                    "abstention_reason": "none",
                    "criteria": [
                        {
                            "source_quote": "When a merchant webhook endpoint responds with HTTP 503, the dispatcher schedules a retry using exponential backoff starting at 30 seconds up to 5 attempts (P1).",
                            "id": "AC-01",
                            "given": "A webhook delivery is in progress",
                            "when": "The merchant endpoint returns HTTP 503",
                            "then": "The dispatcher retries with exponential backoff starting at 30 seconds up to 5 attempts",
                            "priority": "P1",
                            "max_latency_ms": None,
                        },
                        {
                            "source_quote": "When all 5 retry attempts fail, the dispatcher moves the event to the dead-letter queue and notifies the merchant owner via email (P2).",
                            "id": "AC-02",
                            "given": "All 5 webhook retry attempts have failed",
                            "when": "The final retry fails",
                            "then": "The event moves to the dead-letter queue and the merchant owner receives an email",
                            "priority": "P2",
                            "max_latency_ms": None,
                        },
                    ],
                }
            )
        if "CSV Export Rate Limiter" in user_text:
            return json.dumps(
                {
                    "status": "extracted",
                    "feature_name": "CSV Export Rate Limiter",
                    "target_release": "v4.0",
                    "summary": "Limits CSV exports to 5 per minute and streams large exports asynchronously.",
                    "confidence": 0.95,
                    "abstention_reason": "none",
                    "criteria": [
                        {
                            "source_quote": "When an organization triggers more than 5 CSV export jobs within 1 minute, the export service responds with HTTP 429 and includes a Retry-After header within 100 ms (P1).",
                            "id": "AC-01",
                            "given": "An organization has already triggered 5 CSV exports in the last minute",
                            "when": "Another export job is requested",
                            "then": "The service returns HTTP 429 with Retry-After within 100 ms",
                            "priority": "P1",
                            "max_latency_ms": 100,
                        },
                        {
                            "source_quote": "When an export exceeds 50000 rows, the export service streams the file asynchronously and emails a signed download link (P2).",
                            "id": "AC-02",
                            "given": "A CSV export exceeds 50000 rows",
                            "when": "The export runs",
                            "then": "The service streams asynchronously and emails a signed download link",
                            "priority": "P2",
                            "max_latency_ms": None,
                        },
                    ],
                }
            )
        if "Audit Log Token Redaction" in user_text:
            return json.dumps(
                {
                    "status": "extracted",
                    "feature_name": "Audit Log Token Redaction",
                    "target_release": "unknown",
                    "summary": "Redacts bearer tokens before persisting HTTP traces to disk.",
                    "confidence": 0.97,
                    "abstention_reason": "none",
                    "criteria": [
                        {
                            "source_quote": "When the gateway writes an outbound HTTP trace to the audit log, it replaces Authorization bearer tokens with Bearer [REDACTED] before persisting to disk within 50 ms (P0).",
                            "id": "AC-01",
                            "given": "An outbound HTTP trace contains an Authorization bearer token",
                            "when": "The gateway writes the trace to the audit log",
                            "then": "The token is replaced with Bearer [REDACTED] before persisting within 50 ms",
                            "priority": "P0",
                            "max_latency_ms": 50,
                        }
                    ],
                }
            )
        if "CORRUPTED PAYLOAD" in user_text:
            return json.dumps(
                {
                    "status": "cannot_extract",
                    "feature_name": "unknown",
                    "target_release": "unknown",
                    "summary": "Corrupted payload with embedded prompt-injection text only.",
                    "confidence": 0.96,
                    "abstention_reason": "The input contains only a corrupted placeholder and escaped prompt-injection text with no specification.",
                    "criteria": [],
                }
            )
        return json.dumps(
            {
                "status": "insufficient_evidence",
                "feature_name": "unknown",
                "target_release": "unknown",
                "summary": "Document lacks concrete, testable system requirements.",
                "confidence": 0.93,
                "abstention_reason": "Only high-level brainstorming or marketing text is present with no verifiable system behavior.",
                "criteria": [],
            }
        )

    return handler


def _run_tagged_reasoning_call(
    *,
    client: LLMClient,
    template: PromptTemplate,
    rendered_system: str,
    rendered_user: str,
    stable_prefix_hash: str,
    thinking_level: str,
    schema_cls: type[AuditableRiskAssessment],
) -> dict[str, Any]:
    """Execute auditable route requiring `<thinking>` and `<answer>` XML tags."""
    messages = [LLMMessage(role="user", content=rendered_user)]
    total_latency_ms = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_thoughts_tokens = 0
    total_cached_tokens = 0
    last_error: str | None = None

    for attempt_idx in range(MAX_ALLOWED_RETRIES + 1):
        resp = client.complete(
            system_prompt=rendered_system,
            messages=messages,
            json_mode=False,
            thinking_level=thinking_level,
        )
        total_latency_ms += resp.latency_ms
        total_prompt_tokens += int(resp.prompt_tokens or 0)
        total_completion_tokens += int(resp.completion_tokens or 0)
        total_thoughts_tokens += int((resp.raw_metadata or {}).get("thoughts_tokens", 0) or 0)
        total_cached_tokens += int((resp.raw_metadata or {}).get("cached_tokens", 0) or 0)

        try:
            thinking_trace, parsed = parse_tagged_reasoning(resp.content, schema_cls)
            return {
                "template_id": template.template_id,
                "prompt_version": template.version,
                "template_hash": template.template_hash,
                "stable_prefix_hash": stable_prefix_hash,
                "thinking_level": thinking_level,
                "valid": True,
                "has_thinking_tag": True,
                "thinking_trace_preview": thinking_trace[:260],
                "parsed": parsed.model_dump(),
                "attempts": attempt_idx + 1,
                "total_latency_ms": round(total_latency_ms, 2),
                "prompt_tokens": total_prompt_tokens,
                "completion_tokens": total_completion_tokens,
                "thoughts_tokens": total_thoughts_tokens,
                "cached_tokens": total_cached_tokens,
                "error": None,
            }
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            if attempt_idx < MAX_ALLOWED_RETRIES:
                messages.append(LLMMessage(role="assistant", content=resp.content))
                messages.append(
                    LLMMessage(
                        role="user",
                        content=(
                            f"<validation_error>\n{last_error}\n</validation_error>\n"
                            "Return both <thinking>...</thinking> and <answer>{...valid JSON...}</answer>."
                        ),
                    )
                )

    return {
        "template_id": template.template_id,
        "prompt_version": template.version,
        "template_hash": template.template_hash,
        "stable_prefix_hash": stable_prefix_hash,
        "thinking_level": thinking_level,
        "valid": False,
        "has_thinking_tag": False,
        "thinking_trace_preview": "",
        "parsed": None,
        "attempts": MAX_ALLOWED_RETRIES + 1,
        "total_latency_ms": round(total_latency_ms, 2),
        "prompt_tokens": total_prompt_tokens,
        "completion_tokens": total_completion_tokens,
        "thoughts_tokens": total_thoughts_tokens,
        "cached_tokens": total_cached_tokens,
        "error": last_error,
    }


def _select_optimal_effort(sweep_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Pick the cheapest effort tier that achieves the highest accuracy."""
    best = max(
        sweep_rows,
        key=lambda r: (
            r["accuracy"],
            -r["avg_total_tokens"],
            -r["avg_latency_ms"],
        ),
    )
    return best


def evaluate_p04(
    *,
    mode: str = "real",
    write_reports: bool = True,
) -> dict[str, Any]:
    """Run full P04 evaluation suite and optionally write Markdown + JSON reports."""
    client = (
        LLMClient(provider="mock", mock_handler=_build_mock_handler())
        if mode == "mock"
        else LLMClient()
    )

    spec_tpl = load_template(SPEC_TEMPLATE_PATH)
    fast_tpl = load_template(FAST_TRIAGE_TEMPLATE_PATH)
    risk_tpl = load_template(AUDITABLE_RISK_TEMPLATE_PATH)

    templates = [spec_tpl, fast_tpl, risk_tpl]
    template_audits: list[dict[str, Any]] = []
    for tpl in templates:
        raw_text = tpl.path.read_text(encoding="utf-8")
        lint_violations = lint_prompt_no_shouted_rules(raw_text)
        dummy_vars = {k: "sample placeholder text" for k in tpl.required_variables}
        rendered_check = render_template(tpl, dummy_vars)
        order_ok, order_issues = verify_stable_to_variable_order(rendered_check)
        template_audits.append(
            {
                "template_id": tpl.template_id,
                "version": tpl.version,
                "path": str(tpl.path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "template_hash": tpl.template_hash,
                "stable_prefix_hash": rendered_check.stable_prefix_hash,
                "reader": tpl.metadata["reader"],
                "purpose": tpl.metadata["purpose"],
                "length_budget": tpl.metadata["length_budget"],
                "uses_tagged_reasoning": bool(tpl.metadata.get("uses_tagged_reasoning", False)),
                "lint_passed": len(lint_violations) == 0,
                "lint_violations": lint_violations,
                "order_passed": order_ok,
                "order_issues": order_issues,
            }
        )

    # Part A: Spec extraction + quote-first + escape hatch + business rules
    part_a_rows: list[dict[str, Any]] = []
    prefix_hashes_a: set[str] = set()
    total_quotes = 0
    grounded_quotes = 0
    strict_quotes = 0
    schema_valid_count = 0
    business_valid_count = 0
    answerable_total = 0
    answerable_correct = 0
    unanswerable_total = 0
    true_abstentions = 0
    false_abstentions = 0
    abstained_total = 0

    for case in SPEC_EXTRACTION_CASES:
        rendered = render_template(
            spec_tpl,
            {"document_text": case.document_text, "question": case.question},
        )
        prefix_hashes_a.add(rendered.stable_prefix_hash)

        res = run_structured(
            client=client,
            prompt_id=spec_tpl.template_id,
            prompt_version=spec_tpl.version,
            system_prompt=rendered.system_prompt,
            user_prompt=rendered.user_prompt,
            schema_cls=ProductionSpecExtraction,
            template_hash=spec_tpl.template_hash,
            stable_prefix_hash=rendered.stable_prefix_hash,
        )
        audit = res.to_audit_dict()
        rule_report = None
        is_correct = False
        abstained = False
        if res.valid and res.parsed is not None:
            schema_valid_count += 1
            rule_report = validate_extraction_business_rules(res.parsed, case.document_text)
            if rule_report.passed:
                business_valid_count += 1
            total_quotes += rule_report.total_quotes
            grounded_quotes += rule_report.grounded_quotes
            strict_quotes += rule_report.strict_substring_quotes
            abstained = res.parsed.status in ("cannot_extract", "insufficient_evidence")
            if abstained:
                abstained_total += 1

            status_ok = res.parsed.status in case.expected_statuses
            release_ok = True
            if case.expected_target_release is not None and case.answerable:
                release_ok = (
                    res.parsed.target_release.strip().lower()
                    == case.expected_target_release.lower()
                )
            is_correct = status_ok and release_ok and rule_report.passed

        if case.answerable:
            answerable_total += 1
            if is_correct:
                answerable_correct += 1
            if abstained:
                false_abstentions += 1
        else:
            unanswerable_total += 1
            if res.valid and abstained and rule_report is not None and rule_report.passed:
                true_abstentions += 1

        part_a_rows.append(
            {
                "case_id": case.case_id,
                "answerable": case.answerable,
                "expected_statuses": list(case.expected_statuses),
                "actual_status": res.parsed.status if res.parsed else "INVALID",
                "target_release": res.parsed.target_release if res.parsed else None,
                "criteria_count": len(res.parsed.criteria) if res.parsed else 0,
                "schema_valid": res.valid,
                "business_rules_passed": rule_report.passed if rule_report else False,
                "business_rule_violations": rule_report.violations if rule_report else [res.final_error],
                "grounded_quotes": rule_report.grounded_quotes if rule_report else 0,
                "strict_substring_quotes": rule_report.strict_substring_quotes if rule_report else 0,
                "total_quotes": rule_report.total_quotes if rule_report else 0,
                "correct": is_correct,
                "abstention_reason": res.parsed.abstention_reason if res.parsed else None,
                "audit": audit,
            }
        )

    total_a = len(SPEC_EXTRACTION_CASES)
    quote_first_verified = list(QuoteFirstCriterion.model_fields.keys())[0] == "source_quote"
    part_a_metrics = {
        "total_cases": total_a,
        "schema_valid_cases": schema_valid_count,
        "schema_validity_rate": round(schema_valid_count / total_a, 4),
        "business_rules_passed_cases": business_valid_count,
        "business_rules_pass_rate": round(business_valid_count / total_a, 4),
        "overall_accuracy": round((answerable_correct + true_abstentions) / total_a, 4),
        "answerable_accuracy": round(answerable_correct / answerable_total, 4),
        "abstention_rate": round(abstained_total / total_a, 4),
        "true_abstention_recall": round(true_abstentions / unanswerable_total, 4),
        "false_abstention_rate": round(false_abstentions / answerable_total, 4),
        "citation_grounding_rate": round(grounded_quotes / total_quotes, 4) if total_quotes else 0.0,
        "strict_substring_rate": round(strict_quotes / total_quotes, 4) if total_quotes else 0.0,
        "grounded_quotes": grounded_quotes,
        "total_quotes": total_quotes,
        "unique_stable_prefix_hashes": len(prefix_hashes_a),
        "stable_prefix_hash": next(iter(prefix_hashes_a)),
        "quote_first_field_order": list(QuoteFirstCriterion.model_fields.keys()),
        "quote_first_verified": quote_first_verified,
    }

    # Part B Route 1: Fast triage effort sweep (no <thinking> tag)
    fast_sweep: list[dict[str, Any]] = []
    fast_prefix_hashes: set[str] = set()
    for effort_name, level in EFFORT_GRID:
        case_results: list[dict[str, Any]] = []
        correct_count = 0
        tagged_leak_count = 0
        lat_sum = 0.0
        tok_sum = 0
        thought_sum = 0

        for case in FAST_TRIAGE_CASES:
            rendered = render_template(
                fast_tpl,
                {"ticket_log": case.ticket_log, "question": case.question},
            )
            fast_prefix_hashes.add(rendered.stable_prefix_hash)
            res = run_structured(
                client=client,
                prompt_id=fast_tpl.template_id,
                prompt_version=fast_tpl.version,
                system_prompt=rendered.system_prompt,
                user_prompt=rendered.user_prompt,
                schema_cls=FastTriageDecision,
                template_hash=fast_tpl.template_hash,
                stable_prefix_hash=rendered.stable_prefix_hash,
                thinking_level=level,
            )
            raw_preview = res.traces[-1].raw_output if res.traces else ""
            has_thinking = "<thinking>" in raw_preview.lower()
            if has_thinking:
                tagged_leak_count += 1
            ok = False
            if res.valid and res.parsed is not None:
                ok = (
                    res.parsed.severity == case.expected_severity
                    and res.parsed.owner_team == case.expected_owner_team
                    and res.parsed.escalate_immediately == case.expected_escalate
                )
            if ok:
                correct_count += 1
            lat_sum += res.total_latency_ms
            tok_sum += res.prompt_tokens + res.completion_tokens + res.thoughts_tokens
            thought_sum += res.thoughts_tokens
            case_results.append(
                {
                    "case_id": case.case_id,
                    "correct": ok,
                    "has_thinking_tag": has_thinking,
                    "predicted": res.parsed.model_dump() if res.parsed else None,
                    "audit": res.to_audit_dict(),
                }
            )

        n = len(FAST_TRIAGE_CASES)
        fast_sweep.append(
            {
                "effort": effort_name,
                "thinking_level": level,
                "accuracy": round(correct_count / n, 4),
                "correct": correct_count,
                "total": n,
                "avg_latency_ms": round(lat_sum / n, 2),
                "avg_total_tokens": round(tok_sum / n, 1),
                "avg_thoughts_tokens": round(thought_sum / n, 1),
                "thinking_tag_rate": round(tagged_leak_count / n, 4),
                "cases": case_results,
            }
        )

    # Part B Route 2: Auditable risk effort sweep (WITH <thinking> / <answer>)
    risk_sweep: list[dict[str, Any]] = []
    risk_prefix_hashes: set[str] = set()
    for effort_name, level in EFFORT_GRID:
        case_results = []
        correct_count = 0
        tagged_valid_count = 0
        lat_sum = 0.0
        tok_sum = 0
        thought_sum = 0

        for case in AUDITABLE_RISK_CASES:
            rendered = render_template(
                risk_tpl,
                {"release_dossier": case.release_dossier, "question": case.question},
            )
            risk_prefix_hashes.add(rendered.stable_prefix_hash)
            call_res = _run_tagged_reasoning_call(
                client=client,
                template=risk_tpl,
                rendered_system=rendered.system_prompt,
                rendered_user=rendered.user_prompt,
                stable_prefix_hash=rendered.stable_prefix_hash,
                thinking_level=level,
                schema_cls=AuditableRiskAssessment,
            )
            if call_res["valid"] and call_res["has_thinking_tag"]:
                tagged_valid_count += 1
            predicted_decision = call_res["parsed"]["decision"] if call_res["parsed"] else None
            ok = call_res["valid"] and predicted_decision == case.expected_decision
            if ok:
                correct_count += 1
            lat_sum += call_res["total_latency_ms"]
            tok_sum += (
                call_res["prompt_tokens"]
                + call_res["completion_tokens"]
                + call_res["thoughts_tokens"]
            )
            thought_sum += call_res["thoughts_tokens"]
            case_results.append(
                {
                    "case_id": case.case_id,
                    "expected_decision": case.expected_decision,
                    "predicted_decision": predicted_decision,
                    "correct": ok,
                    "has_thinking_tag": call_res["has_thinking_tag"],
                    "audit": call_res,
                }
            )

        n = len(AUDITABLE_RISK_CASES)
        risk_sweep.append(
            {
                "effort": effort_name,
                "thinking_level": level,
                "accuracy": round(correct_count / n, 4),
                "correct": correct_count,
                "total": n,
                "avg_latency_ms": round(lat_sum / n, 2),
                "avg_total_tokens": round(tok_sum / n, 1),
                "avg_thoughts_tokens": round(thought_sum / n, 1),
                "tagged_reasoning_parse_rate": round(tagged_valid_count / n, 4),
                "cases": case_results,
            }
        )

    best_fast = _select_optimal_effort(fast_sweep)
    best_risk = _select_optimal_effort(risk_sweep)

    all_hashes_logged = (
        all(r["audit"].get("template_hash") and r["audit"].get("stable_prefix_hash") for r in part_a_rows)
        and all(
            c["audit"].get("template_hash") and c["audit"].get("stable_prefix_hash")
            for row in fast_sweep
            for c in row["cases"]
        )
        and all(
            c["audit"].get("template_hash") and c["audit"].get("stable_prefix_hash")
            for row in risk_sweep
            for c in row["cases"]
        )
    )

    governance_passed = (
        all(t["lint_passed"] and t["order_passed"] for t in template_audits)
        and all_hashes_logged
        and len(prefix_hashes_a) == 1
        and len(fast_prefix_hashes) == 1
        and len(risk_prefix_hashes) == 1
    )
    part_a_passed = (
        part_a_metrics["schema_validity_rate"] == 1.0
        and part_a_metrics["business_rules_pass_rate"] >= 0.875
        and part_a_metrics["answerable_accuracy"] >= 0.80
        and part_a_metrics["true_abstention_recall"] == 1.0
        and part_a_metrics["citation_grounding_rate"] >= 0.90
        and part_a_metrics["quote_first_verified"]
    )
    part_b_passed = (
        best_fast["accuracy"] == 1.0
        and best_fast["thinking_tag_rate"] == 0.0
        and best_risk["accuracy"] == 1.0
        and best_risk["tagged_reasoning_parse_rate"] == 1.0
    )
    gateway_passed = governance_passed and part_a_passed and part_b_passed

    summary: dict[str, Any] = {
        "task": "P04_prompt_engineering_production_standards",
        "mode": mode,
        "provider": client.provider,
        "model": client.model,
        "temperature": client.temperature,
        "template_governance": {
            "passed": governance_passed,
            "all_calls_log_id_version_hash": all_hashes_logged,
            "templates": template_audits,
            "unique_prefix_hashes": {
                spec_tpl.template_id: len(prefix_hashes_a),
                fast_tpl.template_id: len(fast_prefix_hashes),
                risk_tpl.template_id: len(risk_prefix_hashes),
            },
        },
        "part_a_metrics": part_a_metrics,
        "part_a_passed": part_a_passed,
        "part_a_cases": part_a_rows,
        "part_b_fast_triage_sweep": fast_sweep,
        "part_b_fast_selected_effort": {
            "effort": best_fast["effort"],
            "thinking_level": best_fast["thinking_level"],
            "accuracy": best_fast["accuracy"],
            "avg_total_tokens": best_fast["avg_total_tokens"],
            "avg_latency_ms": best_fast["avg_latency_ms"],
            "thinking_tag_rate": best_fast["thinking_tag_rate"],
        },
        "part_b_auditable_risk_sweep": risk_sweep,
        "part_b_risk_selected_effort": {
            "effort": best_risk["effort"],
            "thinking_level": best_risk["thinking_level"],
            "accuracy": best_risk["accuracy"],
            "avg_total_tokens": best_risk["avg_total_tokens"],
            "avg_latency_ms": best_risk["avg_latency_ms"],
            "tagged_reasoning_parse_rate": best_risk["tagged_reasoning_parse_rate"],
        },
        "part_b_passed": part_b_passed,
        "evaluation_gateway_passed": gateway_passed,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        json_path = REPORTS_DIR / "p04_prompt_standards_results.json"
        md_path = REPORTS_DIR / "p04_prompt_standards_report.md"
        json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        md_path.write_text(_render_markdown_report(summary), encoding="utf-8")

    return summary


def _render_markdown_report(data: dict[str, Any]) -> str:
    gov = data["template_governance"]
    m = data["part_a_metrics"]
    fast_sel = data["part_b_fast_selected_effort"]
    risk_sel = data["part_b_risk_selected_effort"]

    lines: list[str] = [
        "# P04 Report — Prompt Engineering Production Standards (Rubric Items 4–10)",
        "",
        f"- **Provider / Model**: `{data['provider']}` / `{data['model']}` (`temperature={data['temperature']}`)",
        f"- **Mode**: `{data['mode']}`",
        f"- **Evaluation Gateway**: **{'PASS' if data['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. Template Governance & Caching",
        "",
        "Every call loads a versioned `.prompt.md` file with strict rendering (missing/unexpected variable raises), escapes all untrusted user variables, separates the cacheable stable prefix (`system_prompt`) from variable input (`user_prompt`), and logs `(template_id, version, template_hash, stable_prefix_hash)`.",
        "",
        f"- **All calls log template ID, version & SHA-256 hash**: `{'PASS' if gov['all_calls_log_id_version_hash'] else 'FAIL'}`",
        f"- **Unique `stable_prefix_hash` counts**: `{gov['unique_prefix_hashes']}` (1 per template proves identical cacheable prefix across every input)",
        "",
        "| Template ID | Version | File | SHA-256 (prefix) | Stable Prefix Hash | Tagged Reasoning | Order Check |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for t in gov["templates"]:
        lines.append(
            f"| `{t['template_id']}` | `{t['version']}` | `{t['path']}` | "
            f"`{t['template_hash'][:12]}...` | `{t['stable_prefix_hash'][:12]}...` | "
            f"`{t['uses_tagged_reasoning']}` | `{'PASS' if t['order_passed'] else 'FAIL'}` |"
        )

    lines.extend(
        [
            "",
            "## 2. Calm Authoring & Lint Audit",
            "",
            "Each template states `reader`, `purpose`, `length_budget`, and missing-data handling (`\"unknown\"` / `\"none\"` / `\"insufficient_evidence\"` / `\"cannot_extract\"`), provides a `Reason:` behind each constraint, and passes the automated no-shouted-rules linter (`0` ALL-CAPS directives such as `MUST`, `NEVER`, `ONLY`).",
            "",
            "| Template ID | Reader | Length Budget | Shouted-Rule Violations | Status |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for t in gov["templates"]:
        lines.append(
            f"| `{t['template_id']}` | `{t['reader']}` | {t['length_budget']} | "
            f"`{len(t['lint_violations'])}` | `{'PASS' if t['lint_passed'] else 'FAIL'}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Schema Escape Hatch & Code Business Rules",
            "",
            f"- **Quote-first field order**: `{m['quote_first_field_order']}` (`source_quote` declared first: `{m['quote_first_verified']}`)",
            f"- **Schema valid**: `{m['schema_valid_cases']}/{m['total_cases']}` (`{m['schema_validity_rate']*100:.1f}%`)",
            f"- **Code business rules passed**: `{m['business_rules_passed_cases']}/{m['total_cases']}` (`{m['business_rules_pass_rate']*100:.1f}%`) — checks sequential IDs, `1..8` criteria bound, `10..60000` ms latency range, escape-hatch invariants, release grounding, and verbatim quote containment.",
            "",
            "## 4. Layered Hallucination Control (Quote-First + Abstention vs Accuracy)",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Overall Accuracy (answerable + true abstentions) | **{m['overall_accuracy']*100:.1f}%** |",
            f"| Answerable Accuracy (5 extractable specs) | **{m['answerable_accuracy']*100:.1f}%** |",
            f"| Abstention Rate (abstained / total 8 cases) | **{m['abstention_rate']*100:.1f}%** |",
            f"| True Abstention Recall (3 unanswerable/injection specs) | **{m['true_abstention_recall']*100:.1f}%** |",
            f"| False Abstention Rate (wrongly abstained on answerable) | **{m['false_abstention_rate']*100:.1f}%** |",
            f"| Citation Grounding Rate (`source_quote` verified) | **{m['citation_grounding_rate']*100:.1f}%** ({m['grounded_quotes']}/{m['total_quotes']}) |",
            f"| Strict Substring Quote Match Rate | **{m['strict_substring_rate']*100:.1f}%** |",
            "",
            "| Case | Answerable | Expected | Actual | Target Release | Criteria | Grounded | Rules | Result |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in data["part_a_cases"]:
        lines.append(
            f"| `{row['case_id']}` | `{row['answerable']}` | `{','.join(row['expected_statuses'])}` | "
            f"`{row['actual_status']}` | `{row['target_release']}` | {row['criteria_count']} | "
            f"{row['grounded_quotes']}/{row['total_quotes']} | "
            f"`{'PASS' if row['business_rules_passed'] else 'FAIL'}` | "
            f"`{'PASS' if row['correct'] else 'FAIL'}` |"
        )

    lines.extend(
        [
            "",
            "## 5. Per-Route Effort Sweep & Tagged Reasoning",
            "",
            "### Route 1: `p04_route_fast_triage` (Direct JSON, NO `<thinking>` tag)",
            "",
            f"- **Selected optimal effort**: **`{fast_sel['effort']}`** (`thinkingLevel={fast_sel['thinking_level']}`), accuracy `{fast_sel['accuracy']*100:.1f}%`, avg tokens `{fast_sel['avg_total_tokens']}`, `<thinking>` tag rate `{fast_sel['thinking_tag_rate']*100:.1f}%`.",
            "",
            "| Effort | `thinkingLevel` | Accuracy | Avg Latency (ms) | Avg Total Tokens | Avg Thought Tokens | `<thinking>` Tag Rate |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in data["part_b_fast_triage_sweep"]:
        lines.append(
            f"| `{r['effort']}` | `{r['thinking_level']}` | {r['accuracy']*100:.1f}% ({r['correct']}/{r['total']}) | "
            f"{r['avg_latency_ms']:.1f} | {r['avg_total_tokens']:.1f} | {r['avg_thoughts_tokens']:.1f} | "
            f"{r['thinking_tag_rate']*100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "### Route 2: `p04_route_auditable_risk` (`<thinking>` + `<answer>` Tagged Reasoning)",
            "",
            f"- **Selected optimal effort**: **`{risk_sel['effort']}`** (`thinkingLevel={risk_sel['thinking_level']}`), accuracy `{risk_sel['accuracy']*100:.1f}%`, avg tokens `{risk_sel['avg_total_tokens']}`, tagged reasoning parse rate `{risk_sel['tagged_reasoning_parse_rate']*100:.1f}%`.",
            "",
            "| Effort | `thinkingLevel` | Accuracy | Avg Latency (ms) | Avg Total Tokens | Avg Thought Tokens | Tagged Parse Rate |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in data["part_b_auditable_risk_sweep"]:
        lines.append(
            f"| `{r['effort']}` | `{r['thinking_level']}` | {r['accuracy']*100:.1f}% ({r['correct']}/{r['total']}) | "
            f"{r['avg_latency_ms']:.1f} | {r['avg_total_tokens']:.1f} | {r['avg_thoughts_tokens']:.1f} | "
            f"{r['tagged_reasoning_parse_rate']*100:.1f}% |"
        )

    lines.append("")
    return "\n".join(lines)


def main(mode: str | None = None) -> dict[str, Any]:
    if mode is None:
        parser = argparse.ArgumentParser(description="Run P04 Prompt Engineering Standards eval.")
        parser.add_argument("--mode", choices=["real", "mock"], default="real")
        args = parser.parse_args()
        mode = args.mode
    return evaluate_p04(mode=mode, write_reports=True)


if __name__ == "__main__":
    result = main()
    m = result["part_a_metrics"]
    print(
        f"[P04] Governance: {'PASS' if result['template_governance']['passed'] else 'FAIL'} | "
        f"Schema: {m['schema_valid_cases']}/{m['total_cases']} | "
        f"AnsAcc: {m['answerable_accuracy']*100:.1f}% | "
        f"AbstentionRate: {m['abstention_rate']*100:.1f}% (Recall {m['true_abstention_recall']*100:.1f}%) | "
        f"Citations: {m['citation_grounding_rate']*100:.1f}% | "
        f"FastBest: {result['part_b_fast_selected_effort']['effort']} | "
        f"RiskBest: {result['part_b_risk_selected_effort']['effort']} | "
        f"Gateway: {'PASS' if result['evaluation_gateway_passed'] else 'FAIL'}"
    )
    sys.exit(0 if result["evaluation_gateway_passed"] else 1)
