"""Unit tests for P02 holdout integrity, few-shot schema conformance, and scoring."""

from __future__ import annotations

import unittest

from src.p02_few_shot.dataset import BUG_HOLDOUT_CASES
from src.p02_few_shot.prompts import FEW_SHOT_EXAMPLES
from src.p02_few_shot.run_p02 import score_prediction
from src.p02_few_shot.schema import BugClassification, BugClassificationWithCoT


class TestP02EvalIntegrity(unittest.TestCase):
    def test_holdout_set_has_zero_overlap_with_few_shot_examples(self) -> None:
        example_ids = {str(ex["ticket_id"]) for ex in FEW_SHOT_EXAMPLES}
        example_titles = {str(ex["title"]).strip().lower() for ex in FEW_SHOT_EXAMPLES}

        holdout_ids = {c.ticket_id for c in BUG_HOLDOUT_CASES}
        holdout_titles = {c.title.strip().lower() for c in BUG_HOLDOUT_CASES}

        self.assertTrue(example_ids.isdisjoint(holdout_ids))
        self.assertTrue(example_titles.isdisjoint(holdout_titles))
        self.assertGreaterEqual(len(FEW_SHOT_EXAMPLES), 3)
        self.assertLessEqual(len(FEW_SHOT_EXAMPLES), 5)
        self.assertGreaterEqual(len(BUG_HOLDOUT_CASES), 10)

    def test_all_few_shot_examples_match_exact_output_schema(self) -> None:
        for ex in FEW_SHOT_EXAMPLES:
            output_obj = dict(ex["output"])  # type: ignore[arg-type]
            BugClassification.model_validate(output_obj)

            cot_obj = dict(output_obj)
            cot_obj["reasoning_steps"] = ex["reasoning_steps"]
            BugClassificationWithCoT.model_validate(cot_obj)

    def test_scoring_logic(self) -> None:
        case = BUG_HOLDOUT_CASES[0]
        perfect = score_prediction(
            case,
            {
                "severity": case.expected_severity,
                "category": case.expected_category,
                "assigned_team": case.expected_team,
                "needs_more_info": case.expected_needs_more_info,
            },
        )
        self.assertTrue(perfect["exact_match"])
        self.assertEqual(perfect["field_score"], 1.0)

        half = score_prediction(
            case,
            {
                "severity": case.expected_severity,
                "category": "ui_ux",
                "assigned_team": "frontend_web",
                "needs_more_info": case.expected_needs_more_info,
            },
        )
        self.assertFalse(half["exact_match"])
        self.assertEqual(half["field_score"], 0.5)


if __name__ == "__main__":
    unittest.main()
