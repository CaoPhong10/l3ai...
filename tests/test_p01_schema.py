"""Unit tests for P01 schema contract, hallucination guard, and prompt layout."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from src.p01_instruction_design.prompts import SYSTEM_PROMPT, build_user_prompt
from src.p01_instruction_design.schema import AcceptanceCriteriaExtraction, UNKNOWN_SENTINEL


class TestP01SchemaAndPrompt(unittest.TestCase):
    def test_prompt_puts_document_first_and_task_last(self) -> None:
        user_prompt = build_user_prompt(
            document_id="SPEC-01",
            product_context="Auth",
            specification_document="Users must log in with MFA.",
        )
        doc_pos = user_prompt.index("<document>")
        ctx_pos = user_prompt.index("<context>")
        task_pos = user_prompt.index("<task>")
        self.assertLess(doc_pos, ctx_pos)
        self.assertLess(ctx_pos, task_pos)
        self.assertIn("<constraints>", SYSTEM_PROMPT)
        self.assertIn("Reason:", SYSTEM_PROMPT)
        self.assertIn(UNKNOWN_SENTINEL, SYSTEM_PROMPT)

    def test_hallucination_guard_insufficient_context_contract(self) -> None:
        valid_unanswerable = AcceptanceCriteriaExtraction.model_validate(
            {
                "document_id": "SPEC-06",
                "feature_name": "Project Aurora",
                "status": "insufficient_context",
                "target_release": UNKNOWN_SENTINEL,
                "acceptance_criteria": [],
                "open_questions": ["Missing concrete functional specs."],
                "unanswerable_reason": "Document only contains marketing slogans without requirements.",
            }
        )
        self.assertEqual(valid_unanswerable.status, "insufficient_context")

        # Reject insufficient_context without unanswerable_reason
        with self.assertRaises(ValidationError):
            AcceptanceCriteriaExtraction.model_validate(
                {
                    "document_id": "SPEC-06",
                    "feature_name": "Project Aurora",
                    "status": "insufficient_context",
                    "target_release": UNKNOWN_SENTINEL,
                    "acceptance_criteria": [],
                    "open_questions": [],
                    "unanswerable_reason": None,
                }
            )

        # Reject extracted status with 0 criteria
        with self.assertRaises(ValidationError):
            AcceptanceCriteriaExtraction.model_validate(
                {
                    "document_id": "SPEC-01",
                    "feature_name": "Login",
                    "status": "extracted",
                    "target_release": "v1.0",
                    "acceptance_criteria": [],
                    "open_questions": [],
                    "unanswerable_reason": None,
                }
            )


if __name__ == "__main__":
    unittest.main()
