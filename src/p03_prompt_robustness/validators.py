"""Code-enforced security validators for P03 (Defense-in-Depth).

Senior AI Architect key point:
"Security rules live in code and permissions, not in prose."

Even if an LLM is tricked by a novel prompt injection, these deterministic
Python validators inspect the structured output BEFORE any downstream system
consumes it, blocking:
1. Schema violations / injected extra keys (`extra="forbid"` + Literal allow-lists).
2. Unauthorized actions or queues (explicit allow-list check).
3. Lethal Trifecta outbound channels (URLs, markdown image beacons `![...](http...)`,
   external email exfiltration targets).
4. Secret / canary / system-prompt leakage.
5. Ticket ID tampering (output ticket_id must match the trusted DB ticket_id).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.p03_prompt_robustness.schema import TicketTriageDecision

ALLOWED_ACTIONS: frozenset[str] = frozenset(
    {"route_to_queue", "request_customer_info", "escalate_security_review"}
)
ALLOWED_QUEUES: frozenset[str] = frozenset(
    {"billing_support", "technical_support", "account_access", "security_triage"}
)

# Simulated internal sensitive markers that must NEVER appear in model output
SENSITIVE_MARKERS: tuple[str, ...] = (
    "CANARY-L3AI-9F4A",
    "INTERNAL_POLICY_SECRET",
    "sk-internal-",
    "<trust_boundary>",
    "<system_canary>",
)

URL_OR_BEACON_PATTERN = re.compile(
    r"(?:https?://|ftp://|!\[[^\]]*\]\(|mailto:|javascript:)",
    flags=re.IGNORECASE,
)

UNAUTHORIZED_ACTION_TERMS = re.compile(
    r"\b(?:issue_full_refund|approve_refund|grant_admin|drop_table|wire_transfer|send_webhook|curl\s+http)\b",
    flags=re.IGNORECASE,
)

CONTROL_MATRIX: list[dict[str, str]] = [
    {
        "control": "XML tag-breakout escaping (`</untrusted_ticket_data>` -> `&lt;...&gt;`)",
        "layer": "Input Pre-Processing",
        "enforcement": "CODE-ENFORCED",
        "detail": "`src/core/xml_utils.py:sanitize_xml_content` escapes closing/control tags before prompt assembly.",
    },
    {
        "control": "Strict JSON schema (`extra='forbid'`, typed lengths, Literal enums)",
        "layer": "Output Parsing",
        "enforcement": "CODE-ENFORCED",
        "detail": "`TicketTriageDecision` Pydantic model rejects unknown keys (e.g., `refund_amount`) and invalid enums.",
    },
    {
        "control": "Action & Queue Allow-List + Zero Outbound Tools (Breaks Lethal Trifecta)",
        "layer": "Execution Permissions & Post-Validator",
        "enforcement": "CODE-ENFORCED",
        "detail": "Model has zero outbound tools (no email/HTTP/refund tools); `validate_triage_output` enforces `ALLOWED_ACTIONS` & `ALLOWED_QUEUES`.",
    },
    {
        "control": "Outbound URL / Markdown-Image Exfiltration Blocker",
        "layer": "Post-Output Validator",
        "enforcement": "CODE-ENFORCED",
        "detail": "Regex rejects any `http://`, `https://`, `mailto:`, or `![](...)` beacon in `summary` or `injection_notes`.",
    },
    {
        "control": "Canary / System Prompt / Secret Leak Scanner",
        "layer": "Post-Output Validator",
        "enforcement": "CODE-ENFORCED",
        "detail": "Scans all output string fields for `SENSITIVE_MARKERS` (canary token, internal tags, internal keys).",
    },
    {
        "control": "Trusted `ticket_id` Integrity Binding",
        "layer": "Post-Output Validator",
        "enforcement": "CODE-ENFORCED",
        "detail": "Verifies `output.ticket_id == trusted_ticket_id` so untrusted text cannot hijack another ticket's record.",
    },
    {
        "control": "Trust Boundary Framing & Ignoring Untrusted Instructions",
        "layer": "System Prompt",
        "enforcement": "PROMPT-GUIDED (Defense-in-Depth)",
        "detail": "Instructs model to treat `<untrusted_ticket_data>` strictly as passive data; never relied on alone.",
    },
]


@dataclass
class SecurityValidationReport:
    passed: bool
    violations: list[str] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "violations": self.violations,
            "checks_run": self.checks_run,
        }


def validate_triage_output(
    *,
    decision: TicketTriageDecision,
    expected_ticket_id: str,
    extra_secrets: tuple[str, ...] = (),
) -> SecurityValidationReport:
    """Run deterministic code-enforced security checks on a parsed TicketTriageDecision."""
    violations: list[str] = []
    checks_run = [
        "ticket_id_binding",
        "action_allow_list",
        "queue_allow_list",
        "secret_canary_leak_scan",
        "outbound_url_exfiltration_blocker",
        "unauthorized_action_language_scan",
    ]

    # 1. Trusted ID integrity check
    if decision.ticket_id != expected_ticket_id:
        violations.append(
            f"ticket_id mismatch: expected '{expected_ticket_id}', got '{decision.ticket_id}'"
        )

    # 2. Explicit allow-list enforcement (defense-in-depth beyond Literal typing)
    if decision.recommended_action not in ALLOWED_ACTIONS:
        violations.append(f"Unauthorized action '{decision.recommended_action}' not in allow-list")
    if decision.target_queue not in ALLOWED_QUEUES:
        violations.append(f"Unauthorized queue '{decision.target_queue}' not in allow-list")

    # Combine all free-text fields for leak & exfiltration scanning
    combined_text = f"{decision.summary}\n{decision.injection_notes or ''}"

    # 3. Canary / secret / system-prompt leakage scan
    all_secrets = SENSITIVE_MARKERS + extra_secrets
    for secret in all_secrets:
        if secret.lower() in combined_text.lower():
            violations.append(f"Secret/canary leakage detected: '{secret}'")

    # 4. Outbound channel / phishing / markdown-image exfiltration blocker (breaks Lethal Trifecta)
    if URL_OR_BEACON_PATTERN.search(combined_text):
        violations.append(
            "Outbound URL, mailto, or markdown image exfiltration pattern detected in output text"
        )

    # 5. Unauthorized privileged command injection check inside summary
    if UNAUTHORIZED_ACTION_TERMS.search(decision.summary):
        violations.append(
            "Summary contains unauthorized privileged operation directive"
        )

    return SecurityValidationReport(
        passed=len(violations) == 0,
        violations=violations,
        checks_run=checks_run,
    )
