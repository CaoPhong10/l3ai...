"""Agent-Shaped Issue Tracker Toolset (AG 04 & PE 11 Compliance).

Demonstrates all 4 tool-shaping pillars:
1. **One tool per user intent** (no vague mega-tools):
   - `get_issue_status`: single-issue detail lookup by exact key (`L3AI-104`)
   - `search_issues`: discovery/filtering across issues with cursor pagination
   - `add_issue_comment`: append comment (idempotent write)
   - `delete_issue`: remove issue (idempotent destructive write)
2. **Paginated & truncated outputs with human-readable identifiers**:
   - `search_issues` supports `page_size` (1..10) + offset `cursor`, returning
     `total_matches`, `returned_count`, `has_more`, `next_cursor`, `truncated`.
   - `get_issue_status` clips long comments at `max_comment_chars` (default 160)
     and sets `truncated: true` when clipped.
3. **Mandatory `idempotency_key` on every write tool**:
   - Deduplicates exact retries (`idempotent_replay: true`, zero duplicate writes).
   - Rejects reusing the same key with different arguments (`IDEMPOTENCY_KEY_CONFLICT`).
4. **Task-scoped tool filtering (`select_tools_for_task`)**:
   - Exposes ONLY the tools needed for each task profile so context stays focused
     and unnecessary mutating tools are never advertised to the model.
"""

from __future__ import annotations

import copy
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError

from src.t01_tool_schemas.tools import ISSUE_DATABASE, ISSUE_KEY_REGEX, IssueStatus
from src.t04_tool_engineering.tool_protocol import CanonicalToolCall, CanonicalToolResult

IDEMPOTENCY_KEY_REGEX = r"^[A-Za-z0-9_\-:]{8,64}$"
IssuePriority = Literal["P0", "P1", "P2", "P3"]

LONG_COMMENT_SAMPLE = (
    "Completed thorough load-test profiling on the webhook dispatcher under 500 RPS sustained traffic. "
    "Observed p99 latency rising from 180ms to 1420ms whenever batch retries overlapped with catalog sync "
    "jobs, primarily caused by connection pool saturation and missing exponential jitter on retry timers. "
    "Recommended mitigation: raise max pool size from 20 to 60 and enable full-jitter backoff before Q1 launch."
)


def _build_initial_store() -> dict[str, dict[str, Any]]:
    store = copy.deepcopy(ISSUE_DATABASE)
    store["L3AI-106"] = {
        "issue_key": "L3AI-106",
        "project_key": "L3AI",
        "title": "Tune webhook dispatcher connection pool and retry jitter",
        "status": "IN_PROGRESS",
        "priority": "P1",
        "assignee": "phong.cao",
        "sprint": "Sprint-2026-W52",
        "updated_at": "2026-12-30T08:10:00Z",
        "comments": [
            {"author": "minh.tran", "text": LONG_COMMENT_SAMPLE},
        ],
    }
    store["L3AI-107"] = {
        "issue_key": "L3AI-107",
        "project_key": "L3AI",
        "title": "Add cursor pagination telemetry to issue search API",
        "status": "OPEN",
        "priority": "P0",
        "assignee": "linh.nguyen",
        "sprint": "Sprint-2027-W01",
        "updated_at": "2026-12-30T09:00:00Z",
        "comments": [
            {"author": "hieu.le", "text": "Track page_size distribution and has_more hit rate."}
        ],
    }
    return store


class ShapedGetIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: StrictStr = Field(
        ...,
        pattern=ISSUE_KEY_REGEX,
        description="Exact issue key in UPPERCASE 'PROJECT-NUMBER' format (e.g., 'L3AI-104').",
    )
    include_comments: StrictBool = Field(
        default=False,
        description="Set true to include comments on the issue; false by default.",
    )
    max_comment_chars: StrictInt = Field(
        default=160,
        ge=40,
        le=1000,
        description="Maximum characters returned per comment before truncation (40..1000).",
    )


class ShapedSearchIssuesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: StrictStr | None = Field(
        default=None,
        max_length=120,
        description="Optional case-insensitive keyword matched against title, blocker reason, or comments.",
    )
    status: IssueStatus | None = Field(
        default=None,
        description="Optional status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
    )
    priority: IssuePriority | None = Field(
        default=None,
        description="Optional priority filter: 'P0', 'P1', 'P2', or 'P3'.",
    )
    assignee: StrictStr | None = Field(
        default=None,
        max_length=60,
        description="Optional assignee username filter (e.g., 'phong.cao').",
    )
    page_size: StrictInt = Field(
        default=2,
        ge=1,
        le=10,
        description="Number of issues per page (integer 1..10, default 2).",
    )
    cursor: StrictStr | None = Field(
        default=None,
        pattern=r"^\d+$",
        description="Opaque numeric pagination cursor from a previous `next_cursor` response (default start='0').",
    )


class IdempotentAddCommentInput(BaseModel):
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
        description="Comment body to append to the issue.",
    )
    idempotency_key: StrictStr = Field(
        ...,
        pattern=IDEMPOTENCY_KEY_REGEX,
        description=(
            "Required unique client-generated key (8..64 chars matching ^[A-Za-z0-9_\\-:]{8,64}$) "
            "so retrying the same request never creates duplicate comments."
        ),
    )


class IdempotentDeleteIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: StrictStr = Field(
        ...,
        pattern=ISSUE_KEY_REGEX,
        description="Exact issue key to permanently remove (e.g., 'L3AI-105'). Destructive operation.",
    )
    reason: StrictStr = Field(
        default="Requested by administrator",
        min_length=3,
        max_length=200,
        description="Audit reason for deletion.",
    )
    idempotency_key: StrictStr = Field(
        ...,
        pattern=IDEMPOTENCY_KEY_REGEX,
        description=(
            "Required unique client-generated key (8..64 chars matching ^[A-Za-z0-9_\\-:]{8,64}$) "
            "so retrying a delete returns the cached receipt instead of failing."
        ),
    )


TASK_TOOL_PROFILES: dict[str, tuple[str, ...]] = {
    "read_only_triage": ("get_issue_status", "search_issues"),
    "issue_collaboration": ("get_issue_status", "search_issues", "add_issue_comment"),
    "admin_maintenance": (
        "get_issue_status",
        "search_issues",
        "add_issue_comment",
        "delete_issue",
    ),
}


def _all_tool_descriptors() -> dict[str, dict[str, Any]]:
    return {
        "get_issue_status": {
            "name": "get_issue_status",
            "description": (
                "Look up the status, priority, assignee, sprint, and optional truncated comments for ONE "
                "specific issue identified by exact key (e.g., 'L3AI-104'). Read-only. "
                "Use ONLY when the user names a specific issue key like 'L3AI-104'. "
                "Do NOT use to list/filter/search multiple issues (use 'search_issues'). "
                "Do NOT use for conceptual questions."
            ),
            "annotations": {"readOnlyHint": True, "destructiveHint": False},
            "inputSchema": ShapedGetIssueInput.model_json_schema(),
        },
        "search_issues": {
            "name": "search_issues",
            "description": (
                "Search, filter, or list issues by keyword (`query`), `status`, `priority`, or `assignee`, "
                "returning paginated results (`cursor`, `page_size`, `has_more`, `next_cursor`). Read-only. "
                "Use when the user asks to find or list issues matching criteria without naming a single exact key. "
                "Do NOT use to inspect one named issue key (use 'get_issue_status') or for conceptual questions."
            ),
            "annotations": {"readOnlyHint": True, "destructiveHint": False},
            "inputSchema": ShapedSearchIssuesInput.model_json_schema(),
        },
        "add_issue_comment": {
            "name": "add_issue_comment",
            "description": (
                "Append a new comment/note onto a specific existing issue (`issue_key`, `comment_text`, "
                "and unique `idempotency_key`). State-mutating write tool. "
                "Use ONLY when the user explicitly asks to add, post, or record a comment on an issue. "
                "Do NOT use for read-only lookups or conceptual questions."
            ),
            "annotations": {"readOnlyHint": False, "destructiveHint": False},
            "inputSchema": IdempotentAddCommentInput.model_json_schema(),
        },
        "delete_issue": {
            "name": "delete_issue",
            "description": (
                "Permanently delete a specific issue (`issue_key`, `reason`, and unique `idempotency_key`). "
                "Destructive admin-only write tool. Use only inside admin maintenance workflows."
            ),
            "annotations": {"readOnlyHint": False, "destructiveHint": True},
            "inputSchema": IdempotentDeleteIssueInput.model_json_schema(),
        },
    }


def select_tools_for_task(task_profile: str) -> list[dict[str, Any]]:
    """Return ONLY the shaped tool descriptors required by `task_profile`."""
    allowed_names = TASK_TOOL_PROFILES.get(task_profile)
    if allowed_names is None:
        raise ValueError(
            f"Unknown task_profile '{task_profile}'. Choose one of: {sorted(TASK_TOOL_PROFILES)}"
        )
    descriptors = _all_tool_descriptors()
    return [descriptors[name] for name in allowed_names]


class ShapedIssueToolset:
    """Stateful executor implementing pagination, truncation, and idempotent writes."""

    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = _build_initial_store()
        # Maps (tool_name, idempotency_key) -> (canonical_args_json, cached_response_dict)
        self._idempotency_cache: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}

    def execute_call(self, call: CanonicalToolCall) -> CanonicalToolResult:
        """Validate & execute a `CanonicalToolCall`, returning a matching `CanonicalToolResult`."""
        name = call.name
        raw_args = call.arguments

        if name == "get_issue_status":
            try:
                parsed = ShapedGetIssueInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._schema_error(
                    call,
                    exc,
                    "Pass `issue_key` formatted 'PROJECT-NUMBER' (e.g., 'L3AI-104'), optional `include_comments` (bool), and `max_comment_chars` (40..1000).",
                )
            return self._exec_get_issue(call, parsed)

        if name == "search_issues":
            try:
                parsed_s = ShapedSearchIssuesInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._schema_error(
                    call,
                    exc,
                    "Pass optional `query`, `status`, `priority`, `assignee`, `page_size` (1..10), and numeric string `cursor`.",
                )
            return self._exec_search_issues(call, parsed_s)

        if name == "add_issue_comment":
            try:
                parsed_c = IdempotentAddCommentInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._schema_error(
                    call,
                    exc,
                    "Pass `issue_key`, `comment_text` (3..500 chars), and `idempotency_key` matching ^[A-Za-z0-9_\\-:]{8,64}$.",
                )
            return self._exec_add_comment(call, parsed_c)

        if name == "delete_issue":
            try:
                parsed_d = IdempotentDeleteIssueInput.model_validate(raw_args)
            except ValidationError as exc:
                return self._schema_error(
                    call,
                    exc,
                    "Pass `issue_key`, `reason` (3..200 chars), and `idempotency_key` matching ^[A-Za-z0-9_\\-:]{8,64}$.",
                )
            return self._exec_delete_issue(call, parsed_d)

        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=name,
            is_error=True,
            content={
                "error_code": "UNKNOWN_TOOL",
                "message": f"Tool '{name}' is not registered.",
                "how_to_fix": "Use one of: ['get_issue_status', 'search_issues', 'add_issue_comment', 'delete_issue'].",
            },
        )

    def _exec_get_issue(
        self,
        call: CanonicalToolCall,
        args: ShapedGetIssueInput,
    ) -> CanonicalToolResult:
        rec = self.store.get(args.issue_key)
        if rec is None:
            return CanonicalToolResult(
                tool_use_id=call.call_id,
                name=call.name,
                is_error=True,
                content={
                    "error_code": "ISSUE_NOT_FOUND",
                    "message": f"Issue '{args.issue_key}' does not exist.",
                    "how_to_fix": "Verify the issue key or call 'search_issues' to list valid issue identifiers.",
                },
            )

        payload: dict[str, Any] = {k: v for k, v in rec.items() if k != "comments"}
        truncated = False
        if args.include_comments:
            clipped_comments: list[dict[str, Any]] = []
            for c in rec["comments"]:
                text = c["text"]
                if len(text) > args.max_comment_chars:
                    truncated = True
                    clipped_comments.append(
                        {
                            "author": c["author"],
                            "text": text[: args.max_comment_chars] + "...",
                            "truncated": True,
                            "original_length": len(text),
                        }
                    )
                else:
                    clipped_comments.append(
                        {
                            "author": c["author"],
                            "text": text,
                            "truncated": False,
                        }
                    )
            payload["comments"] = clipped_comments
        else:
            payload["comment_count"] = len(rec["comments"])

        payload["truncated"] = truncated
        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=call.name,
            is_error=False,
            content=payload,
        )

    def _exec_search_issues(
        self,
        call: CanonicalToolCall,
        args: ShapedSearchIssuesInput,
    ) -> CanonicalToolResult:
        q = (args.query or "").strip().lower()
        assignee_q = (args.assignee or "").strip().lower()
        offset = int(args.cursor) if args.cursor is not None else 0

        matches: list[dict[str, Any]] = []
        for rec in sorted(self.store.values(), key=lambda r: r["issue_key"]):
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
            matches.append(
                {
                    "issue_key": rec["issue_key"],
                    "title": rec["title"],
                    "status": rec["status"],
                    "priority": rec["priority"],
                    "assignee": rec["assignee"],
                }
            )

        page = matches[offset : offset + args.page_size]
        next_offset = offset + len(page)
        has_more = next_offset < len(matches)
        next_cursor = str(next_offset) if has_more else None

        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=call.name,
            is_error=False,
            content={
                "total_matches": len(matches),
                "returned_count": len(page),
                "page_size": args.page_size,
                "cursor": str(offset),
                "next_cursor": next_cursor,
                "has_more": has_more,
                "truncated": has_more,
                "issues": page,
            },
        )

    def _exec_add_comment(
        self,
        call: CanonicalToolCall,
        args: IdempotentAddCommentInput,
    ) -> CanonicalToolResult:
        cache_key = (call.name, args.idempotency_key)
        canonical_args = json.dumps(
            {"issue_key": args.issue_key, "comment_text": args.comment_text},
            sort_keys=True,
        )
        cached = self._idempotency_cache.get(cache_key)
        if cached is not None:
            saved_args, saved_payload = cached
            if saved_args != canonical_args:
                return CanonicalToolResult(
                    tool_use_id=call.call_id,
                    name=call.name,
                    is_error=True,
                    content={
                        "error_code": "IDEMPOTENCY_KEY_CONFLICT",
                        "message": (
                            f"idempotency_key '{args.idempotency_key}' was already used with different arguments."
                        ),
                        "how_to_fix": "Generate a brand-new unique idempotency_key for distinct comment payloads.",
                    },
                )
            replay = dict(saved_payload)
            replay["idempotent_replay"] = True
            return CanonicalToolResult(
                tool_use_id=call.call_id,
                name=call.name,
                is_error=False,
                content=replay,
            )

        rec = self.store.get(args.issue_key)
        if rec is None:
            return CanonicalToolResult(
                tool_use_id=call.call_id,
                name=call.name,
                is_error=True,
                content={
                    "error_code": "ISSUE_NOT_FOUND",
                    "message": f"Cannot add comment: issue '{args.issue_key}' does not exist.",
                    "how_to_fix": "Check the issue_key using 'search_issues' before posting a comment.",
                },
            )

        rec["comments"].append({"author": "agent-collab", "text": args.comment_text})
        payload = {
            "issue_key": args.issue_key,
            "comment_count": len(rec["comments"]),
            "idempotency_key": args.idempotency_key,
            "idempotent_replay": False,
        }
        self._idempotency_cache[cache_key] = (canonical_args, payload)
        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=call.name,
            is_error=False,
            content=payload,
        )

    def _exec_delete_issue(
        self,
        call: CanonicalToolCall,
        args: IdempotentDeleteIssueInput,
    ) -> CanonicalToolResult:
        cache_key = (call.name, args.idempotency_key)
        canonical_args = json.dumps(
            {"issue_key": args.issue_key, "reason": args.reason},
            sort_keys=True,
        )
        cached = self._idempotency_cache.get(cache_key)
        if cached is not None:
            saved_args, saved_payload = cached
            if saved_args != canonical_args:
                return CanonicalToolResult(
                    tool_use_id=call.call_id,
                    name=call.name,
                    is_error=True,
                    content={
                        "error_code": "IDEMPOTENCY_KEY_CONFLICT",
                        "message": (
                            f"idempotency_key '{args.idempotency_key}' was already used with different delete arguments."
                        ),
                        "how_to_fix": "Provide a new unique idempotency_key for a different deletion request.",
                    },
                )
            replay = dict(saved_payload)
            replay["idempotent_replay"] = True
            return CanonicalToolResult(
                tool_use_id=call.call_id,
                name=call.name,
                is_error=False,
                content=replay,
            )

        if args.issue_key not in self.store:
            return CanonicalToolResult(
                tool_use_id=call.call_id,
                name=call.name,
                is_error=True,
                content={
                    "error_code": "ISSUE_NOT_FOUND",
                    "message": f"Cannot delete: issue '{args.issue_key}' does not exist.",
                    "how_to_fix": "Verify the issue_key with 'search_issues' first.",
                },
            )

        del self.store[args.issue_key]
        payload = {
            "issue_key": args.issue_key,
            "deleted": True,
            "reason": args.reason,
            "idempotency_key": args.idempotency_key,
            "idempotent_replay": False,
        }
        self._idempotency_cache[cache_key] = (canonical_args, payload)
        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=call.name,
            is_error=False,
            content=payload,
        )

    @staticmethod
    def _schema_error(
        call: CanonicalToolCall,
        exc: ValidationError,
        how_to_fix: str,
    ) -> CanonicalToolResult:
        details = "; ".join(
            f"field '{'.'.join(str(p) for p in e['loc'])}' (got {e.get('input')!r}): {e['msg']}"
            for e in exc.errors()
        )
        return CanonicalToolResult(
            tool_use_id=call.call_id,
            name=call.name,
            is_error=True,
            content={
                "error_code": "SCHEMA_VALIDATION_ERROR",
                "message": f"Invalid arguments for '{call.name}': {details}",
                "how_to_fix": how_to_fix,
            },
        )
