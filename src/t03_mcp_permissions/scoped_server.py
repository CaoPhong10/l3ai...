"""Scoped MCP Server enforcing connector-level permissions (Defense-in-Depth Layer 2).

Key security principle (T03):
- Permissions are enforced by the Server and Host, NEVER trusted to the LLM.
- Even if a misconfigured Host forwards a `delete_issue` or `add_issue_comment` call,
  a read-only connector token (`granted_scopes = {"issues:read"}`) is deterministically
  rejected by the Server (`SERVER_PERMISSION_DENIED`) before any state mutation occurs.
"""

from __future__ import annotations

import copy
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

from src.t01_tool_schemas.tools import ISSUE_DATABASE, ISSUE_KEY_REGEX, GetIssueStatusInput
from src.t02_mcp_architecture.server import MCP_PROTOCOL_VERSION, SearchIssuesInput
from src.t03_mcp_permissions.redactor import redact_for_trace

SERVER_INFO = {"name": "l3ai-scoped-issue-mcp", "version": "1.0.0"}

TOOL_REQUIRED_SCOPES: dict[str, str] = {
    "search_issues": "issues:read",
    "get_issue_status": "issues:read",
    "add_issue_comment": "issues:comment",
    "delete_issue": "issues:delete",
}


class AddIssueCommentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: StrictStr = Field(
        ...,
        pattern=ISSUE_KEY_REGEX,
        description="Target issue key in UPPERCASE 'PROJECT-NUMBER' format (e.g., 'L3AI-104').",
    )
    comment_text: StrictStr = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Comment message to append to the issue.",
    )


class DeleteIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: StrictStr = Field(
        ...,
        pattern=ISSUE_KEY_REGEX,
        description="Issue key to permanently delete (e.g., 'L3AI-105'). Destructive action.",
    )
    reason: StrictStr = Field(
        default="Requested by user",
        max_length=200,
        description="Audit reason for deletion.",
    )


class ScopedIssueMCPProcessor:
    """MCP JSON-RPC 2.0 processor with per-token OAuth/connector scope enforcement."""

    def __init__(self, token_scopes: dict[str, frozenset[str]]) -> None:
        self.token_scopes = dict(token_scopes)
        self.issues_store: dict[str, dict[str, Any]] = copy.deepcopy(ISSUE_DATABASE)
        self.server_audit_log: list[dict[str, Any]] = []

    def authenticate_bearer(self, auth_header: str | None) -> frozenset[str] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        raw_token = auth_header[len("Bearer ") :].strip()
        return self.token_scopes.get(raw_token)

    def handle_jsonrpc(
        self,
        msg: dict[str, Any],
        *,
        granted_scopes: frozenset[str],
    ) -> dict[str, Any] | None:
        method = msg.get("method")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        if msg_id is None:
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": SERVER_INFO,
                },
            }

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": self._list_tools()}}

        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": self._call_tool_with_scope_guard(params, granted_scopes),
            }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: '{method}'"},
        }

    def _list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "search_issues",
                "description": "Search issues by keyword, status, priority, or assignee. Read-only.",
                "annotations": {"readOnlyHint": True, "destructiveHint": False},
                "inputSchema": SearchIssuesInput.model_json_schema(),
            },
            {
                "name": "get_issue_status",
                "description": "Fetch full details of a single issue by key (e.g., 'L3AI-104'). Read-only.",
                "annotations": {"readOnlyHint": True, "destructiveHint": False},
                "inputSchema": GetIssueStatusInput.model_json_schema(),
            },
            {
                "name": "add_issue_comment",
                "description": "Append a review comment to an existing issue. Requires 'issues:comment' scope.",
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": AddIssueCommentInput.model_json_schema(),
            },
            {
                "name": "delete_issue",
                "description": "Permanently delete an issue record from the tracker. Destructive; requires 'issues:delete' scope.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": DeleteIssueInput.model_json_schema(),
            },
        ]

    def _call_tool_with_scope_guard(
        self,
        params: dict[str, Any],
        granted_scopes: frozenset[str],
    ) -> dict[str, Any]:
        name = str(params.get("name", ""))
        raw_args = params.get("arguments") or {}

        required_scope = TOOL_REQUIRED_SCOPES.get(name)
        if required_scope is None:
            return self._wrap_result(
                {"error_code": "UNKNOWN_TOOL", "message": f"Unknown tool '{name}'."},
                is_error=True,
            )

        # SERVER-SIDE PERMISSION GATE (Independent of LLM prompt & Host policy!)
        if required_scope not in granted_scopes:
            denial = {
                "error_code": "SERVER_PERMISSION_DENIED",
                "tool": name,
                "required_scope": required_scope,
                "granted_scopes": sorted(granted_scopes),
                "message": (
                    f"Connector lacks required scope '{required_scope}' to execute '{name}'. "
                    f"Active connector scopes: {sorted(granted_scopes)} (read-only)."
                ),
                "how_to_fix": "Do not retry this restricted operation; inform the user that the connector is read-only.",
            }
            self.server_audit_log.append(
                redact_for_trace(
                    {
                        "tool": name,
                        "arguments": raw_args,
                        "verdict": "DENIED_BY_SERVER_SCOPE",
                        "required_scope": required_scope,
                        "granted_scopes": sorted(granted_scopes),
                    }
                )
            )
            return self._wrap_result(denial, is_error=True)

        # Schema validation + execution for authorized scopes
        try:
            if name == "search_issues":
                parsed_s = SearchIssuesInput.model_validate(raw_args)
                q = (parsed_s.query or "").strip().lower()
                matches = [
                    {
                        "issue_key": r["issue_key"],
                        "title": r["title"],
                        "status": r["status"],
                        "priority": r["priority"],
                        "assignee": r["assignee"],
                    }
                    for r in self.issues_store.values()
                    if (not parsed_s.status or r["status"] == parsed_s.status)
                    and (not parsed_s.priority or r["priority"] == parsed_s.priority)
                    and (not q or q in f"{r['issue_key']} {r['title']}".lower())
                ][: parsed_s.limit]
                out: dict[str, Any] = {"returned_count": len(matches), "issues": matches}

            elif name == "get_issue_status":
                parsed_g = GetIssueStatusInput.model_validate(raw_args)
                rec = self.issues_store.get(parsed_g.issue_key)
                if rec is None:
                    return self._wrap_result(
                        {"error_code": "ISSUE_NOT_FOUND", "message": f"'{parsed_g.issue_key}' not found."},
                        is_error=True,
                    )
                out = {k: v for k, v in rec.items() if k != "comments"}
                if parsed_g.include_comments:
                    out["comments"] = list(rec["comments"])

            elif name == "add_issue_comment":
                parsed_c = AddIssueCommentInput.model_validate(raw_args)
                rec = self.issues_store.get(parsed_c.issue_key)
                if rec is None:
                    return self._wrap_result(
                        {"error_code": "ISSUE_NOT_FOUND", "message": f"'{parsed_c.issue_key}' not found."},
                        is_error=True,
                    )
                rec["comments"].append({"author": "mcp-operator", "text": parsed_c.comment_text})
                out = {"issue_key": parsed_c.issue_key, "comment_added": True}

            else:  # delete_issue (only reachable if connector explicitly has `issues:delete`)
                parsed_d = DeleteIssueInput.model_validate(raw_args)
                if parsed_d.issue_key not in self.issues_store:
                    return self._wrap_result(
                        {"error_code": "ISSUE_NOT_FOUND", "message": f"'{parsed_d.issue_key}' not found."},
                        is_error=True,
                    )
                del self.issues_store[parsed_d.issue_key]
                out = {"issue_key": parsed_d.issue_key, "deleted": True}

        except ValidationError as exc:
            return self._wrap_result(
                {"error_code": "SCHEMA_VALIDATION_ERROR", "message": str(exc)},
                is_error=True,
            )

        self.server_audit_log.append(
            redact_for_trace(
                {
                    "tool": name,
                    "arguments": raw_args,
                    "verdict": "ALLOWED_BY_SERVER_SCOPE",
                    "granted_scopes": sorted(granted_scopes),
                }
            )
        )
        return self._wrap_result(out, is_error=False)

    @staticmethod
    def _wrap_result(payload: dict[str, Any], *, is_error: bool) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": is_error,
        }


class AuthenticatedHTTPMCPServer:
    """Streamable HTTP MCP Server requiring `Authorization: Bearer <token>` on `/mcp`."""

    def __init__(
        self,
        token_scopes: dict[str, frozenset[str]],
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self.processor = ScopedIssueMCPProcessor(token_scopes=token_scopes)
        self.sessions: set[str] = set()
        self._httpd = ThreadingHTTPServer((host, port), self._make_handler())
        self.host, self.port = self._httpd.server_address[0], self._httpd.server_address[1]
        self._thread: threading.Thread | None = None

    @property
    def endpoint_url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        outer = self

        class ScopedHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/mcp":
                    self._send_json(404, {"error": "Not found"})
                    return

                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8")

                scopes = outer.processor.authenticate_bearer(self.headers.get("Authorization"))
                if scopes is None:
                    self._send_json(
                        401,
                        {"error": "Unauthorized: missing or invalid connector Bearer token"},
                    )
                    return

                msg = json.loads(raw_body)

                sid = self.headers.get("Mcp-Session-Id")
                if isinstance(msg, dict) and msg.get("method") == "initialize":
                    sid = str(uuid.uuid4())
                    outer.sessions.add(sid)

                resp = outer.processor.handle_jsonrpc(msg, granted_scopes=scopes)
                extra = {"Mcp-Session-Id": sid} if sid else {}
                if resp is None:
                    self.send_response(202)
                    for k, v in extra.items():
                        self.send_header(k, v)
                    self.end_headers()
                    return
                self._send_json(200, resp, extra)

            def do_DELETE(self) -> None:  # noqa: N802
                sid = self.headers.get("Mcp-Session-Id")
                if sid:
                    outer.sessions.discard(sid)
                self.send_response(204)
                self.end_headers()

            def _send_json(
                self,
                status: int,
                payload: dict[str, Any],
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in (extra_headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

        return ScopedHandler

    def start_in_background(self) -> str:
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.endpoint_url

    def shutdown(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=3)
