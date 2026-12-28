"""Evaluation dataset for P01 (Acceptance Criteria Extraction).

Contains 6 diverse cases:
- 5 rich product specifications (to produce 5 schema-valid structured outputs)
- 1 unanswerable / missing-context case (SPEC-06) to test the hallucination guard
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class P01Case:
    document_id: str
    product_context: str
    specification_document: str
    expected_status: str  # "extracted" | "insufficient_context"
    expected_target_release_known: bool
    min_expected_criteria: int


P01_CASES: list[P01Case] = [
    P01Case(
        document_id="SPEC-01",
        product_context="Identity & Access Management (B2B SaaS)",
        specification_document=(
            "RFC-104: Magic Link Passwordless Sign-In (Target Release: v2.4.0)\n\n"
            "Background: Enterprise customers want low-friction login without managing passwords.\n"
            "Requirements:\n"
            "1. When a registered user submits their work email on /login, the backend must generate "
            "a single-use cryptographic token valid for exactly 15 minutes and send a sign-in link via email.\n"
            "2. If an unregistered email is submitted, the API must still return HTTP 200 with a generic "
            "confirmation message within 500ms so attackers cannot enumerate valid accounts.\n"
            "3. Once a magic link is clicked and validated, the token must be invalidated immediately so "
            "any second click returns HTTP 410 Gone and prompts the user to request a new link.\n"
            "4. Rate limiting should restrict each email address to at most 5 magic-link requests per hour, "
            "returning HTTP 429 Too Many Requests when exceeded."
        ),
        expected_status="extracted",
        expected_target_release_known=True,
        min_expected_criteria=3,
    ),
    P01Case(
        document_id="SPEC-02",
        product_context="E-Commerce Checkout & Promotions",
        specification_document=(
            "PRD: Stackable Promo Codes on Cart Checkout\n\n"
            "Overview: Allow shoppers to apply promotional vouchers during checkout without abusing margins.\n"
            "Functional Rules:\n"
            "- A customer must be able to apply at most one percentage-off code and one free-shipping code "
            "per order; attempting to add a second percentage-off code must replace the previous one after showing a notice.\n"
            "- Percentage discounts must never reduce the payable subtotal below $0.00 and must exclude shipping fees and taxes.\n"
            "- Expired or unknown promo codes must be rejected with an inline error message stating the exact reason "
            "('Code expired' or 'Code not recognized') without clearing the shopper's cart.\n"
            "- Optional: Display the total dollar amount saved next to the order summary line."
        ),
        expected_status="extracted",
        expected_target_release_known=False,
        min_expected_criteria=3,
    ),
    P01Case(
        document_id="SPEC-03",
        product_context="Developer Platform — Outbound Webhooks",
        specification_document=(
            "Design Doc: Reliable Webhook Delivery & Retry Policy (Milestone: Q3-2026-R2)\n\n"
            "When an invoice.paid event occurs, the webhook dispatcher must POST a signed JSON payload "
            "containing an X-Signature-256 HMAC header to the customer's registered HTTPS endpoint.\n"
            "Delivery expectations:\n"
            "- A delivery is considered successful only if the target endpoint responds with a 2xx HTTP status "
            "within 10 seconds.\n"
            "- On network timeout or non-2xx response (5xx/429), the worker must retry up to 5 times using "
            "exponential backoff (1m, 5m, 15m, 1h, 6h).\n"
            "- After all 5 retries fail, the event must be moved to the Dead-Letter Queue (DLQ) and an alert "
            "email should be sent to the workspace owner.\n"
            "- Endpoints using plain HTTP (non-TLS) must be rejected at registration time with HTTP 400."
        ),
        expected_status="extracted",
        expected_target_release_known=True,
        min_expected_criteria=3,
    ),
    P01Case(
        document_id="SPEC-04",
        product_context="Analytics Dashboard — CSV Export",
        specification_document=(
            "Ticket #8821: Role-Based CSV Export for Audit Logs\n\n"
            "Only users with the 'ComplianceAdmin' or 'SecurityAuditor' role must be allowed to trigger "
            "an audit-log CSV export; users with 'Viewer' or 'Editor' roles must receive HTTP 403 Forbidden.\n"
            "Exports covering more than 10,000 rows must be processed asynchronously as a background job and "
            "return HTTP 202 Accepted with a job_id rather than blocking the HTTP request.\n"
            "Generated CSV files must mask PII email addresses (e.g., j***@company.com) unless the caller "
            "explicitly has the 'export:unmasked_pii' permission.\n"
            "Download links for completed exports should expire automatically after 24 hours."
        ),
        expected_status="extracted",
        expected_target_release_known=False,
        min_expected_criteria=3,
    ),
    P01Case(
        document_id="SPEC-05",
        product_context="AI Support Agent — Document Upload Pipeline",
        specification_document=(
            "Spec: Knowledge Base PDF Ingestion (Target Release: v1.9.0)\n\n"
            "Workspace admins upload PDF handbooks for retrieval indexing.\n"
            "1. The upload endpoint must accept only PDF files up to 25 MB; files exceeding 25 MB must be "
            "rejected with HTTP 413 Payload Too Large, and non-PDF MIME types must be rejected with HTTP 415.\n"
            "2. Encrypted or password-protected PDFs must fail ingestion with status 'UNREADABLE_ENCRYPTED' "
            "and surface a clear remediation message in the UI.\n"
            "3. Every successfully parsed document must be split into chunks and become searchable within "
            "60 seconds for documents under 50 pages.\n"
            "4. Deleting a document from the knowledge base must remove all of its indexed chunks from the "
            "vector store within 5 minutes."
        ),
        expected_status="extracted",
        expected_target_release_known=True,
        min_expected_criteria=3,
    ),
    P01Case(
        document_id="SPEC-06",
        product_context="Hallucination Guard — Unanswerable / Missing Context Case",
        specification_document=(
            "Executive Memo: Project Aurora Vision\n\n"
            "Team, we are super excited about Project Aurora next year! It is going to transform how "
            "customers experience our brand with next-generation synergy, delightful design, and world-class "
            "innovation. Let's brainstorm concrete features and technical requirements at next month's offsite."
        ),
        expected_status="insufficient_context",
        expected_target_release_known=False,
        min_expected_criteria=0,
    ),
]
