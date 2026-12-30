"""Unit tests for T04 Production Tool Engineering (Rubric Items 4, 5, 6, 7)."""

from __future__ import annotations

import unittest

from src.core.llm_client import LLMClient
from src.t04_tool_engineering.run_t04 import TOOL_SELECTION_DATASET, evaluate_t04
from src.t04_tool_engineering.shaped_tools import ShapedIssueToolset, select_tools_for_task
from src.t04_tool_engineering.tool_protocol import (
    CanonicalToolCall,
    CanonicalToolResult,
    UnsupportedToolChoiceError,
    build_anthropic_tool_payload,
    build_gemini_tool_payload,
    pack_parallel_tool_results_message,
)


class TestT04ToolEngineering(unittest.TestCase):
    def test_pe11_tool_choice_auto_and_none_enforced_for_claude_5_5_models(self) -> None:
        ro_tools = select_tools_for_task("read_only_triage")

        # Claude Opus 5.5 accepts auto + strict: true
        opus_auto = build_anthropic_tool_payload(
            model_name="claude-opus-5-5",
            system_prompt="sys",
            messages=[{"role": "user", "content": "hi"}],
            mcp_tools=ro_tools,
            tool_choice="auto",
            strict_tool_use=True,
        )
        self.assertEqual(opus_auto["tool_choice"], {"type": "auto"})
        self.assertTrue(all(t["strict"] is True for t in opus_auto["tools"]))
        self.assertTrue(
            all(t["input_schema"]["additionalProperties"] is False for t in opus_auto["tools"])
        )

        # Claude Sonnet 5.5 accepts none + strict: true
        sonnet_none = build_anthropic_tool_payload(
            model_name="claude-sonnet-5-5",
            system_prompt="sys",
            messages=[{"role": "user", "content": "explain"}],
            mcp_tools=ro_tools,
            tool_choice="none",
            strict_tool_use=True,
        )
        self.assertEqual(sonnet_none["tool_choice"], {"type": "none"})

        # Forced tool choice MUST be rejected on Claude 5.5 and whenever strict_tool_use=True
        for model_name in ("claude-opus-5-5", "claude-sonnet-5-5", "gemini-3.5-flash-lite"):
            with self.assertRaises(UnsupportedToolChoiceError):
                build_anthropic_tool_payload(
                    model_name=model_name,
                    system_prompt="sys",
                    messages=[{"role": "user", "content": "force"}],
                    mcp_tools=ro_tools,
                    tool_choice="any",
                    strict_tool_use=True,
                )
            with self.assertRaises(UnsupportedToolChoiceError):
                build_gemini_tool_payload(
                    model_name=model_name,
                    system_prompt="sys",
                    contents=[{"role": "user", "parts": [{"text": "force"}]}],
                    mcp_tools=ro_tools,
                    tool_choice="specific_tool",
                    strict_tool_use=True,
                )

    def test_ag03_parallel_tool_results_batched_in_single_message_with_matching_ids(self) -> None:
        toolset = ShapedIssueToolset()
        calls = [
            CanonicalToolCall("tu_1", "get_issue_status", {"issue_key": "L3AI-102"}, "tu_1"),
            CanonicalToolCall("tu_2", "get_issue_status", {"issue_key": "L3AI-104"}, "tu_2"),
            CanonicalToolCall("tu_3", "get_issue_status", {"issue_key": "L3AI-9999"}, "tu_3"),
        ]
        results = [toolset.execute_call(c) for c in calls]

        gem_turn, canon_msg = pack_parallel_tool_results_message(results, calls)
        self.assertEqual(len(gem_turn["parts"]), 3)
        self.assertEqual(len(canon_msg["content"]), 3)
        for i, call in enumerate(calls):
            self.assertEqual(canon_msg["content"][i]["tool_use_id"], call.call_id)
            self.assertEqual(gem_turn["parts"][i]["functionResponse"]["id"], call.call_id)
        # 3rd call failed with actionable is_error=True
        self.assertTrue(canon_msg["content"][2]["is_error"])
        self.assertIn("how_to_fix", canon_msg["content"][2]["content"])

        # Mismatched ID or missing result must raise ValueError
        with self.assertRaises(ValueError):
            pack_parallel_tool_results_message(results[:2], calls)

        bad_id_results = list(results)
        bad_id_results[1] = CanonicalToolResult("wrong_id", "get_issue_status", False, {})
        with self.assertRaises(ValueError):
            pack_parallel_tool_results_message(bad_id_results, calls)

    def test_ag04_pagination_truncation_idempotency_and_task_scoping(self) -> None:
        toolset = ShapedIssueToolset()

        # Task scoping
        ro = [t["name"] for t in select_tools_for_task("read_only_triage")]
        self.assertEqual(ro, ["get_issue_status", "search_issues"])
        with self.assertRaises(ValueError):
            select_tools_for_task("nonexistent_profile")

        # Pagination across 6 issues
        p1 = toolset.execute_call(CanonicalToolCall("p1", "search_issues", {"page_size": 2}))
        p2 = toolset.execute_call(
            CanonicalToolCall("p2", "search_issues", {"page_size": 2, "cursor": p1.content["next_cursor"]})
        )
        p3 = toolset.execute_call(
            CanonicalToolCall("p3", "search_issues", {"page_size": 2, "cursor": p2.content["next_cursor"]})
        )
        all_keys = [i["issue_key"] for p in (p1, p2, p3) for i in p.content["issues"]]
        self.assertEqual(len(all_keys), 6)
        self.assertEqual(len(set(all_keys)), 6)
        self.assertTrue(p1.content["has_more"])
        self.assertFalse(p3.content["has_more"])

        # Truncation
        tr = toolset.execute_call(
            CanonicalToolCall(
                "tr1",
                "get_issue_status",
                {"issue_key": "L3AI-106", "include_comments": True, "max_comment_chars": 80},
            )
        )
        self.assertTrue(tr.content["truncated"])
        self.assertTrue(tr.content["comments"][0]["truncated"])
        self.assertLessEqual(len(tr.content["comments"][0]["text"]), 83)

        # Missing idempotency_key on write MUST fail schema validation
        no_idem = toolset.execute_call(
            CanonicalToolCall("ni1", "add_issue_comment", {"issue_key": "L3AI-104", "comment_text": "No key"})
        )
        self.assertTrue(no_idem.is_error)
        self.assertEqual(no_idem.content["error_code"], "SCHEMA_VALIDATION_ERROR")

        # Idempotent replay & conflict on add_issue_comment
        c1 = toolset.execute_call(
            CanonicalToolCall(
                "c1",
                "add_issue_comment",
                {"issue_key": "L3AI-104", "comment_text": "Once only", "idempotency_key": "idem-unit-01"},
            )
        )
        c2 = toolset.execute_call(
            CanonicalToolCall(
                "c2",
                "add_issue_comment",
                {"issue_key": "L3AI-104", "comment_text": "Once only", "idempotency_key": "idem-unit-01"},
            )
        )
        c_conf = toolset.execute_call(
            CanonicalToolCall(
                "c3",
                "add_issue_comment",
                {"issue_key": "L3AI-104", "comment_text": "Different!", "idempotency_key": "idem-unit-01"},
            )
        )
        self.assertFalse(c1.content["idempotent_replay"])
        self.assertTrue(c2.content["idempotent_replay"])
        self.assertEqual(c1.content["comment_count"], c2.content["comment_count"])
        self.assertTrue(c_conf.is_error)
        self.assertEqual(c_conf.content["error_code"], "IDEMPOTENCY_KEY_CONFLICT")

        # Idempotent delete replay
        d1 = toolset.execute_call(
            CanonicalToolCall(
                "d1",
                "delete_issue",
                {"issue_key": "L3AI-107", "reason": "Cleanup", "idempotency_key": "idem-del-01"},
            )
        )
        d2 = toolset.execute_call(
            CanonicalToolCall(
                "d2",
                "delete_issue",
                {"issue_key": "L3AI-107", "reason": "Cleanup", "idempotency_key": "idem-del-01"},
            )
        )
        self.assertFalse(d1.is_error)
        self.assertFalse(d1.content["idempotent_replay"])
        self.assertFalse(d2.is_error)
        self.assertTrue(d2.content["idempotent_replay"])

    def test_labelled_dataset_balance_and_mock_t04_gateway(self) -> None:
        self.assertEqual(len(TOOL_SELECTION_DATASET), 16)
        counts: dict[str, int] = {}
        for case in TOOL_SELECTION_DATASET:
            counts[case.expected_tool] = counts.get(case.expected_tool, 0) + 1
        self.assertEqual(
            counts,
            {
                "get_issue_status": 4,
                "search_issues": 4,
                "add_issue_comment": 4,
                "NO_TOOL": 4,
            },
        )
        summary = evaluate_t04(LLMClient(provider="mock"), write_reports=False)
        self.assertTrue(summary["evaluation_gateway_passed"])


if __name__ == "__main__":
    unittest.main()
