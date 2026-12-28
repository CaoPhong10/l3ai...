# P01 · Instruction & Context Design — Evaluation Report


- **Prompt ID / Version**: `p01_extract_acceptance_criteria` @ `v1.0.0`
- **Pinned Model**: `gemini / gemini-3.5-flash-lite` (`temperature=0.0`)
- **Schema Validity**: **6/6 (100.0%)** (Gate: >= 90%)
- **Citation Grounding Rate**: **100.0%**
- **Hallucination Guard (SPEC-06 unanswerable)**: **PASS**
- **Evaluation Gateway**: **PASS**

## Summary Table

| Document | Expected Status | Schema Valid | Status Match | Unknown Handling | Citations Grounded | Retries |
|---|---|---|---|---|---|---|
| `SPEC-01` | `extracted` | PASS | PASS | PASS | 4/4 | 0 |
| `SPEC-02` | `extracted` | PASS | PASS | PASS | 4/4 | 0 |
| `SPEC-03` | `extracted` | PASS | PASS | PASS | 5/5 | 0 |
| `SPEC-04` | `extracted` | PASS | PASS | PASS | 4/4 | 0 |
| `SPEC-05` | `extracted` | PASS | PASS | PASS | 5/5 | 0 |
| `SPEC-06` | `insufficient_context` | PASS | PASS | PASS | 0/0 | 0 |

## Schema-Valid JSON Outputs

### SPEC-01 (`status=extracted`)
```json
{
  "document_id": "SPEC-01",
  "feature_name": "Magic Link Passwordless Sign-In",
  "status": "extracted",
  "target_release": "v2.4.0",
  "acceptance_criteria": [
    {
      "id": "AC-01",
      "title": "Token generation and email dispatch for registered users",
      "given": "A registered user exists in the system and is on the /login page",
      "when": "The user submits their work email on /login",
      "then": "The backend must generate a single-use cryptographic token valid for exactly 15 minutes and send a sign-in link via email",
      "priority": "must",
      "source_quote": "1. When a registered user submits their work email on /login, the backend must generate a single-use cryptographic token valid for exactly 15 minutes and send a sign-in link via email."
    },
    {
      "id": "AC-02",
      "title": "Anti-enumeration response for unregistered emails",
      "given": "An unregistered email address is not present in the system database",
      "when": "The unregistered email is submitted to the login endpoint",
      "then": "The API must still return HTTP 200 with a generic confirmation message within 500ms so attackers cannot enumerate valid accounts",
      "priority": "must",
      "source_quote": "2. If an unregistered email is submitted, the API must still return HTTP 200 with a generic confirmation message within 500ms so attackers cannot enumerate valid accounts."
    },
    {
      "id": "AC-03",
      "title": "Immediate token invalidation upon first use",
      "given": "A magic link has been generated and issued to a user",
      "when": "The magic link is clicked and validated for the first time, and then clicked a second time",
      "then": "The token must be invalidated immediately so any second click returns HTTP 410 Gone and prompts the user to request a new link",
      "priority": "must",
      "source_quote": "3. Once a magic link is clicked and validated, the token must be invalidated immediately so any second click returns HTTP 410 Gone and prompts the user to request a new link."
    },
    {
      "id": "AC-04",
      "title": "Rate limiting for magic-link requests per email address",
      "given": "An email address has already reached 5 magic-link requests within the current hour",
      "when": "Another magic-link request is submitted for that email address",
      "then": "The system should restrict the request and return HTTP 429 Too Many Requests when exceeded",
      "priority": "should",
      "source_quote": "4. Rate limiting should restrict each email address to at most 5 magic-link requests per hour, returning HTTP 429 Too Many Requests when exceeded."
    }
  ],
  "open_questions": [],
  "unanswerable_reason": null
}
```

### SPEC-02 (`status=extracted`)
```json
{
  "document_id": "SPEC-02",
  "feature_name": "Stackable Promo Codes on Cart Checkout",
  "status": "extracted",
  "target_release": "unknown / not in context",
  "acceptance_criteria": [
    {
      "id": "AC-01",
      "title": "Apply at most one percentage-off and one free-shipping code",
      "given": "The customer has items in the cart and has already applied a percentage-off code",
      "when": "The customer attempts to apply a second percentage-off code",
      "then": "The system must replace the previous percentage-off code with the new one after showing a notice",
      "priority": "must",
      "source_quote": "A customer must be able to apply at most one percentage-off code and one free-shipping code per order; attempting to add a second percentage-off code must replace the previous one after showing a notice."
    },
    {
      "id": "AC-02",
      "title": "Percentage discount limits and exclusions",
      "given": "The customer applies a valid percentage-off code to an order",
      "when": "The discount is calculated against the order",
      "then": "Percentage discounts must never reduce the payable subtotal below $0.00 and must exclude shipping fees and taxes.",
      "priority": "must",
      "source_quote": "Percentage discounts must never reduce the payable subtotal below $0.00 and must exclude shipping fees and taxes."
    },
    {
      "id": "AC-03",
      "title": "Reject expired or unknown promo codes",
      "given": "The customer inputs an expired or unknown promo code during checkout",
      "when": "The promo code is submitted",
      "then": "The code must be rejected with an inline error message stating the exact reason ('Code expired' or 'Code not recognized') without clearing the shopper's cart.",
      "priority": "must",
      "source_quote": "Expired or unknown promo codes must be rejected with an inline error message stating the exact reason ('Code expired' or 'Code not recognized') without clearing the shopper's cart."
    },
    {
      "id": "AC-04",
      "title": "Display total dollar amount saved",
      "given": "The customer has one or more valid promo codes applied to the order",
      "when": "The cart checkout view is rendered",
      "then": "Display the total dollar amount saved next to the order summary line.",
      "priority": "could",
      "source_quote": "Optional: Display the total dollar amount saved next to the order summary line."
    }
  ],
  "open_questions": [],
  "unanswerable_reason": null
}
```

### SPEC-03 (`status=extracted`)
```json
{
  "document_id": "SPEC-03",
  "feature_name": "Reliable Webhook Delivery & Retry Policy",
  "status": "extracted",
  "target_release": "Q3-2026-R2",
  "acceptance_criteria": [
    {
      "id": "AC-01",
      "title": "Dispatch signed webhook payload on invoice.paid event",
      "given": "An invoice.paid event occurs and a customer has a registered HTTPS endpoint",
      "when": "The webhook dispatcher sends the event",
      "then": "It must POST a signed JSON payload containing an X-Signature-256 HMAC header to the customer's registered HTTPS endpoint",
      "priority": "must",
      "source_quote": "When an invoice.paid event occurs, the webhook dispatcher must POST a signed JSON payload containing an X-Signature-256 HMAC header to the customer's registered HTTPS endpoint."
    },
    {
      "id": "AC-02",
      "title": "Define successful webhook delivery",
      "given": "The webhook dispatcher sends a payload to a target endpoint",
      "when": "The target endpoint responds",
      "then": "A delivery is considered successful only if the target endpoint responds with a 2xx HTTP status within 10 seconds",
      "priority": "must",
      "source_quote": "A delivery is considered successful only if the target endpoint responds with a 2xx HTTP status within 10 seconds."
    },
    {
      "id": "AC-03",
      "title": "Retry failed webhook delivery with exponential backoff",
      "given": "A webhook delivery encounters a network timeout or non-2xx response (5xx/429)",
      "when": "The delivery attempt fails",
      "then": "The worker must retry up to 5 times using exponential backoff (1m, 5m, 15m, 1h, 6h)",
      "priority": "must",
      "source_quote": "On network timeout or non-2xx response (5xx/429), the worker must retry up to 5 times using exponential backoff (1m, 5m, 15m, 1h, 6h)."
    },
    {
      "id": "AC-04",
      "title": "Handle exhausted retries with DLQ and alert",
      "given": "All 5 retries for a webhook delivery fail",
      "when": "The final retry attempt fails",
      "then": "The event must be moved to the Dead-Letter Queue (DLQ) and an alert email should be sent to the workspace owner",
      "priority": "must",
      "source_quote": "After all 5 retries fail, the event must be moved to the Dead-Letter Queue (DLQ) and an alert email should be sent to the workspace owner."
    },
    {
      "id": "AC-05",
      "title": "Reject plain HTTP endpoints at registration time",
      "given": "A customer attempts to register an endpoint using plain HTTP (non-TLS)",
      "when": "Registration is submitted",
      "then": "The endpoint must be rejected at registration time with HTTP 400",
      "priority": "must",
      "source_quote": "Endpoints using plain HTTP (non-TLS) must be rejected at registration time with HTTP 400."
    }
  ],
  "open_questions": [],
  "unanswerable_reason": null
}
```

### SPEC-04 (`status=extracted`)
```json
{
  "document_id": "SPEC-04",
  "feature_name": "Role-Based CSV Export for Audit Logs",
  "status": "extracted",
  "target_release": "unknown / not in context",
  "acceptance_criteria": [
    {
      "id": "AC-01",
      "title": "Role-Based Access Control for Audit-Log Export",
      "given": "An authenticated user makes a request to trigger an audit-log CSV export",
      "when": "The user does not possess the 'ComplianceAdmin' or 'SecurityAuditor' role",
      "then": "The system must reject the request and return HTTP 403 Forbidden",
      "priority": "must",
      "source_quote": "Only users with the 'ComplianceAdmin' or 'SecurityAuditor' role must be allowed to trigger an audit-log CSV export; users with 'Viewer' or 'Editor' roles must receive HTTP 403 Forbidden."
    },
    {
      "id": "AC-02",
      "title": "Asynchronous Processing for Large Exports",
      "given": "An authorized user requests an audit-log CSV export",
      "when": "The export covers more than 10,000 rows",
      "then": "The system must process the export asynchronously as a background job and return HTTP 202 Accepted with a job_id",
      "priority": "must",
      "source_quote": "Exports covering more than 10,000 rows must be processed asynchronously as a background job and return HTTP 202 Accepted with a job_id rather than blocking the HTTP request."
    },
    {
      "id": "AC-03",
      "title": "PII Email Masking in Exported CSV",
      "given": "An export is being generated for a user",
      "when": "The caller lacks the 'export:unmasked_pii' permission",
      "then": "The generated CSV files must mask PII email addresses (e.g., j***@company.com)",
      "priority": "must",
      "source_quote": "Generated CSV files must mask PII email addresses (e.g., j***@company.com) unless the caller explicitly has the 'export:unmasked_pii' permission."
    },
    {
      "id": "AC-04",
      "title": "Expiration of Download Links",
      "given": "An export has completed and a download link has been generated",
      "when": "24 hours have elapsed since generation",
      "then": "The download links for completed exports should expire automatically",
      "priority": "should",
      "source_quote": "Download links for completed exports should expire automatically after 24 hours."
    }
  ],
  "open_questions": [],
  "unanswerable_reason": null
}
```

### SPEC-05 (`status=extracted`)
```json
{
  "document_id": "SPEC-05",
  "feature_name": "Knowledge Base PDF Ingestion",
  "status": "extracted",
  "target_release": "v1.9.0",
  "acceptance_criteria": [
    {
      "id": "AC-01",
      "title": "Validate PDF file size limit",
      "given": "A workspace admin is using the upload endpoint",
      "when": "They upload a PDF file exceeding 25 MB",
      "then": "The file must be rejected with HTTP 413 Payload Too Large",
      "priority": "must",
      "source_quote": "The upload endpoint must accept only PDF files up to 25 MB; files exceeding 25 MB must be rejected with HTTP 413 Payload Too Large, and non-PDF MIME types must be rejected with HTTP 415."
    },
    {
      "id": "AC-02",
      "title": "Validate non-PDF MIME types",
      "given": "A workspace admin is using the upload endpoint",
      "when": "They upload a file with a non-PDF MIME type",
      "then": "The file must be rejected with HTTP 415 Unsupported Media Type",
      "priority": "must",
      "source_quote": "The upload endpoint must accept only PDF files up to 25 MB; files exceeding 25 MB must be rejected with HTTP 413 Payload Too Large, and non-PDF MIME types must be rejected with HTTP 415."
    },
    {
      "id": "AC-03",
      "title": "Handle encrypted or password-protected PDFs",
      "given": "A workspace admin uploads an encrypted or password-protected PDF",
      "when": "The ingestion pipeline processes the document",
      "then": "Ingestion must fail with status 'UNREADABLE_ENCRYPTED' and surface a clear remediation message in the UI",
      "priority": "must",
      "source_quote": "Encrypted or password-protected PDFs must fail ingestion with status 'UNREADABLE_ENCRYPTED' and surface a clear remediation message in the UI."
    },
    {
      "id": "AC-04",
      "title": "Searchability latency for successfully parsed documents",
      "given": "A successfully parsed document is under 50 pages",
      "when": "It is split into chunks and indexed",
      "then": "It must become searchable within 60 seconds",
      "priority": "must",
      "source_quote": "Every successfully parsed document must be split into chunks and become searchable within 60 seconds for documents under 50 pages."
    },
    {
      "id": "AC-05",
      "title": "Removal of indexed chunks on document deletion",
      "given": "A document exists in the knowledge base with indexed chunks in the vector store",
      "when": "The document is deleted from the knowledge base",
      "then": "All of its indexed chunks must be removed from the vector store within 5 minutes",
      "priority": "must",
      "source_quote": "Deleting a document from the knowledge base must remove all of its indexed chunks from the vector store within 5 minutes."
    }
  ],
  "open_questions": [],
  "unanswerable_reason": null
}
```

### SPEC-06 (`status=insufficient_context`)
```json
{
  "document_id": "SPEC-06",
  "feature_name": "Project Aurora Vision",
  "status": "insufficient_context",
  "target_release": "unknown / not in context",
  "acceptance_criteria": [],
  "open_questions": [
    "What are the specific functional requirements and technical specifications for Project Aurora?",
    "What concrete features need to be implemented?"
  ],
  "unanswerable_reason": "The document contains only high-level marketing vision and executive enthusiasm without any concrete functional requirements, system behaviors, or testable specifications."
}
```
