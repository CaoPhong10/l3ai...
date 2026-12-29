"""Standards-compliant MCP Server (Protocol 2025-03-26) for Issue Search & Triage.

Exposes all three MCP primitives so their architectural roles are concrete:
1. Tools (Model-controlled):
   - `search_issues`: keyword + status/priority/assignee search across issues
   - `get_issue_status`: single-issue detail lookup by exact `PROJECT-NUMBER` key
2. Resources (Application/Host-controlled):
   - `issue://projects/L3AI/summary`: read-only JSON project metrics snapshot
   - `issue://guides/triage-sla`: read-only Markdown SLA policy for P0..P3 issues
3. Prompts (User-controlled):
   - `blocker_standup_digest`: reusable prompt template for daily blocker review

Supports both official MCP transports:
- `--transport stdio`: newline-delimited JSON-RPC 2.0 over stdin/stdout (logs strictly to stderr)
- `--transport http`: Streamable HTTP (`POST /mcp` with `Mcp-Session-Id` session management)
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError

from src.t01_tool_schemas.tools import (
    ISSUE_DATABASE,
    ISSUE_KEY_REGEX,
    GetIssueStatusInput,
    IssueStatus,
)

MCP_PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "l3ai-issue-search-mcp", "version": "1.0.0"}

IssuePriority = Literal["P0", "P1", "P2", "P3"]


class SearchIssuesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: StrictStr | None = Field(
        default=None,
        max_length=120,
        description="Optional case-insensitive keyword matched against issue key, title, blocker reason, or comments (e.g., 'redis', 'schema', 'jmx').",
    )
    status: IssueStatus | None = Field(
        default=None,
        description="Optional workflow status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
    )
    priority: IssuePriority | None = Field(
        default=None,
        description="Optional priority filter: 'P0', 'P1', 'P2', or 'P3'.",
    )
    assignee: StrictStr | None = Field(
        default=None,
        max_length=60,
        description="Optional exact or partial assignee username (e.g., 'phong.cao', 'linh.nguyen').",
    )
    limit: StrictInt = Field(
        default=10,
        ge=1,
        le=20,
        description="Maximum number of matching issues to return (1..20).",
    )


SLA_GUIDE_MARKDOWN = """# L3AI Issue Triage & SLA Policy
- **P0 (Critical / Blocker)**: Acknowledge within 15m; unblock or mitigate within 4h.
- **P1 (High)**: Assign owner within 2h; target resolution within current sprint.
- **P2 (Medium)**: Standard backlog priority; target within 2 sprints.
- **P3 (Low)**: Cosmetic or minor housekeeping.
"""


class IssueSearchMCPServer:
    """Transport-agnostic MCP JSON-RPC 2.0 request processor."""

    def handle_jsonrpc_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request or notification.

        Returns None for JSON-RPC notifications (messages without an `id`).
        """
        method = msg.get("method")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications have no `id` and expect no response frame
        if msg_id is None:
            return None

        try:
            if method == "initialize":
                client_version = params.get("protocolVersion") or MCP_PROTOCOL_VERSION
                negotiated = (
                    client_version
                    if client_version in ("2024-11-05", "2025-03-26")
                    else MCP_PROTOCOL_VERSION
                )
                return self._ok(
                    msg_id,
                    {
                        "protocolVersion": negotiated,
                        "capabilities": {
                            "tools": {"listChanged": False},
                            "resources": {"subscribe": False, "listChanged": False},
                            "prompts": {"listChanged": False},
                        },
                        "serverInfo": SERVER_INFO,
                    },
                )

            if method == "ping":
                return self._ok(msg_id, {})

            if method == "tools/list":
                return self._ok(msg_id, {"tools": self._list_tools()})

            if method == "tools/call":
                return self._ok(msg_id, self._call_tool(params))

            if method == "resources/list":
                return self._ok(msg_id, {"resources": self._list_resources()})

            if method == "resources/read":
                return self._ok(msg_id, self._read_resource(params))

            if method == "prompts/list":
                return self._ok(msg_id, {"prompts": self._list_prompts()})

            if method == "prompts/get":
                return self._ok(msg_id, self._get_prompt(params))

            return self._err(msg_id, -32601, f"Method not found: '{method}'")
        except ValueError as exc:
            return self._err(msg_id, -32602, str(exc))
        except Exception as exc:  # pragma: no cover - defensive server guard
            return self._err(msg_id, -32603, f"Internal MCP server error: {exc}")

    # ------------------------------------------------------------------
    # 1. TOOLS (Model-controlled)
    # ------------------------------------------------------------------
    def _list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "search_issues",
                "description": (
                    "Search issues in the L3AI tracker by keyword query (`query`) and/or filter by "
                    "`status` ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'), `priority` ('P0'..'P3'), "
                    "or `assignee`. Read-only tool."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": SearchIssuesInput.model_json_schema(),
            },
            {
                "name": "get_issue_status",
                "description": (
                    "Fetch full details (status, priority, assignee, sprint, blocker_reason, comments) "
                    f"for a single exact issue key matching {ISSUE_KEY_REGEX} (e.g., 'L3AI-104'). Read-only tool."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": GetIssueStatusInput.model_json_schema(),
            },
        ]

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        raw_args = params.get("arguments") or {}

        if not isinstance(raw_args, dict):
            return self._tool_result(
                {"error": "Tool arguments must be a JSON object."},
                is_error=True,
            )

        if name == "search_issues":
            try:
                parsed = SearchIssuesInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._tool_result(
                    {
                        "error_code": "SCHEMA_VALIDATION_ERROR",
                        "message": self._compact_validation_error(exc),
                        "how_to_fix": (
                            "Pass optional `query` (string), `status` in ['OPEN','IN_PROGRESS','BLOCKED','DONE'], "
                            "`priority` in ['P0','P1','P2','P3'], `assignee` (string), `limit` (int 1..20), "
                            "and no extra keys."
                        ),
                    },
                    is_error=True,
                )
            return self._tool_result(self._exec_search_issues(parsed), is_error=False)

        if name == "get_issue_status":
            try:
                parsed_get = GetIssueStatusInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._tool_result(
                    {
                        "error_code": "SCHEMA_VALIDATION_ERROR",
                        "message": self._compact_validation_error(exc),
                        "how_to_fix": "Format `issue_key` as UPPERCASE 'PROJECT-NUMBER', e.g. 'L3AI-104'.",
                    },
                    is_error=True,
                )
            rec = ISSUE_DATABASE.get(parsed_get.issue_key)
            if rec is None:
                return self._tool_result(
                    {
                        "error_code": "ISSUE_NOT_FOUND",
                        "message": f"Issue '{parsed_get.issue_key}' does not exist.",
                        "how_to_fix": "Use `search_issues` to discover valid issue keys first.",
                    },
                    is_error=True,
                )
            out = {k: v for k, v in rec.items() if k != "comments"}
            if parsed_get.include_comments:
                out["comments"] = list(rec["comments"])
            else:
                out["comment_count"] = len(rec["comments"])
            return self._tool_result(out, is_error=False)

        return self._tool_result(
            {
                "error_code": "UNKNOWN_TOOL",
                "message": f"Unknown tool '{name}'. Available tools: ['search_issues', 'get_issue_status'].",
            },
            is_error=True,
        )

    def _exec_search_issues(self, args: SearchIssuesInput) -> dict[str, Any]:
        q = (args.query or "").strip().lower()
        assignee_q = (args.assignee or "").strip().lower()
        matches: list[dict[str, Any]] = []

        for rec in ISSUE_DATABASE.values():
            if args.status and rec["status"] != args.status:
                continue
            if args.priority and rec["priority"] != args.priority:
                continue
            if assignee_q and assignee_q not in rec["assignee"].lower():
                continue
            if q:
                haystack = " ".join(
                    [
                        rec["issue_key"],
                        rec["title"],
                        rec.get("blocker_reason", ""),
                        " ".join(c["text"] for c in rec.get("comments", [])),
                    ]
                ).lower()
                if q not in haystack:
                    continue

            item: dict[str, Any] = {
                "issue_key": rec["issue_key"],
                "title": rec["title"],
                "status": rec["status"],
                "priority": rec["priority"],
                "assignee": rec["assignee"],
                "sprint": rec["sprint"],
            }
            if "blocker_reason" in rec:
                item["blocker_reason"] = rec["blocker_reason"]
            matches.append(item)

        sliced = matches[: args.limit]
        return {
            "total_matches": len(matches),
            "returned_count": len(sliced),
            "applied_filters": {
                "query": args.query,
                "status": args.status,
                "priority": args.priority,
                "assignee": args.assignee,
            },
            "issues": sliced,
        }

    # ------------------------------------------------------------------
    # 2. RESOURCES (Application / Host-controlled)
    # ------------------------------------------------------------------
    def _list_resources(self) -> list[dict[str, Any]]:
        return [
            {
                "uri": "issue://projects/L3AI/summary",
                "name": "L3AI Project Status Summary",
                "description": "Read-only JSON snapshot of issue counts by status and priority.",
                "mimeType": "application/json",
            },
            {
                "uri": "issue://guides/triage-sla",
                "name": "Issue Triage & SLA Policy",
                "description": "Team response-time and resolution SLA guidelines for P0..P3 issues.",
                "mimeType": "text/markdown",
            },
        ]

    def _read_resource(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if uri == "issue://projects/L3AI/summary":
            by_status: dict[str, int] = {}
            for rec in ISSUE_DATABASE.values():
                by_status[rec["status"]] = by_status.get(rec["status"], 0) + 1
            summary = {
                "project_key": "L3AI",
                "total_issues": len(ISSUE_DATABASE),
                "counts_by_status": by_status,
            }
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(summary, indent=2),
                    }
                ]
            }
        if uri == "issue://guides/triage-sla":
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "text/markdown",
                        "text": SLA_GUIDE_MARKDOWN,
                    }
                ]
            }
        raise ValueError(f"Unknown resource URI: '{uri}'")

    # ------------------------------------------------------------------
    # 3. PROMPTS (User-controlled templates)
    # ------------------------------------------------------------------
    def _list_prompts(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "blocker_standup_digest",
                "description": "Generate a concise daily standup digest of BLOCKED issues with SLA urgency.",
                "arguments": [
                    {
                        "name": "project_key",
                        "description": "Uppercase project key (e.g., 'L3AI').",
                        "required": True,
                    }
                ],
            }
        ]

    def _get_prompt(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        if name != "blocker_standup_digest":
            raise ValueError(f"Unknown prompt template: '{name}'")
        project_key = args.get("project_key", "L3AI")
        return {
            "description": f"Daily blocker digest workflow for project {project_key}",
            "messages": [
                {
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": (
                            f"Hãy dùng tool `search_issues` để tìm toàn bộ issue đang `BLOCKED` trong dự án "
                            f"`{project_key}`, đối chiếu với chính sách SLA và tóm tắt nguyên nhân + người phụ trách "
                            f"cho buổi họp standup."
                        ),
                    },
                }
            ],
        }

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 & MCP Envelope Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _tool_result(payload: dict[str, Any], *, is_error: bool) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": is_error,
        }

    @staticmethod
    def _compact_validation_error(exc: ValidationError) -> str:
        return "; ".join(
            f"field '{'.'.join(str(p) for p in e['loc'])}' (got {e.get('input')!r}): {e['msg']}"
            for e in exc.errors()
        )

    @staticmethod
    def _ok(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _err(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


# ---------------------------------------------------------------------------
# Transport 1: Stdio (Newline-delimited JSON-RPC over stdin/stdout)
# ---------------------------------------------------------------------------
def serve_stdio() -> None:
    """Run MCP server over stdio. Never write non-JSON-RPC logs to stdout."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    server = IssueSearchMCPServer()
    sys.stderr.write("[l3ai-issue-search-mcp] Started on stdio transport.\n")
    sys.stderr.flush()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = IssueSearchMCPServer._err(None, -32700, f"Parse error: {exc}")
            sys.stdout.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = server.handle_jsonrpc_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


# ---------------------------------------------------------------------------
# Transport 2: Streamable HTTP (`POST /mcp` with `Mcp-Session-Id`)
# ---------------------------------------------------------------------------
class StreamableHTTPMCPServer:
    """Embeddable Streamable HTTP MCP Server (for remote/service deployment or tests)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.mcp = IssueSearchMCPServer()
        self.sessions: set[str] = set()
        self._httpd = ThreadingHTTPServer((host, port), self._make_handler())
        self.host, self.port = self._httpd.server_address[0], self._httpd.server_address[1]
        self._thread: threading.Thread | None = None

    @property
    def endpoint_url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        outer = self

        class MCPHTTPHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Silence default stdout/stderr HTTP access spam during automated runs
                return

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/mcp":
                    self._send_json(404, {"error": "Not found. Use POST /mcp"})
                    return

                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8")
                try:
                    msg = json.loads(raw_body)
                except json.JSONDecodeError as exc:
                    self._send_json(
                        400,
                        IssueSearchMCPServer._err(None, -32700, f"Invalid JSON: {exc}"),
                    )
                    return

                session_id = self.headers.get("Mcp-Session-Id")
                if isinstance(msg, dict) and msg.get("method") == "initialize":
                    session_id = str(uuid.uuid4())
                    outer.sessions.add(session_id)
                elif session_id and session_id not in outer.sessions:
                    self._send_json(404, {"error": "Unknown or expired Mcp-Session-Id"})
                    return

                resp = outer.mcp.handle_jsonrpc_message(msg)
                extra_headers = {"Mcp-Session-Id": session_id} if session_id else {}
                if resp is None:
                    # JSON-RPC notification acknowledged with HTTP 202 Accepted
                    self.send_response(202)
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                    self.end_headers()
                    return

                self._send_json(200, resp, extra_headers=extra_headers)

            def do_DELETE(self) -> None:  # noqa: N802
                session_id = self.headers.get("Mcp-Session-Id")
                if session_id:
                    outer.sessions.discard(session_id)
                self.send_response(204)
                self.end_headers()

            def _send_json(
                self,
                status: int,
                payload: dict[str, Any],
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra_headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

        return MCPHTTPHandler

    def start_in_background(self) -> str:
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.endpoint_url

    def serve_forever(self) -> None:
        sys.stderr.write(f"[l3ai-issue-search-mcp] Listening on {self.endpoint_url}\n")
        sys.stderr.flush()
        self._httpd.serve_forever()

    def shutdown(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=3)


def main() -> int:
    parser = argparse.ArgumentParser(description="L3AI Issue Search MCP Server")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if args.transport == "stdio":
        serve_stdio()
    else:
        http_srv = StreamableHTTPMCPServer(host=args.host, port=args.port)
        try:
            http_srv.serve_forever()
        except KeyboardInterrupt:
            http_srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
