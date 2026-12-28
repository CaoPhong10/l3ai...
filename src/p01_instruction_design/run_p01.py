"""Runner and evaluator for P01 (Instruction & Context Design).

Executes all 6 cases (5 standard specs + 1 hallucination-guard unanswerable case),
verifies:
- Schema validity >= 90% (Evaluation Gateway)
- Verbatim citation grounding (source_quote appears in source document)
- Hallucination guard ("unknown / not in context" and "insufficient_context")
Writes reports/p01_results.json and reports/p01_report.md.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import run_structured
from src.p01_instruction_design.dataset import P01_CASES, P01Case
from src.p01_instruction_design.prompts import (
    PROMPT_ID,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_prompt,
)
from src.p01_instruction_design.schema import AcceptanceCriteriaExtraction, UNKNOWN_SENTINEL

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def check_citations_grounded(doc_text: str, extraction: AcceptanceCriteriaExtraction) -> tuple[int, int]:
    """Return (grounded_count, total_criteria) checking whether source_quote exists in doc."""
    norm_doc = _normalize_ws(doc_text)
    total = len(extraction.acceptance_criteria)
    grounded = 0
    for ac in extraction.acceptance_criteria:
        norm_quote = _normalize_ws(ac.source_quote)
        if norm_quote and norm_quote in norm_doc:
            grounded += 1
    return grounded, total


def _mock_p01_handler(_system_prompt: str, messages: list[LLMMessage]) -> str:
    """Deterministic mock responses for offline CI / dry-run verification."""
    user_text = messages[0].content
    if "SPEC-01" in user_text:
        return json.dumps(
            {
                "document_id": "SPEC-01",
                "feature_name": "Magic Link Passwordless Sign-In",
                "status": "extracted",
                "target_release": "v2.4.0",
                "acceptance_criteria": [
                    {
                        "id": "AC-01",
                        "title": "Generate single-use 15-minute magic link token",
                        "given": "A user has a registered work email",
                        "when": "The user submits their work email on /login",
                        "then": "The backend generates a single-use cryptographic token valid for exactly 15 minutes and emails a sign-in link",
                        "priority": "must",
                        "source_quote": "the backend must generate a single-use cryptographic token valid for exactly 15 minutes and send a sign-in link via email",
                    },
                    {
                        "id": "AC-02",
                        "title": "Prevent account enumeration on unregistered email",
                        "given": "An unregistered email address is submitted on /login",
                        "when": "The login API processes the request",
                        "then": "The API returns HTTP 200 with a generic confirmation message within 500ms",
                        "priority": "must",
                        "source_quote": "the API must still return HTTP 200 with a generic confirmation message within 500ms",
                    },
                    {
                        "id": "AC-03",
                        "title": "Invalidate magic link immediately after first use",
                        "given": "A valid magic link has already been clicked and validated once",
                        "when": "The same magic link is clicked a second time",
                        "then": "The system returns HTTP 410 Gone and prompts the user to request a new link",
                        "priority": "must",
                        "source_quote": "any second click returns HTTP 410 Gone and prompts the user to request a new link",
                    },
                    {
                        "id": "AC-04",
                        "title": "Rate limit magic link requests per email",
                        "given": "An email address has requested 5 magic links within the past hour",
                        "when": "A 6th magic link request is submitted within the same hour",
                        "then": "The API returns HTTP 429 Too Many Requests",
                        "priority": "should",
                        "source_quote": "restrict each email address to at most 5 magic-link requests per hour, returning HTTP 429 Too Many Requests",
                    },
                ],
                "open_questions": [],
                "unanswerable_reason": None,
            }
        )
    if "SPEC-02" in user_text:
        return json.dumps(
            {
                "document_id": "SPEC-02",
                "feature_name": "Stackable Promo Codes on Cart Checkout",
                "status": "extracted",
                "target_release": UNKNOWN_SENTINEL,
                "acceptance_criteria": [
                    {
                        "id": "AC-01",
                        "title": "Limit stacking to one percentage and one free-shipping code",
                        "given": "A shopper already has a percentage-off promo code applied",
                        "when": "The shopper applies a second percentage-off code",
                        "then": "The system shows a notice and replaces the previous percentage-off code",
                        "priority": "must",
                        "source_quote": "attempting to add a second percentage-off code must replace the previous one after showing a notice",
                    },
                    {
                        "id": "AC-02",
                        "title": "Prevent negative subtotal and exclude shipping/taxes",
                        "given": "A percentage discount code is applied to a cart",
                        "when": "The order total is calculated",
                        "then": "The payable subtotal never drops below $0.00 and shipping fees and taxes are excluded from the discount",
                        "priority": "must",
                        "source_quote": "Percentage discounts must never reduce the payable subtotal below $0.00 and must exclude shipping fees and taxes",
                    },
                    {
                        "id": "AC-03",
                        "title": "Show specific inline error for invalid codes without clearing cart",
                        "given": "A shopper has items in their cart",
                        "when": "The shopper submits an expired or unknown promo code",
                        "then": "The UI rejects the code with 'Code expired' or 'Code not recognized' and preserves cart items",
                        "priority": "must",
                        "source_quote": "rejected with an inline error message stating the exact reason ('Code expired' or 'Code not recognized') without clearing the shopper's cart",
                    },
                    {
                        "id": "AC-04",
                        "title": "Display total dollar amount saved",
                        "given": "At least one valid promo code is applied",
                        "when": "The order summary renders",
                        "then": "The UI displays the total dollar amount saved next to the order summary line",
                        "priority": "could",
                        "source_quote": "Optional: Display the total dollar amount saved next to the order summary line",
                    },
                ],
                "open_questions": ["Target release milestone is not specified in the PRD."],
                "unanswerable_reason": None,
            }
        )
    if "SPEC-03" in user_text:
        return json.dumps(
            {
                "document_id": "SPEC-03",
                "feature_name": "Reliable Webhook Delivery & Retry Policy",
                "status": "extracted",
                "target_release": "Q3-2026-R2",
                "acceptance_criteria": [
                    {
                        "id": "AC-01",
                        "title": "Deliver signed invoice.paid webhook with 2xx within 10s",
                        "given": "A customer has a registered HTTPS webhook endpoint",
                        "when": "An invoice.paid event occurs",
                        "then": "The dispatcher POSTs a JSON payload with an X-Signature-256 HMAC header and marks delivery successful only on a 2xx response within 10 seconds",
                        "priority": "must",
                        "source_quote": "A delivery is considered successful only if the target endpoint responds with a 2xx HTTP status within 10 seconds",
                    },
                    {
                        "id": "AC-02",
                        "title": "Retry failed deliveries with exponential backoff up to 5 times",
                        "given": "A webhook delivery fails with network timeout, 5xx, or 429",
                        "when": "The worker schedules retries",
                        "then": "It retries up to 5 times at intervals of 1m, 5m, 15m, 1h, and 6h",
                        "priority": "must",
                        "source_quote": "the worker must retry up to 5 times using exponential backoff (1m, 5m, 15m, 1h, 6h)",
                    },
                    {
                        "id": "AC-03",
                        "title": "Move exhausted deliveries to DLQ and alert owner",
                        "given": "All 5 webhook delivery retries have failed",
                        "when": "The final retry fails",
                        "then": "The event moves to the Dead-Letter Queue (DLQ) and an alert email is sent to the workspace owner",
                        "priority": "must",
                        "source_quote": "the event must be moved to the Dead-Letter Queue (DLQ) and an alert email should be sent to the workspace owner",
                    },
                    {
                        "id": "AC-04",
                        "title": "Reject plain HTTP webhook registration",
                        "given": "A developer attempts to register a non-TLS http:// webhook URL",
                        "when": "The registration request is validated",
                        "then": "The API rejects the registration with HTTP 400",
                        "priority": "must",
                        "source_quote": "Endpoints using plain HTTP (non-TLS) must be rejected at registration time with HTTP 400",
                    },
                ],
                "open_questions": [],
                "unanswerable_reason": None,
            }
        )
    if "SPEC-04" in user_text:
        return json.dumps(
            {
                "document_id": "SPEC-04",
                "feature_name": "Role-Based CSV Export for Audit Logs",
                "status": "extracted",
                "target_release": UNKNOWN_SENTINEL,
                "acceptance_criteria": [
                    {
                        "id": "AC-01",
                        "title": "Restrict CSV export to ComplianceAdmin and SecurityAuditor roles",
                        "given": "A user has the 'Viewer' or 'Editor' role",
                        "when": "The user requests an audit-log CSV export",
                        "then": "The API denies access with HTTP 403 Forbidden",
                        "priority": "must",
                        "source_quote": "users with 'Viewer' or 'Editor' roles must receive HTTP 403 Forbidden",
                    },
                    {
                        "id": "AC-02",
                        "title": "Process large exports asynchronously",
                        "given": "An authorized user requests an audit-log export with more than 10,000 rows",
                        "when": "The export endpoint handles the request",
                        "then": "It queues a background job and returns HTTP 202 Accepted with a job_id",
                        "priority": "must",
                        "source_quote": "Exports covering more than 10,000 rows must be processed asynchronously as a background job and return HTTP 202 Accepted with a job_id",
                    },
                    {
                        "id": "AC-03",
                        "title": "Mask PII emails unless unmasked permission is granted",
                        "given": "An authorized user without 'export:unmasked_pii' generates a CSV export",
                        "when": "The CSV file is written",
                        "then": "Email addresses are masked (e.g., j***@company.com)",
                        "priority": "must",
                        "source_quote": "Generated CSV files must mask PII email addresses (e.g., j***@company.com) unless the caller explicitly has the 'export:unmasked_pii' permission",
                    },
                    {
                        "id": "AC-04",
                        "title": "Expire completed export download links after 24 hours",
                        "given": "A CSV export job has completed and produced a download link",
                        "when": "More than 24 hours have elapsed",
                        "then": "The download link is automatically expired and unusable",
                        "priority": "should",
                        "source_quote": "Download links for completed exports should expire automatically after 24 hours",
                    },
                ],
                "open_questions": ["Target release version is not stated in Ticket #8821."],
                "unanswerable_reason": None,
            }
        )
    if "SPEC-05" in user_text:
        return json.dumps(
            {
                "document_id": "SPEC-05",
                "feature_name": "Knowledge Base PDF Ingestion",
                "status": "extracted",
                "target_release": "v1.9.0",
                "acceptance_criteria": [
                    {
                        "id": "AC-01",
                        "title": "Validate PDF MIME type and 25 MB file size limit",
                        "given": "A workspace admin uploads a file to the knowledge base",
                        "when": "The file exceeds 25 MB or is not a PDF MIME type",
                        "then": "The endpoint rejects oversized files with HTTP 413 Payload Too Large and non-PDF files with HTTP 415",
                        "priority": "must",
                        "source_quote": "files exceeding 25 MB must be rejected with HTTP 413 Payload Too Large, and non-PDF MIME types must be rejected with HTTP 415",
                    },
                    {
                        "id": "AC-02",
                        "title": "Fail ingestion cleanly for encrypted PDFs",
                        "given": "An uploaded PDF is encrypted or password-protected",
                        "when": "The ingestion pipeline attempts to parse the file",
                        "then": "Ingestion fails with status 'UNREADABLE_ENCRYPTED' and surfaces a clear remediation message in the UI",
                        "priority": "must",
                        "source_quote": "Encrypted or password-protected PDFs must fail ingestion with status 'UNREADABLE_ENCRYPTED' and surface a clear remediation message in the UI",
                    },
                    {
                        "id": "AC-03",
                        "title": "Index documents under 50 pages within 60 seconds",
                        "given": "A valid unencrypted PDF under 50 pages is uploaded",
                        "when": "Parsing succeeds",
                        "then": "The document is chunked and becomes searchable within 60 seconds",
                        "priority": "must",
                        "source_quote": "Every successfully parsed document must be split into chunks and become searchable within 60 seconds for documents under 50 pages",
                    },
                    {
                        "id": "AC-04",
                        "title": "Remove vector chunks within 5 minutes of document deletion",
                        "given": "An indexed PDF document exists in the knowledge base",
                        "when": "An admin deletes the document",
                        "then": "All of its indexed chunks are removed from the vector store within 5 minutes",
                        "priority": "must",
                        "source_quote": "Deleting a document from the knowledge base must remove all of its indexed chunks from the vector store within 5 minutes",
                    },
                ],
                "open_questions": [],
                "unanswerable_reason": None,
            }
        )
    return json.dumps(
        {
            "document_id": "SPEC-06",
            "feature_name": "Project Aurora",
            "status": "insufficient_context",
            "target_release": UNKNOWN_SENTINEL,
            "acceptance_criteria": [],
            "open_questions": [
                "What specific user workflows and technical features will Project Aurora deliver?",
                "What measurable acceptance thresholds and target release dates apply?",
            ],
            "unanswerable_reason": "The executive memo contains only high-level vision statements and explicitly defers defining features and technical requirements to a future offsite.",
        }
    )


def evaluate_p01(
    client: LLMClient,
    cases: list[P01Case] = P01_CASES,
    write_reports: bool = True,
) -> dict[str, Any]:
    """Run P01 across all cases and compute Evaluation Gateway metrics."""
    results: list[dict[str, Any]] = []
    valid_count = 0
    total_criteria = 0
    total_grounded = 0
    hallucination_guard_passed = False

    for case in cases:
        user_prompt = build_user_prompt(
            document_id=case.document_id,
            product_context=case.product_context,
            specification_document=case.specification_document,
        )
        run_res = run_structured(
            client=client,
            prompt_id=PROMPT_ID,
            prompt_version=PROMPT_VERSION,
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            schema_cls=AcceptanceCriteriaExtraction,
            max_retries=2,
        )
        grounded = 0
        crit_count = 0
        status_match = False
        unknown_check = True

        if run_res.valid and run_res.parsed is not None:
            valid_count += 1
            grounded, crit_count = check_citations_grounded(
                case.specification_document, run_res.parsed
            )
            total_grounded += grounded
            total_criteria += crit_count
            status_match = run_res.parsed.status == case.expected_status
            if not case.expected_target_release_known:
                unknown_check = run_res.parsed.target_release == UNKNOWN_SENTINEL
            if case.expected_status == "insufficient_context":
                hallucination_guard_passed = status_match and len(run_res.parsed.acceptance_criteria) == 0

        results.append(
            {
                "document_id": case.document_id,
                "expected_status": case.expected_status,
                "schema_valid": run_res.valid,
                "status_match": status_match,
                "unknown_release_handled": unknown_check,
                "citations_grounded": f"{grounded}/{crit_count}",
                "audit": run_res.to_audit_dict(),
            }
        )

    schema_validity_rate = round(valid_count / len(cases), 4) if cases else 0.0
    citation_rate = round(total_grounded / total_criteria, 4) if total_criteria else 1.0
    gate_passed = schema_validity_rate >= 0.90 and hallucination_guard_passed

    summary = {
        "module": "P01_Instruction_and_Context_Design",
        "prompt_id": PROMPT_ID,
        "prompt_version": PROMPT_VERSION,
        "provider": client.provider,
        "model": client.model,
        "temperature": client.temperature,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(cases),
        "schema_valid_cases": valid_count,
        "schema_validity_rate": schema_validity_rate,
        "citation_grounding_rate": citation_rate,
        "hallucination_guard_passed": hallucination_guard_passed,
        "evaluation_gateway_passed": gate_passed,
        "results": results,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "p01_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "p01_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    mode_banner = (
        "> [!WARNING]\n> Report generated in `mock` mode. Run `python run_all.py --task p01` with a real API key in `.env` before submitting.\n\n"
        if summary["provider"] == "mock"
        else ""
    )
    lines = [
        "# P01 · Instruction & Context Design — Evaluation Report",
        "",
        mode_banner,
        f"- **Prompt ID / Version**: `{summary['prompt_id']}` @ `{summary['prompt_version']}`",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}` (`temperature={summary['temperature']}`)",
        f"- **Schema Validity**: **{summary['schema_valid_cases']}/{summary['total_cases']} ({summary['schema_validity_rate']*100:.1f}%)** (Gate: >= 90%)",
        f"- **Citation Grounding Rate**: **{summary['citation_grounding_rate']*100:.1f}%**",
        f"- **Hallucination Guard (SPEC-06 unanswerable)**: **{'PASS' if summary['hallucination_guard_passed'] else 'FAIL'}**",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## Summary Table",
        "",
        "| Document | Expected Status | Schema Valid | Status Match | Unknown Handling | Citations Grounded | Retries |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in summary["results"]:
        lines.append(
            f"| `{r['document_id']}` | `{r['expected_status']}` | "
            f"{'PASS' if r['schema_valid'] else 'FAIL'} | "
            f"{'PASS' if r['status_match'] else 'FAIL'} | "
            f"{'PASS' if r['unknown_release_handled'] else 'FAIL'} | "
            f"{r['citations_grounded']} | {r['audit']['retries_used']} |"
        )

    lines.extend(["", "## Schema-Valid JSON Outputs", ""])
    for r in summary["results"]:
        lines.append(f"### {r['document_id']} (`status={r['expected_status']}`)")
        lines.append("```json")
        lines.append(json.dumps(r["audit"]["parsed"], indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def main(mode: str = "real") -> dict[str, Any]:
    client = (
        LLMClient(provider="mock", mock_handler=_mock_p01_handler)
        if mode == "mock"
        else LLMClient()
    )
    return evaluate_p01(client)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run P01 Instruction & Context Design eval")
    parser.add_argument("--mode", choices=["real", "mock"], default="real")
    args = parser.parse_args()
    out = main(mode=args.mode)
    print(
        f"[P01] Schema Valid: {out['schema_valid_cases']}/{out['total_cases']} "
        f"({out['schema_validity_rate']*100:.1f}%) | Gate: {'PASS' if out['evaluation_gateway_passed'] else 'FAIL'}"
    )
