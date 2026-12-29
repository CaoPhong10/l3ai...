"""Unit & Integration tests for T02 MCP Architecture (`stdio` & `Streamable HTTP`)."""

from __future__ import annotations

import json
import unittest

from src.t02_mcp_architecture.client import MCPProtocolError, StdioMCPClient, StreamableHTTPMCPClient
from src.t02_mcp_architecture.server import StreamableHTTPMCPServer


class TestT02MCPArchitecture(unittest.TestCase):
    def test_stdio_transport_all_three_primitives_and_error_handling(self) -> None:
        with StdioMCPClient() as client:
            self.assertEqual(client.server_info["name"], "l3ai-issue-search-mcp")
            self.assertIn("tools", client.server_capabilities)
            self.assertIn("resources", client.server_capabilities)
            self.assertIn("prompts", client.server_capabilities)

            # 1. Tools
            tools = client.list_tools()
            self.assertEqual({t["name"] for t in tools}, {"search_issues", "get_issue_status"})

            res = client.call_tool("search_issues", {"query": "redis"})
            self.assertFalse(res["isError"])
            payload = json.loads(res["content"][0]["text"])
            self.assertEqual(payload["total_matches"], 1)
            self.assertEqual(payload["issues"][0]["issue_key"], "L3AI-102")

            # Invalid schema -> MCP CallToolResult isError=True (does not crash server!)
            bad = client.call_tool("search_issues", {"limit": 999})
            self.assertTrue(bad["isError"])
            err_body = json.loads(bad["content"][0]["text"])
            self.assertEqual(err_body["error_code"], "SCHEMA_VALIDATION_ERROR")

            # 2. Resources
            resources = client.list_resources()
            self.assertEqual(len(resources), 2)
            sla_contents = client.read_resource("issue://guides/triage-sla")
            self.assertIn("P0", sla_contents[0]["text"])

            # 3. Prompts
            prompts = client.list_prompts()
            self.assertEqual(prompts[0]["name"], "blocker_standup_digest")
            rendered = client.get_prompt("blocker_standup_digest", {"project_key": "L3AI"})
            self.assertIn("BLOCKED", rendered["messages"][0]["content"]["text"])

            # Unknown JSON-RPC resource URI raises protocol error cleanly
            with self.assertRaises(MCPProtocolError):
                client.read_resource("issue://unknown/path")

    def test_streamable_http_transport_parity_and_session_id(self) -> None:
        server = StreamableHTTPMCPServer(host="127.0.0.1", port=0)
        url = server.start_in_background()
        try:
            with StreamableHTTPMCPClient(endpoint_url=url) as client:
                self.assertIsNotNone(client.session_id)
                res = client.call_tool(
                    "search_issues", {"status": "IN_PROGRESS", "assignee": "phong.cao"}
                )
                self.assertFalse(res["isError"])
                data = json.loads(res["content"][0]["text"])
                self.assertEqual(data["total_matches"], 1)
                self.assertEqual(data["issues"][0]["issue_key"], "L3AI-104")
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
