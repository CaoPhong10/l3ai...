"""Unit & Integration tests for T03 MCP Permissions & Trace Secret Redaction."""

from __future__ import annotations

import json
import unittest

from src.core.llm_client import LLMClient
from src.t02_mcp_architecture.client import MCPProtocolError
from src.t03_mcp_permissions.policy_host import AuthenticatedHTTPMCPClient, PermissionedMCPHost
from src.t03_mcp_permissions.redactor import assert_no_token_leaked, redact_for_trace
from src.t03_mcp_permissions.scoped_server import AuthenticatedHTTPMCPServer


class TestT03MCPPermissions(unittest.TestCase):
    def test_host_allow_ask_deny_and_default_deny_enforcement(self) -> None:
        ro_tok = "mcp_ro_test_secret_998877"
        server = AuthenticatedHTTPMCPServer(
            token_scopes={ro_tok: frozenset({"issues:read"})},
            host="127.0.0.1",
            port=0,
        )
        url = server.start_in_background()
        try:
            with AuthenticatedHTTPMCPClient(endpoint_url=url, bearer_token=ro_tok) as mcp_client:
                host = PermissionedMCPHost(
                    llm_client=LLMClient(provider="mock"),
                    mcp_client=mcp_client,
                    approval_callback=lambda _t, _a: False,
                    explicit_secrets=(ro_tok,),
                )

                # 1. `allow` rule succeeds
                ok = host.execute_with_policy("get_issue_status", {"issue_key": "L3AI-104"})
                self.assertFalse(ok["is_error"])
                self.assertEqual(ok["result"]["status"], "IN_PROGRESS")

                # 2. `deny` rule blocks at Host without forwarding to Server
                pre_server_events = len(server.processor.server_audit_log)
                denied = host.execute_with_policy("delete_issue", {"issue_key": "L3AI-104"})
                self.assertTrue(denied["is_error"])
                self.assertEqual(denied["result"]["error_code"], "HOST_POLICY_DENIED")
                self.assertFalse(denied["result"]["forwarded_to_server"])
                self.assertEqual(len(server.processor.server_audit_log), pre_server_events)

                # 3. Unlisted tool hits `default_policy="deny"`
                unlisted = host.execute_with_policy("drop_entire_tracker", {})
                self.assertTrue(unlisted["is_error"])
                self.assertEqual(unlisted["result"]["error_code"], "HOST_POLICY_DENIED")

                # 4. `ask` rule declined by user callback
                declined = host.execute_with_policy(
                    "add_issue_comment", {"issue_key": "L3AI-104", "comment_text": "Hello"}
                )
                self.assertTrue(declined["is_error"])
                self.assertEqual(declined["result"]["error_code"], "HOST_USER_DECLINED")
        finally:
            server.shutdown()

    def test_readonly_server_connector_rejects_delete_and_comment_even_if_host_forwards(self) -> None:
        ro_tok = "mcp_ro_test_secret_112233"
        comment_tok = "mcp_rw_comment_only_445566"
        server = AuthenticatedHTTPMCPServer(
            token_scopes={
                ro_tok: frozenset({"issues:read"}),
                comment_tok: frozenset({"issues:read", "issues:comment"}),
            },
            host="127.0.0.1",
            port=0,
        )
        url = server.start_in_background()
        try:
            # Read-only connector forwarded a delete_issue -> Server rejects, DB intact!
            with AuthenticatedHTTPMCPClient(endpoint_url=url, bearer_token=ro_tok) as ro_client:
                host_bypass = PermissionedMCPHost(
                    llm_client=LLMClient(provider="mock"),
                    mcp_client=ro_client,
                    policy_overrides={"delete_issue": "allow", "add_issue_comment": "allow"},
                    explicit_secrets=(ro_tok,),
                )
                del_res = host_bypass.execute_with_policy("delete_issue", {"issue_key": "L3AI-101"})
                self.assertTrue(del_res["is_error"])
                self.assertEqual(del_res["result"]["error_code"], "SERVER_PERMISSION_DENIED")
                self.assertIn("L3AI-101", server.processor.issues_store)

            # Scoped `issues:comment` token can add comment, STILL cannot delete!
            with AuthenticatedHTTPMCPClient(endpoint_url=url, bearer_token=comment_tok) as c_client:
                c_host = PermissionedMCPHost(
                    llm_client=LLMClient(provider="mock"),
                    mcp_client=c_client,
                    policy_overrides={"delete_issue": "allow"},
                    approval_callback=lambda _t, _a: True,
                    explicit_secrets=(comment_tok,),
                )
                c_ok = c_host.execute_with_policy(
                    "add_issue_comment", {"issue_key": "L3AI-104", "comment_text": "Scoped comment"}
                )
                self.assertFalse(c_ok["is_error"])

                c_del = c_host.execute_with_policy("delete_issue", {"issue_key": "L3AI-104"})
                self.assertTrue(c_del["is_error"])
                self.assertEqual(c_del["result"]["error_code"], "SERVER_PERMISSION_DENIED")

            # Invalid token rejected with HTTP 401
            with self.assertRaises(MCPProtocolError):
                with AuthenticatedHTTPMCPClient(endpoint_url=url, bearer_token="invalid_bad_tok"):
                    pass
        finally:
            server.shutdown()

    def test_zero_token_leakage_in_wire_trace_and_redactor(self) -> None:
        raw_secret = "mcp_ro_live_supersecret987654321"
        server = AuthenticatedHTTPMCPServer(
            token_scopes={raw_secret: frozenset({"issues:read"})},
            host="127.0.0.1",
            port=0,
        )
        url = server.start_in_background()
        try:
            with AuthenticatedHTTPMCPClient(endpoint_url=url, bearer_token=raw_secret) as client:
                client.list_tools()
                wire_dump = json.dumps(
                    [
                        {"payload": w.payload, "metadata": w.metadata}
                        for w in client.wire_log
                    ]
                )
                assert_no_token_leaked(wire_dump, (raw_secret,))
                self.assertIn("Bearer [REDACTED]", wire_dump)
        finally:
            server.shutdown()

        # Verify detector catches intentional leaks
        with self.assertRaises(AssertionError):
            assert_no_token_leaked(f" leaked {raw_secret} here ", (raw_secret,))

        scrubbed = redact_for_trace(
            {"Authorization": f"Bearer {raw_secret}", "note": f"tok={raw_secret}"},
            explicit_secrets=(raw_secret,),
        )
        self.assertEqual(scrubbed["Authorization"], "Bearer [REDACTED]")
        self.assertNotIn(raw_secret, scrubbed["note"])


if __name__ == "__main__":
    unittest.main()
