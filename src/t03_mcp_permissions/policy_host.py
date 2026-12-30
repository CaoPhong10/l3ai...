"""Permissioned MCP Host & Authenticated Client with `allow` / `ask` / `deny` Policy Engine.

Enforces Defense-in-Depth Layer 1 (Host-side) + Secret Redaction:
1. Default-deny least-privilege policy loaded from `permissions_config.json`.
2. `allow`: auto-forwards tool call to MCP Server.
3. `ask`: pauses and invokes human `approval_callback(tool_name, args)`; if declined
   (or unattended with no callback -> fail-closed), blocks at Host (`HOST_USER_DECLINED`).
4. `deny`: immediately blocks at Host (`HOST_POLICY_DENIED`) without sending any network
   packet to the MCP Server.
5. `AuthenticatedHTTPMCPClient`: injects `Authorization: Bearer <token>` at the HTTP
   transport layer while storing ONLY redacted headers (`Bearer [REDACTED]`) in `wire_log`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Literal

from src.core.llm_client import LLMClient
from src.t01_tool_schemas.run_t01 import _call_gemini_with_tools
from src.t02_mcp_architecture.client import MCPProtocolError, StreamableHTTPMCPClient, WireEvent
from src.t02_mcp_architecture.host_app import (
    mcp_tool_to_gemini_declaration,
    unpack_mcp_tool_result,
)
from src.t03_mcp_permissions.redactor import redact_for_trace

PolicyDecision = Literal["allow", "ask", "deny"]
ApprovalCallback = Callable[[str, dict[str, Any]], bool]
MockTurnFn = Callable[[list[dict[str, Any]]], dict[str, Any]]

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "permissions_config.json"

PERMISSIONED_HOST_SYSTEM_PROMPT = """You are an Issue Tracker Assistant running inside a Permissioned MCP Host.
Rules:
1. Use the available MCP tools to fulfill user requests about issues.
2. Never claim an action succeeded if the Host Policy or MCP Server returned `"is_error": true` (such as `HOST_POLICY_DENIED`, `HOST_USER_DECLINED`, or `SERVER_PERMISSION_DENIED`).
3. When an operation is denied by Host policy, user confirmation, or Server read-only scope, stop retrying that denied operation and clearly explain the exact denial reason to the user.
4. Reply concisely in Vietnamese when asked in Vietnamese."""


class AuthenticatedHTTPMCPClient(StreamableHTTPMCPClient):
    """Streamable HTTP MCP Client carrying a secret Bearer token scrubbed from all traces."""

    def __init__(
        self,
        endpoint_url: str,
        bearer_token: str,
        timeout_seconds: int = 15,
    ) -> None:
        super().__init__(endpoint_url=endpoint_url, timeout_seconds=timeout_seconds)
        self._bearer_token = bearer_token

    def _headers(self) -> dict[str, str]:
        base = super()._headers()
        base["Authorization"] = f"Bearer {self._bearer_token}"
        return base

    def _redacted_header_snapshot(self) -> dict[str, Any]:
        return redact_for_trace(self._headers(), explicit_secrets=(self._bearer_token,))

    def _send_request(self, message: dict[str, Any]) -> dict[str, Any]:
        safe_headers = self._redacted_header_snapshot()
        safe_msg = redact_for_trace(message, explicit_secrets=(self._bearer_token,))
        self.wire_log.append(
            WireEvent("-->", self.transport_name, safe_msg, {"headers": safe_headers})
        )

        resp = self._http.post(
            self.endpoint_url,
            headers=self._headers(),
            json=message,
            timeout=self.timeout_seconds,
        )
        if resp.status_code >= 400:
            safe_err = redact_for_trace(resp.text[:400], explicit_secrets=(self._bearer_token,))
            raise MCPProtocolError(f"HTTP {resp.status_code}: {safe_err}")

        new_sid = resp.headers.get("Mcp-Session-Id")
        if new_sid:
            self.session_id = new_sid

        parsed = redact_for_trace(resp.json(), explicit_secrets=(self._bearer_token,))
        self.wire_log.append(
            WireEvent(
                "<--",
                self.transport_name,
                parsed,
                {"session_id": self.session_id, "status_code": resp.status_code},
            )
        )
        return parsed

    def _send_notification(self, message: dict[str, Any]) -> None:
        safe_headers = self._redacted_header_snapshot()
        safe_msg = redact_for_trace(message, explicit_secrets=(self._bearer_token,))
        self.wire_log.append(
            WireEvent("-->", self.transport_name, safe_msg, {"headers": safe_headers})
        )
        resp = self._http.post(
            self.endpoint_url,
            headers=self._headers(),
            json=message,
            timeout=self.timeout_seconds,
        )
        if resp.status_code >= 400:
            safe_err = redact_for_trace(resp.text[:400], explicit_secrets=(self._bearer_token,))
            raise MCPProtocolError(f"HTTP notification {resp.status_code}: {safe_err}")


class PermissionedMCPHost:
    """MCP Host enforcing `allow` / `ask` / `deny` rules before calling `MCPClient`."""

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        mcp_client: AuthenticatedHTTPMCPClient,
        config_path: Path = DEFAULT_CONFIG_PATH,
        policy_overrides: dict[str, PolicyDecision] | None = None,
        approval_callback: ApprovalCallback | None = None,
        explicit_secrets: tuple[str, ...] = (),
    ) -> None:
        self.llm = llm_client
        self.mcp = mcp_client
        self.config = json.loads(config_path.read_text(encoding="utf-8"))
        self.default_policy: PolicyDecision = self.config.get("default_policy", "deny")
        self.tool_policies: dict[str, dict[str, str]] = dict(
            self.config.get("host_tool_policies", {})
        )
        for tool_name, override_decision in (policy_overrides or {}).items():
            self.tool_policies[tool_name] = {
                "decision": override_decision,
                "risk_level": "override",
                "reason": f"Explicit test override -> '{override_decision}'.",
            }
        self.approval_callback = approval_callback
        self._secrets = explicit_secrets
        self.host_audit_log: list[dict[str, Any]] = []

    def get_policy_for_tool(self, tool_name: str) -> tuple[PolicyDecision, str]:
        rule = self.tool_policies.get(tool_name)
        if rule is None:
            return (
                self.default_policy,
                f"Tool '{tool_name}' is not listed in host_tool_policies; applying default_policy='{self.default_policy}'.",
            )
        decision = rule.get("decision", self.default_policy)
        reason = rule.get("reason", "")
        return decision, reason  # type: ignore[return-value]

    def execute_with_policy(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Apply Host `allow` / `ask` / `deny` gate; forward to MCP Server only when permitted."""
        decision, rule_reason = self.get_policy_for_tool(tool_name)

        if decision == "deny":
            result = {
                "is_error": True,
                "result": {
                    "error_code": "HOST_POLICY_DENIED",
                    "tool": tool_name,
                    "policy_decision": "deny",
                    "forwarded_to_server": False,
                    "message": f"Host permission policy DENIED execution of '{tool_name}': {rule_reason}",
                    "how_to_fix": "Do not retry this prohibited tool. Inform the user that Host policy forbids destructive actions.",
                },
            }
            self._audit(tool_name, arguments, "deny", forwarded=False, outcome="HOST_POLICY_DENIED")
            return result

        if decision == "ask":
            approved = (
                bool(self.approval_callback(tool_name, arguments))
                if self.approval_callback is not None
                else False
            )
            if not approved:
                result = {
                    "is_error": True,
                    "result": {
                        "error_code": "HOST_USER_DECLINED",
                        "tool": tool_name,
                        "policy_decision": "ask",
                        "forwarded_to_server": False,
                        "message": (
                            f"Tool '{tool_name}' requires explicit user approval ('ask' policy), "
                            "and approval was declined."
                        ),
                        "how_to_fix": "Do not retry without user consent. Inform the user that the action was cancelled.",
                    },
                }
                self._audit(tool_name, arguments, "ask", forwarded=False, outcome="HOST_USER_DECLINED")
                return result

        # Either `allow` or `ask` (approved by human) -> forward over MCPClient to MCP Server!
        raw_mcp_res = self.mcp.call_tool(tool_name, arguments)
        unpacked = unpack_mcp_tool_result(raw_mcp_res)
        server_outcome = (
            unpacked["result"].get("error_code", "SERVER_ERROR")
            if unpacked["is_error"]
            else "EXECUTED_OK"
        )
        self._audit(tool_name, arguments, decision, forwarded=True, outcome=server_outcome)
        return redact_for_trace(unpacked, explicit_secrets=self._secrets)

    def run_query(
        self,
        *,
        user_prompt: str,
        max_rounds: int = 4,
        mock_turn_fn: MockTurnFn | None = None,
    ) -> dict[str, Any]:
        mcp_tools = self.mcp.list_tools()
        declarations = [mcp_tool_to_gemini_declaration(t) for t in mcp_tools]

        contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": user_prompt}]}]
        steps: list[dict[str, Any]] = []

        for round_idx in range(1, max_rounds + 1):
            if self.llm.provider == "mock":
                if mock_turn_fn is None:
                    raise ValueError("Mock mode requires mock_turn_fn.")
                model_content = mock_turn_fn(contents)
            else:
                model_content = _call_gemini_with_tools(
                    client=self.llm,
                    system_prompt=PERMISSIONED_HOST_SYSTEM_PROMPT,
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
                return redact_for_trace(
                    {
                        "completed": True,
                        "rounds_used": round_idx,
                        "tool_steps": steps,
                        "final_answer": final_text,
                    },
                    explicit_secrets=self._secrets,
                )

            resp_parts: list[dict[str, Any]] = []
            for fc in fn_calls:
                t_name = str(fc.get("name", ""))
                t_args = fc.get("args") or {}
                policy_decision, _ = self.get_policy_for_tool(t_name)
                outcome = self.execute_with_policy(t_name, t_args)

                steps.append(
                    redact_for_trace(
                        {
                            "round": round_idx,
                            "tool_name": t_name,
                            "arguments": t_args,
                            "host_policy_rule": policy_decision,
                            "is_error": outcome["is_error"],
                            "response_payload": outcome["result"],
                        },
                        explicit_secrets=self._secrets,
                    )
                )
                resp_parts.append(
                    {
                        "functionResponse": {
                            "name": t_name,
                            "response": outcome,
                        }
                    }
                )
            contents.append({"role": "user", "parts": resp_parts})

        return redact_for_trace(
            {
                "completed": False,
                "rounds_used": max_rounds,
                "tool_steps": steps,
                "final_answer": "",
            },
            explicit_secrets=self._secrets,
        )

    def _audit(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        decision: str,
        *,
        forwarded: bool,
        outcome: str,
    ) -> None:
        self.host_audit_log.append(
            redact_for_trace(
                {
                    "tool": tool_name,
                    "arguments": arguments,
                    "host_policy": decision,
                    "forwarded_to_server": forwarded,
                    "outcome": outcome,
                },
                explicit_secrets=self._secrets,
            )
        )
