"""Unit tests for T01 Tool Schemas, Host Gatekeeper, and `is_error` feedback loop."""

from __future__ import annotations

import unittest
from typing import Any

from src.core.llm_client import LLMClient
from src.t01_tool_schemas.host import ToolCallProposal, ToolHost
from src.t01_tool_schemas.run_t01 import MAX_TOOL_ROUNDS, run_tool_agent_loop


class TestT01ToolSchemasAndHost(unittest.TestCase):
    def setUp(self) -> None:
        self.host = ToolHost()

    def test_valid_get_issue_status_succeeds(self) -> None:
        res = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c1",
                name="get_issue_status",
                arguments={"issue_key": "L3AI-104", "include_comments": True},
            )
        )
        self.assertFalse(res.is_error)
        self.assertTrue(res.host_validation_passed)
        self.assertTrue(res.handler_executed)
        assert res.data is not None
        self.assertEqual(res.data["status"], "IN_PROGRESS")
        self.assertEqual(len(res.data["comments"]), 2)

    def test_unknown_tool_blocked_by_allow_list(self) -> None:
        res = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c2",
                name="delete_issue_permanently",
                arguments={"issue_key": "L3AI-104"},
            )
        )
        self.assertTrue(res.is_error)
        self.assertFalse(res.host_validation_passed)
        self.assertFalse(res.handler_executed)
        self.assertEqual(res.error_code, "UNKNOWN_TOOL")
        self.assertIn("get_issue_status", res.how_to_fix or "")

    def test_malformed_issue_key_and_extra_fields_blocked_before_handler(self) -> None:
        # Bad regex format
        bad_fmt = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c3",
                name="get_issue_status",
                arguments={"issue_key": "l3ai_104"},
            )
        )
        self.assertTrue(bad_fmt.is_error)
        self.assertFalse(bad_fmt.host_validation_passed)
        self.assertFalse(bad_fmt.handler_executed)
        self.assertEqual(bad_fmt.error_code, "SCHEMA_VALIDATION_ERROR")
        self.assertIn("PROJECT-NUMBER", bad_fmt.how_to_fix or "")

        # Extra unexpected field (`extra="forbid"`)
        extra_key = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c4",
                name="get_issue_status",
                arguments={"issue_key": "L3AI-104", "admin_override": True},
            )
        )
        self.assertTrue(extra_key.is_error)
        self.assertFalse(extra_key.handler_executed)
        self.assertEqual(extra_key.error_code, "SCHEMA_VALIDATION_ERROR")

        # Strict type check: string "true" rejected for StrictBool, out-of-range limit=99 rejected
        bad_limit = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c5",
                name="list_project_issues",
                arguments={"project_key": "L3AI", "limit": 99},
            )
        )
        self.assertTrue(bad_limit.is_error)
        self.assertFalse(bad_limit.handler_executed)
        self.assertEqual(bad_limit.error_code, "SCHEMA_VALIDATION_ERROR")

    def test_missing_issue_returns_structured_domain_is_error(self) -> None:
        res = self.host.execute_proposed_call(
            ToolCallProposal(
                call_id="c6",
                name="get_issue_status",
                arguments={"issue_key": "L3AI-9999"},
            )
        )
        self.assertTrue(res.is_error)
        self.assertTrue(res.host_validation_passed)
        self.assertTrue(res.handler_executed)
        self.assertEqual(res.error_code, "ISSUE_NOT_FOUND")
        payload = res.to_model_payload()
        self.assertTrue(payload["is_error"])
        self.assertIn("how_to_fix", payload)

    def test_agent_loop_infinite_loop_guard_caps_tool_rounds(self) -> None:
        def endless_bad_calls(_contents: list[dict[str, Any]]) -> dict[str, Any]:
            return {
                "role": "model",
                "parts": [{"functionCall": {"name": "get_issue_status", "args": {"issue_key": "bad"}}}],
            }

        client = LLMClient(provider="mock")
        out = run_tool_agent_loop(
            client=client,
            host=self.host,
            user_prompt="Loop forever",
            max_rounds=MAX_TOOL_ROUNDS,
            mock_turn_fn=endless_bad_calls,
        )
        self.assertFalse(out["completed"])
        self.assertEqual(out["rounds_used"], MAX_TOOL_ROUNDS)
        self.assertEqual(len(out["tool_steps"]), MAX_TOOL_ROUNDS)


if __name__ == "__main__":
    unittest.main()
