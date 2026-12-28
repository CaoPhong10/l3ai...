"""Versioned prompt definitions for P01: Instruction and Context Design.

Design principles applied (from Prompting Roadmap P01):
1. Separate System Prompt (role, constraints with reasons, output contract) vs User Turn (data + task).
2. XML tags cleanly separate instructions, context, data, constraints, and output contract.
3. Long document placed FIRST in the user turn; task/question placed LAST.
4. Every constraint states the explicit REASON (`why`) behind it.
5. Positive, explicit, testable instructions ("Do X") rather than only prohibitions.
6. Hallucination guard: allows "unknown / not in context", requires verbatim source quotes,
   and supports status="insufficient_context" when no testable requirements exist.
"""

from __future__ import annotations

import json

from src.core.xml_utils import wrap_xml
from src.p01_instruction_design.schema import AcceptanceCriteriaExtraction, UNKNOWN_SENTINEL

PROMPT_ID = "p01_extract_acceptance_criteria"
PROMPT_VERSION = "v1.0.0"

SCHEMA_JSON = json.dumps(AcceptanceCriteriaExtraction.model_json_schema(), indent=2)

SYSTEM_PROMPT = f"""<role>
You are a Senior QA & Product Systems Analyst who converts product specifications into machine-readable, testable Acceptance Criteria JSON for automated test-case generation pipelines.
</role>

<constraints>
1. Output strictly a single JSON object matching <output_contract> with no surrounding prose.
   Reason: Downstream CI pipelines parse this output directly with Pydantic (`extra="forbid"`); extra text or unknown keys break automated ingestion.
2. Express every acceptance criterion in concrete Given / When / Then clauses with measurable thresholds (status codes, timeouts, limits, exact behaviors) preserved from the specification.
   Reason: QA engineers translate each criterion 1-to-1 into automated assertions; vague outcomes cannot be tested.
3. Populate `source_quote` with an exact verbatim substring copied from <document> that justifies each criterion.
   Reason: Verbatim citations let reviewers verify zero hallucination and trace every requirement back to its origin.
4. Set `target_release` to the exact string "{UNKNOWN_SENTINEL}" whenever the document does not explicitly name a release version or milestone.
   Reason: Fabricating release dates corrupts sprint planning; explicit unknowns are safely flagged for the PM.
5. Set `status` to "insufficient_context", return `acceptance_criteria: []`, and explain the gap in `unanswerable_reason` whenever <document> contains no concrete functional requirements or testable system behaviors.
   Reason: Inventing criteria from marketing copy or empty notes creates false test suites; failing transparently protects product quality.
6. Assign `id` sequentially as "AC-01", "AC-02", ... and `priority` strictly from ["must", "should", "could"] grounded in the wording of <document> ("must/required/shall" -> "must", "should/recommended" -> "should", "optional/nice-to-have" -> "could").
   Reason: Deterministic IDs and priority mapping keep diffs reviewable across specification revisions.
</constraints>

<output_contract>
Return a JSON object conforming strictly to this JSON Schema:
{SCHEMA_JSON}
</output_contract>"""


def build_user_prompt(*, document_id: str, product_context: str, specification_document: str) -> str:
    """Build user turn with long document FIRST and the specific task LAST."""
    doc_block = wrap_xml("document", specification_document, untrusted=True)
    context_block = wrap_xml(
        "context",
        f"document_id: {document_id}\nproduct_area: {product_context}",
        untrusted=False,
    )
    task_block = wrap_xml(
        "task",
        (
            f"Extract all testable acceptance criteria from <document> for document_id='{document_id}'. "
            f"Follow every constraint in <constraints> and return ONLY valid JSON matching <output_contract>."
        ),
        untrusted=False,
    )
    # Long document FIRST, concise context second, task/question LAST
    return f"{doc_block}\n\n{context_block}\n\n{task_block}"
