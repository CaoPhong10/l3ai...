"""Tool definitions, strict Pydantic v2 input schemas, and in-memory Issue Tracker DB for T01.

Design principles (Tool & MCP — T01):
1. Clear, unambiguous tool descriptions stating: what the tool does, when to call it,
   when NOT to call it, exact argument format requirements, and side-effect profile (read-only).
2. Strict input contracts (`extra="forbid"`, `StrictStr` / `StrictBool` / `StrictInt`,
   explicit regex patterns, Literal enums, numeric bounds) exported as both:
   - MCP-compatible `inputSchema` (full JSON Schema), and
   - Gemini `functionDeclarations` schema.
3. Actionable field validation hints so Host errors guide the model to self-correct.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

ISSUE_KEY_REGEX = r"^[A-Z][A-Z0-9]{1,9}-\d{1,5}$"
PROJECT_KEY_REGEX = r"^[A-Z][A-Z0-9]{1,9}$"

IssueStatus = Literal["OPEN", "IN_PROGRESS", "BLOCKED", "DONE"]


# ---------------------------------------------------------------------------
# Deterministic In-Memory Issue Tracker Store (Read-Only Backend)
# ---------------------------------------------------------------------------
ISSUE_DATABASE: dict[str, dict[str, Any]] = {
    "L3AI-101": {
        "issue_key": "L3AI-101",
        "project_key": "L3AI",
        "title": "Standardize XML prompt boundaries across extraction pipelines",
        "status": "DONE",
        "priority": "P1",
        "assignee": "minh.tran",
        "sprint": "Sprint-2026-W51",
        "updated_at": "2026-12-26T16:20:00Z",
        "comments": [
            {"author": "hieu.le", "text": "Merged after verifying >=90% schema validity gate."}
        ],
    },
    "L3AI-102": {
        "issue_key": "L3AI-102",
        "project_key": "L3AI",
        "title": "Provision staging Redis cluster for webhook rate limiter",
        "status": "BLOCKED",
        "priority": "P0",
        "assignee": "linh.nguyen",
        "sprint": "Sprint-2026-W52",
        "blocker_reason": "Waiting on VPC peering firewall rule CHG-4910 from Infra Security.",
        "updated_at": "2026-12-28T09:15:00Z",
        "comments": [
            {"author": "linh.nguyen", "text": "Submitted CHG-4910; blocked until port 6379 TLS opens."}
        ],
    },
    "L3AI-104": {
        "issue_key": "L3AI-104",
        "project_key": "L3AI",
        "title": "Add host-side JSON Schema validation and is_error feedback to MCP tool runner",
        "status": "IN_PROGRESS",
        "priority": "P1",
        "assignee": "phong.cao",
        "sprint": "Sprint-2026-W52",
        "updated_at": "2026-12-29T13:40:00Z",
        "comments": [
            {"author": "hieu.le", "text": "Ensure invalid issue keys return is_error=true with format hint."},
            {"author": "phong.cao", "text": "Implemented Pydantic extra='forbid' gatekeeper and unit tests."},
        ],
    },
    "L3AI-105": {
        "issue_key": "L3AI-105",
        "project_key": "L3AI",
        "title": "Audit JMeter checkout_plan.jmx ramp-up settings before Q1 load test",
        "status": "OPEN",
        "priority": "P2",
        "assignee": "anh.vo",
        "sprint": "Sprint-2027-W01",
        "updated_at": "2026-12-29T10:05:00Z",
        "comments": [],
    },
}


# ---------------------------------------------------------------------------
# Strict Input Schemas (Pydantic v2)
# ---------------------------------------------------------------------------
class GetIssueStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: StrictStr = Field(
        ...,
        pattern=ISSUE_KEY_REGEX,
        description=(
            "Exact issue identifier in UPPERCASE 'PROJECT-NUMBER' format matching "
            "^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (for example: 'L3AI-104')."
        ),
    )
    include_comments: StrictBool = Field(
        default=False,
        description="Set true to include recent review/discussion comments on the issue; false by default.",
    )


class ListProjectIssuesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_key: StrictStr = Field(
        ...,
        pattern=PROJECT_KEY_REGEX,
        description="Uppercase project prefix matching ^[A-Z][A-Z0-9]{1,9}$ (for example: 'L3AI').",
    )
    status: IssueStatus | None = Field(
        default=None,
        description="Optional status filter: one of 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
    )
    limit: StrictInt = Field(
        default=10,
        ge=1,
        le=20,
        description="Maximum number of matching issues to return (integer between 1 and 20).",
    )


# ---------------------------------------------------------------------------
# Domain Exceptions (Converted by Host into structured `is_error=True` results)
# ---------------------------------------------------------------------------
class ToolDomainError(Exception):
    """Raised by a tool handler for recoverable domain errors (e.g., not found)."""

    def __init__(self, error_code: str, message: str, remediation: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation


# ---------------------------------------------------------------------------
# Read-Only Tool Handlers (Only invoked AFTER Host schema validation succeeds)
# ---------------------------------------------------------------------------
def _handle_get_issue_status(args: GetIssueStatusInput) -> dict[str, Any]:
    record = ISSUE_DATABASE.get(args.issue_key)
    if record is None:
        known_projects = sorted({v["project_key"] for v in ISSUE_DATABASE.values()})
        raise ToolDomainError(
            error_code="ISSUE_NOT_FOUND",
            message=f"Issue '{args.issue_key}' was not found in the issue tracker.",
            remediation=(
                f"Verify the issue number with the user or call 'list_project_issues' for "
                f"known project(s) {known_projects} instead of guessing statuses."
            ),
        )

    payload = {k: v for k, v in record.items() if k != "comments"}
    if args.include_comments:
        payload["comments"] = list(record["comments"])
    else:
        payload["comment_count"] = len(record["comments"])
    return payload


def _handle_list_project_issues(args: ListProjectIssuesInput) -> dict[str, Any]:
    project_matches = [
        rec for rec in ISSUE_DATABASE.values() if rec["project_key"] == args.project_key
    ]
    if not project_matches:
        known_projects = sorted({v["project_key"] for v in ISSUE_DATABASE.values()})
        raise ToolDomainError(
            error_code="PROJECT_NOT_FOUND",
            message=f"Project '{args.project_key}' does not exist.",
            remediation=f"Use a valid uppercase project_key from {known_projects}.",
        )

    filtered = [
        {
            "issue_key": r["issue_key"],
            "title": r["title"],
            "status": r["status"],
            "priority": r["priority"],
            "assignee": r["assignee"],
        }
        for r in project_matches
        if args.status is None or r["status"] == args.status
    ]
    sliced = filtered[: args.limit]
    return {
        "project_key": args.project_key,
        "status_filter": args.status,
        "returned_count": len(sliced),
        "issues": sliced,
    }


# ---------------------------------------------------------------------------
# Tool Specification & Schema Export Helpers
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], dict[str, Any]]
    remediation_hint: str
    read_only: bool = True

    def to_mcp_tool_schema(self) -> dict[str, Any]:
        """Export standard MCP Tool descriptor (`name`, `description`, `inputSchema`)."""
        return {
            "name": self.name,
            "description": self.description,
            "annotations": {"readOnlyHint": self.read_only},
            "inputSchema": self.input_model.model_json_schema(),
        }

    def to_gemini_function_declaration(self) -> dict[str, Any]:
        """Export clean OpenAPI subset schema for Gemini `functionDeclarations`."""
        raw = self.input_model.model_json_schema()
        clean_props: dict[str, Any] = {}
        for prop_name, prop_schema in raw.get("properties", {}).items():
            clean_props[prop_name] = _clean_property_for_gemini(prop_schema)

        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "OBJECT",
                "properties": clean_props,
                "required": raw.get("required", []),
            },
        }


def _clean_property_for_gemini(prop: dict[str, Any]) -> dict[str, Any]:
    """Convert Pydantic v2 property JSON schema (including nullable anyOf) into Gemini OpenAPI format."""
    desc = prop.get("description", "")
    if "anyOf" in prop:
        non_null = [branch for branch in prop["anyOf"] if branch.get("type") != "null"]
        chosen = non_null[0] if non_null else {"type": "string"}
        out = _clean_property_for_gemini(chosen)
        out["nullable"] = True
        if desc:
            out["description"] = desc
        return out

    json_type = str(prop.get("type", "string")).upper()
    out = {"type": json_type}
    if desc:
        out["description"] = desc
    if "enum" in prop:
        out["enum"] = prop["enum"]
    return out


ISSUE_TRACKER_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="get_issue_status",
        description=(
            "Look up the current workflow status, priority, assignee, sprint, and optional comments "
            "for a single issue by its exact key (e.g., 'L3AI-104'). Read-only operation. "
            "Use when the user asks about a specific issue key. Do NOT use when searching across "
            "an entire project without an issue number (use 'list_project_issues' instead)."
        ),
        input_model=GetIssueStatusInput,
        handler=_handle_get_issue_status,
        remediation_hint=(
            "Provide `issue_key` as an UPPERCASE string formatted 'PROJECT-NUMBER' "
            "(matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$, e.g. 'L3AI-104'), optional boolean "
            "`include_comments` (true/false), and no extra fields."
        ),
        read_only=True,
    ),
    ToolSpec(
        name="list_project_issues",
        description=(
            "List issues belonging to a project prefix (e.g., 'L3AI'), optionally filtered by "
            "workflow status ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE') up to `limit` items (1..20). "
            "Read-only operation. Use when browsing project issues or filtering by status."
        ),
        input_model=ListProjectIssuesInput,
        handler=_handle_list_project_issues,
        remediation_hint=(
            "Provide `project_key` in UPPERCASE (e.g. 'L3AI'), optional `status` from "
            "['OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'], and integer `limit` between 1 and 20."
        ),
        read_only=True,
    ),
)
