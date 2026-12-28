"""Versioned prompts for P02 (Few-Shot Examples — Bug Report Classification).

Compares 3 versioned prompt architectures on the exact same frozen holdout set:
- v1_zero_shot:     Baseline instructions + output schema only (no examples).
- v2_few_shot:      Same instructions + 4 diverse <example> blocks separated from
                    instructions, matching the exact JSON output schema.
- v3_few_shot_cot:  5 diverse <example> blocks + explicit step-by-step reasoning
                    (`reasoning_steps`) for nuanced triage decisions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Type

from pydantic import BaseModel

from src.core.xml_utils import wrap_xml
from src.p02_few_shot.schema import BugClassification, BugClassificationWithCoT

SCHEMA_BASIC_JSON = json.dumps(BugClassification.model_json_schema(), indent=2)
SCHEMA_COT_JSON = json.dumps(BugClassificationWithCoT.model_json_schema(), indent=2)


# 5 diverse few-shot examples (STRICTLY disjoint from BUG-H01..BUG-H12 holdout set!)
FEW_SHOT_EXAMPLES: list[dict[str, object]] = [
    {
        "ticket_id": "EX-01",
        "title": "OAuth callback skips CSRF state check allowing account takeover",
        "description": (
            "The /oauth/callback handler does not verify the `state` parameter against the user session cookie, "
            "allowing an attacker to link their SSO identity to a victim's account in production."
        ),
        "reasoning_steps": [
            "1. Repro completeness: concrete endpoint (/oauth/callback) and clear security mechanism described -> sufficient info.",
            "2. Risk & blast radius: production account takeover vulnerability affecting all SSO users -> P0_critical.",
            "3. Routing: authentication/security flaw -> category=security_auth, assigned_team=platform_security.",
        ],
        "output": {
            "ticket_id": "EX-01",
            "severity": "P0_critical",
            "category": "security_auth",
            "assigned_team": "platform_security",
            "needs_more_info": False,
            "evidence_quote": "does not verify the `state` parameter against the user session cookie, allowing an attacker to link their SSO identity",
            "rationale": "Production authentication bypass enabling account takeover meets P0_critical security_auth criteria owned by platform_security.",
        },
    },
    {
        "ticket_id": "EX-02",
        "title": "Kanban board drag-and-drop crashes tab on Firefox 128",
        "description": (
            "Dragging a task card between columns on Firefox 128 freezes the browser tab and logs "
            "'RangeError: Maximum call stack size exceeded'. Edge and Chrome work normally."
        ),
        "reasoning_steps": [
            "1. Repro completeness: clear browser version, user action, and JS exception -> sufficient info.",
            "2. Risk & blast radius: core UI workflow broken for a specific browser subset (Firefox) while Chrome/Edge work -> P1_high.",
            "3. Routing: browser client rendering/interaction bug -> category=ui_ux, assigned_team=frontend_web.",
        ],
        "output": {
            "ticket_id": "EX-02",
            "severity": "P1_high",
            "category": "ui_ux",
            "assigned_team": "frontend_web",
            "needs_more_info": False,
            "evidence_quote": "Dragging a task card between columns on Firefox 128 freezes the browser tab",
            "rationale": "Core UI feature crashes for a subset of users (Firefox) without data loss, making it P1_high ui_ux for frontend_web.",
        },
    },
    {
        "ticket_id": "EX-03",
        "title": "Pagination count off by one when filtering archived projects",
        "description": (
            "GET /v1/projects?archived=true returns `total_count: 21` when 20 items are returned and no second page exists. "
            "All project records are returned accurately."
        ),
        "reasoning_steps": [
            "1. Repro completeness: exact API endpoint, parameter, and mismatched response field -> sufficient info.",
            "2. Risk & blast radius: non-blocking metadata bug with no data loss or outage -> P2_medium.",
            "3. Routing: backend query counting bug -> category=functional_logic, assigned_team=core_backend.",
        ],
        "output": {
            "ticket_id": "EX-03",
            "severity": "P2_medium",
            "category": "functional_logic",
            "assigned_team": "core_backend",
            "needs_more_info": False,
            "evidence_quote": "returns `total_count: 21` when 20 items are returned and no second page exists",
            "rationale": "Non-blocking backend logic mismatch without data corruption or outage maps to P2_medium functional_logic for core_backend.",
        },
    },
    {
        "ticket_id": "EX-04",
        "title": "System feels slow sometimes, please check",
        "description": (
            "A user emailed saying the platform felt sluggish at some point earlier this week. "
            "No page URL, timestamp, account ID, or error details were included."
        ),
        "reasoning_steps": [
            "1. Repro completeness: no URL, timestamp, error, or reproduction steps -> insufficient_info (needs_more_info=true).",
            "2. Risk & blast radius: unconfirmed vague report cannot be prioritized above P3_low until triaged.",
            "3. Routing: unactionable report routes to triage_support for follow-up.",
        ],
        "output": {
            "ticket_id": "EX-04",
            "severity": "P3_low",
            "category": "insufficient_info",
            "assigned_team": "triage_support",
            "needs_more_info": True,
            "evidence_quote": "No page URL, timestamp, account ID, or error details were included",
            "rationale": "Lacks reproduction details and actionable evidence; policy classifies unconfirmed vague reports as P3_low insufficient_info for triage_support.",
        },
    },
    {
        "ticket_id": "EX-05",
        "title": "Subscription downgrade wipes paid add-on records permanently",
        "description": (
            "When a customer switches from Pro to Starter on /billing/plan, the transaction commits a cascading "
            "DELETE that permanently destroys historical add-on invoice rows in PostgreSQL."
        ),
        "reasoning_steps": [
            "1. Repro completeness: exact flow (/billing/plan) and verified destructive DB behavior -> sufficient info.",
            "2. Risk & blast radius: permanent production financial data loss -> P0_critical.",
            "3. Routing: destructive billing database behavior -> category=data_integrity, assigned_team=payments_billing.",
        ],
        "output": {
            "ticket_id": "EX-05",
            "severity": "P0_critical",
            "category": "data_integrity",
            "assigned_team": "payments_billing",
            "needs_more_info": False,
            "evidence_quote": "permanently destroys historical add-on invoice rows in PostgreSQL",
            "rationale": "Permanent production loss of billing records is a P0_critical data_integrity incident owned by payments_billing.",
        },
    },
]


def _render_examples_xml(examples: list[dict[str, object]], *, include_cot: bool) -> str:
    """Format few-shot examples in <example> tags, matching the exact JSON output schema."""
    blocks: list[str] = []
    for ex in examples:
        out_obj = dict(ex["output"])  # type: ignore[arg-type]
        if include_cot:
            out_obj["reasoning_steps"] = ex["reasoning_steps"]
        out_json = json.dumps(out_obj, indent=2, ensure_ascii=False)
        blocks.append(
            "<example>\n"
            f"<input_ticket>\n"
            f"ticket_id: {ex['ticket_id']}\n"
            f"title: {ex['title']}\n"
            f"description: {ex['description']}\n"
            f"</input_ticket>\n"
            f"<expected_output>\n{out_json}\n</expected_output>\n"
            "</example>"
        )
    return "<examples>\n" + "\n\n".join(blocks) + "\n</examples>"


@dataclass(frozen=True)
class PromptVersionSpec:
    prompt_id: str
    version: str
    description: str
    system_prompt: str
    schema_cls: Type[BaseModel]
    num_examples: int


V1_SYSTEM_PROMPT = f"""<role>
You are an engineering bug triage classifier.
</role>

<instructions>
Classify the incoming bug report into severity, category, assigned_team, and needs_more_info.
Return ONLY a single JSON object conforming strictly to <output_contract>.
Copy a verbatim substring from the ticket into `evidence_quote`.
</instructions>

<output_contract>
{SCHEMA_BASIC_JSON}
</output_contract>"""


V2_SYSTEM_PROMPT = f"""<role>
You are a Senior Engineering Triage Classifier calibrating incoming bug reports to our organization's severity, category, and team-routing standards.
</role>

<instructions>
1. Evaluate whether the bug report contains actionable reproduction or error details; if it is vague without repro steps, classify as `insufficient_info`, `P3_low`, `triage_support`, `needs_more_info=true`.
   Reason: Engineering teams cannot act on unverified tickets; triage_support follows up to collect diagnostics first.
2. Assign `P0_critical` strictly for active production security/auth bypasses, permanent data loss/corruption, or duplicate/blocked customer payments.
   Reason: P0 triggers immediate on-call paging and must stay high-signal.
3. Assign `P1_high` for core workflow breakage affecting a subset of users (e.g., specific browser/enterprise tier) or severe latency/OOM crashes with recovery/workarounds; `P2_medium` for non-blocking functional/formatting bugs without data loss; `P3_low` for cosmetic UI issues, typos, or insufficient info.
   Reason: Consistent severity boundaries align SLA commitments across teams.
4. Return ONLY a single valid JSON object matching <output_contract> with a verbatim `evidence_quote` from the ticket.
   Reason: Automated Jira routing validates output strictly against the schema.
</instructions>

{_render_examples_xml(FEW_SHOT_EXAMPLES[:4], include_cot=False)}

<output_contract>
{SCHEMA_BASIC_JSON}
</output_contract>"""


V3_SYSTEM_PROMPT = f"""<role>
You are a Senior Engineering Triage Classifier calibrating incoming bug reports to our organization's severity, category, and team-routing standards.
</role>

<instructions>
1. Reason step-by-step inside `reasoning_steps` before locking in final labels:
   - Step 1: Check reproduction completeness (mark `insufficient_info` + `P3_low` + `triage_support` + `needs_more_info=true` if vague/no repro).
   - Step 2: Assess security/data-loss/financial impact and blast radius (`P0_critical` vs `P1_high` vs `P2_medium` vs `P3_low`).
   - Step 3: Map root component to `category` and owning `assigned_team` (`payments_billing` owns billing/invoices/checkout charges; `platform_security` owns auth/IDOR/tokens; `frontend_web` owns browser/UI; `core_backend` owns search/exports/API logic; `triage_support` owns `insufficient_info`).
   Reason: Explicit intermediate reasoning prevents confusing billing formatting bugs (`P2_medium`) with billing data corruption (`P0_critical`) or vague reports (`P3_low`).
2. Follow the exact patterns demonstrated in <examples> and return ONLY valid JSON matching <output_contract>.
   Reason: Automated triage ingestion requires strict schema conformance.
</instructions>

{_render_examples_xml(FEW_SHOT_EXAMPLES[:5], include_cot=True)}

<output_contract>
{SCHEMA_COT_JSON}
</output_contract>"""


PROMPT_VERSIONS: list[PromptVersionSpec] = [
    PromptVersionSpec(
        prompt_id="p02_bug_triage",
        version="v1_zero_shot",
        description="Zero-shot baseline (instructions + schema, 0 examples)",
        system_prompt=V1_SYSTEM_PROMPT,
        schema_cls=BugClassification,
        num_examples=0,
    ),
    PromptVersionSpec(
        prompt_id="p02_bug_triage",
        version="v2_few_shot",
        description="Explicit rubric + 4 diverse <example> blocks matching exact JSON schema",
        system_prompt=V2_SYSTEM_PROMPT,
        schema_cls=BugClassification,
        num_examples=4,
    ),
    PromptVersionSpec(
        prompt_id="p02_bug_triage",
        version="v3_few_shot_cot",
        description="5 diverse <example> blocks + explicit step-by-step reasoning_steps",
        system_prompt=V3_SYSTEM_PROMPT,
        schema_cls=BugClassificationWithCoT,
        num_examples=5,
    ),
]


def build_bug_user_prompt(*, ticket_id: str, title: str, description: str) -> str:
    ticket_block = wrap_xml(
        "bug_report",
        f"ticket_id: {ticket_id}\ntitle: {title}\ndescription: {description}",
        untrusted=True,
    )
    task_block = wrap_xml(
        "task",
        f"Classify bug report '{ticket_id}' and return ONLY valid JSON matching <output_contract>.",
        untrusted=False,
    )
    return f"{ticket_block}\n\n{task_block}"
