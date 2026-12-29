"""MCP Host Application — Orchestrates LLM (Gemini) <-> MCPClient <-> MCPServer.

Architectural role of MCP Host:
- The user-facing AI application (e.g., Antigravity IDE, Claude Desktop, or this CLI).
- Owns the LLM connection (`LLMClient`), security boundaries, and context assembly.
- Discovers tools/resources/prompts from connected `MCPClient` session(s), converts
  MCP `inputSchema` into Gemini `functionDeclarations`, routes model-proposed tool
  calls over MCP (`tools/call`), and feeds results back to the model.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from src.core.llm_client import LLMClient
from src.t01_tool_schemas.run_t01 import _call_gemini_with_tools
from src.t01_tool_schemas.tools import _clean_property_for_gemini
from src.t02_mcp_architecture.client import BaseMCPClient

MAX_MCP_TOOL_ROUNDS = 4

HOST_SYSTEM_PROMPT = """You are an engineering assistant operating inside an MCP Host application connected to `l3ai-issue-search-mcp`.
Rules:
1. Always query the MCP server tools (`search_issues` or `get_issue_status`) rather than guessing issue fields.
2. When MCP resources (such as SLA policies or project summaries) are attached in `<attached_mcp_resources>`, combine them with live tool findings.
3. If an MCP tool result has `"isError": true`, follow `how_to_fix` to correct arguments or report the missing issue accurately.
4. Reply concisely in Vietnamese when asked in Vietnamese."""

MockTurnFn = Callable[[list[dict[str, Any]]], dict[str, Any]]


def mcp_tool_to_gemini_declaration(mcp_tool: dict[str, Any]) -> dict[str, Any]:
    """Translate an MCP `tools/list` descriptor into a Gemini `functionDeclaration`."""
    schema = mcp_tool.get("inputSchema") or {}
    props = {
        k: _clean_property_for_gemini(v)
        for k, v in (schema.get("properties") or {}).items()
    }
    return {
        "name": mcp_tool["name"],
        "description": mcp_tool.get("description", ""),
        "parameters": {
            "type": "OBJECT",
            "properties": props,
            "required": schema.get("required", []),
        },
    }


def unpack_mcp_tool_result(mcp_result: dict[str, Any]) -> dict[str, Any]:
    """Convert MCP `CallToolResult` (`content`, `isError`) into a structured dict for LLM feedback."""
    is_err = bool(mcp_result.get("isError", False))
    texts = [
        block.get("text", "")
        for block in (mcp_result.get("content") or [])
        if block.get("type") == "text"
    ]
    joined = "\n".join(texts).strip()
    try:
        parsed_body = json.loads(joined)
    except json.JSONDecodeError:
        parsed_body = {"raw_text": joined}

    return {
        "is_error": is_err,
        "result": parsed_body,
    }


class MCPHostApp:
    """Host runtime bridging `LLMClient` and an initialized `BaseMCPClient`."""

    def __init__(self, llm_client: LLMClient, mcp_client: BaseMCPClient) -> None:
        self.llm = llm_client
        self.mcp = mcp_client

    def run_query(
        self,
        *,
        user_prompt: str,
        attach_resource_uris: list[str] | None = None,
        max_rounds: int = MAX_MCP_TOOL_ROUNDS,
        mock_turn_fn: MockTurnFn | None = None,
    ) -> dict[str, Any]:
        mcp_tools = self.mcp.list_tools()
        declarations = [mcp_tool_to_gemini_declaration(t) for t in mcp_tools]

        attached_resources: list[dict[str, str]] = []
        resource_context_blocks: list[str] = []
        for uri in attach_resource_uris or []:
            contents = self.mcp.read_resource(uri)
            for item in contents:
                attached_resources.append({"uri": item["uri"], "mimeType": item.get("mimeType", "")})
                resource_context_blocks.append(
                    f"<resource uri='{item['uri']}'>\n{item.get('text', '').strip()}\n</resource>"
                )

        effective_user_text = user_prompt
        if resource_context_blocks:
            joined_res = "\n\n".join(resource_context_blocks)
            effective_user_text = (
                f"<attached_mcp_resources>\n{joined_res}\n</attached_mcp_resources>\n\n"
                f"<user_request>\n{user_prompt}\n</user_request>"
            )

        contents: list[dict[str, Any]] = [
            {"role": "user", "parts": [{"text": effective_user_text}]}
        ]
        tool_steps: list[dict[str, Any]] = []

        for round_idx in range(1, max_rounds + 1):
            if self.llm.provider == "mock":
                if mock_turn_fn is None:
                    raise ValueError("Mock mode requires mock_turn_fn.")
                model_content = mock_turn_fn(contents)
            else:
                model_content = _call_gemini_with_tools(
                    client=self.llm,
                    system_prompt=HOST_SYSTEM_PROMPT,
                    contents=contents,
                    declarations=declarations,
                )

            contents.append(model_content)
            parts = model_content.get("parts") or []
            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]

            if not fn_calls:
                final_text = "".join(
                    p.get("text", "") for p in parts if not p.get("thought")
                ).strip()
                return {
                    "completed": True,
                    "transport": self.mcp.transport_name,
                    "server_info": self.mcp.server_info,
                    "attached_resources": attached_resources,
                    "rounds_used": round_idx,
                    "tool_steps": tool_steps,
                    "final_answer": final_text,
                }

            resp_parts: list[dict[str, Any]] = []
            for fc in fn_calls:
                tool_name = str(fc.get("name", ""))
                tool_args = fc.get("args") or {}
                raw_mcp_res = self.mcp.call_tool(tool_name, tool_args)
                unpacked = unpack_mcp_tool_result(raw_mcp_res)

                tool_steps.append(
                    {
                        "round": round_idx,
                        "tool_name": tool_name,
                        "arguments": tool_args,
                        "mcp_is_error": unpacked["is_error"],
                        "mcp_response": unpacked["result"],
                    }
                )
                resp_parts.append(
                    {
                        "functionResponse": {
                            "name": tool_name,
                            "response": unpacked,
                        }
                    }
                )
            contents.append({"role": "user", "parts": resp_parts})

        return {
            "completed": False,
            "transport": self.mcp.transport_name,
            "server_info": self.mcp.server_info,
            "attached_resources": attached_resources,
            "rounds_used": max_rounds,
            "tool_steps": tool_steps,
            "final_answer": "",
            "error": f"Stopped after {max_rounds} MCP tool rounds.",
        }
