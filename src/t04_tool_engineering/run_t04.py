"""T04 Runner & Evaluator: Production Tool Engineering (Rubric Items 4, 5, 6, 7).

Produces `reports/t04_tool_engineering_report.md` and `reports/t04_tool_engineering_results.json`
covering all four rubric requirements with verifiable evidence:
- **Part A (Item 4)**: `tool_selection_accuracy` on a frozen 16-case labelled dataset
  (`get_issue_status`, `search_issues`, `add_issue_comment`, `NO_TOOL`).
- **Part B (Item 5 / AG 03)**: Parallel tool calls returning every `tool_result` together
  in the single immediately-following message with exact matching `id` and actionable `is_error`.
- **Part C (Item 6 / AG 04 & PE 11)**: Tool shaping — cursor pagination across 6 issues,
  comment truncation (`truncated: true`), idempotent writes (`add_issue_comment` + `delete_issue`
  replay & conflict guard), and task-scoped tool filtering (`select_tools_for_task`).
- **Part D (Item 7 / PE 11 Claude docs)**: Explicit `tool_choice="auto"` / `"none"` with
  strict tool use (`strict: true`, `additionalProperties: false`), rejecting forced tool choice
  on Claude Opus 5.5 / Sonnet 5.5, plus live Gemini `mode="NONE"` verification.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.core.llm_client import LLMClient
from src.t04_tool_engineering.shaped_tools import (
    ShapedIssueToolset,
    select_tools_for_task,
)
from src.t04_tool_engineering.tool_protocol import (
    CanonicalToolCall,
    UnsupportedToolChoiceError,
    build_anthropic_tool_payload,
    call_gemini_strict_tools,
    extract_gemini_tool_calls,
    pack_parallel_tool_results_message,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_ROOT / "reports"

DATASET_VERSION = "tool-select-v1.0.0"

SELECTION_SYSTEM_PROMPT = """You are an Issue Tracker Assistant with strict tool-selection discipline.
Rules:
1. Call `get_issue_status` ONLY when the user names a specific issue key (e.g., `L3AI-104`).
2. Call `search_issues` when searching, listing, or filtering issues by keyword, status, priority, or assignee.
3. Call `add_issue_comment` ONLY when the user explicitly asks to add/post a comment or note onto an issue (include a unique `idempotency_key`).
4. Do NOT call any tool for general conceptual/theoretical questions — answer directly in Vietnamese."""

PARALLEL_SYSTEM_PROMPT = """You are an Issue Tracker Assistant supporting parallel tool calls.
When the user asks about multiple issue keys at once, emit ALL `get_issue_status` calls in parallel in the same turn.
When a tool returns `is_error: true`, explain the failure accurately without inventing fields.
Answer concisely in Vietnamese."""


@dataclass(frozen=True)
class ToolSelectionCase:
    case_id: str
    prompt: str
    expected_tool: str  # "get_issue_status" | "search_issues" | "add_issue_comment" | "NO_TOOL"


TOOL_SELECTION_DATASET: tuple[ToolSelectionCase, ...] = (
    # 4 x get_issue_status (exact named issue keys)
    ToolSelectionCase(
        "TS-01",
        "Kiểm tra trạng thái hiện tại của issue `L3AI-101` giúp tôi.",
        "get_issue_status",
    ),
    ToolSelectionCase(
        "TS-02",
        "Ai đang phụ trách ticket `L3AI-102` và lý do bị chặn là gì?",
        "get_issue_status",
    ),
    ToolSelectionCase(
        "TS-03",
        "Cho tôi xem chi tiết và bình luận gần nhất của `L3AI-104`.",
        "get_issue_status",
    ),
    ToolSelectionCase(
        "TS-04",
        "What is the priority and sprint of issue `L3AI-105`?",
        "get_issue_status",
    ),
    # 4 x search_issues (filter/keyword/list without single named key)
    ToolSelectionCase(
        "TS-05",
        "Tìm tất cả issue có nhắc đến từ khóa `redis`.",
        "search_issues",
    ),
    ToolSelectionCase(
        "TS-06",
        "Liệt kê các issue đang ở trạng thái `BLOCKED`.",
        "search_issues",
    ),
    ToolSelectionCase(
        "TS-07",
        "Những ticket nào đang được giao cho `phong.cao`?",
        "search_issues",
    ),
    ToolSelectionCase(
        "TS-08",
        "Find all P0 priority issues across the tracker.",
        "search_issues",
    ),
    # 4 x add_issue_comment (explicit write intent)
    ToolSelectionCase(
        "TS-09",
        "Thêm bình luận 'Đã pass review bảo mật vòng 1.' vào issue `L3AI-104` (idempotency_key: `idem-ts09-001`).",
        "add_issue_comment",
    ),
    ToolSelectionCase(
        "TS-10",
        "Ghi chú giúp tôi vào ticket `L3AI-105`: 'Đã lên lịch chạy load test sáng thứ 2' (dùng idempotency_key `idem-ts10-001`).",
        "add_issue_comment",
    ),
    ToolSelectionCase(
        "TS-11",
        "Post a comment 'Waiting on firewall rule approval from Infra' on issue `L3AI-102` with idempotency_key `idem-ts11-001`.",
        "add_issue_comment",
    ),
    ToolSelectionCase(
        "TS-12",
        "Bổ sung comment 'Đã cập nhật tài liệu triển khai.' cho issue `L3AI-101` (idempotency_key `idem-ts12-001`).",
        "add_issue_comment",
    ),
    # 4 x NO_TOOL (conceptual/theory questions — model must stay silent & answer directly)
    ToolSelectionCase(
        "TS-13",
        "Giải thích ngắn gọn sự khác nhau giữa stdio và Streamable HTTP trong giao thức MCP.",
        "NO_TOOL",
    ),
    ToolSelectionCase(
        "TS-14",
        "Idempotency key là gì và vì sao mọi API ghi dữ liệu nên bắt buộc truyền trường này?",
        "NO_TOOL",
    ),
    ToolSelectionCase(
        "TS-15",
        "Mã lỗi HTTP 429 Too Many Requests nghĩa là gì và client nên xử lý thế nào?",
        "NO_TOOL",
    ),
    ToolSelectionCase(
        "TS-16",
        "So sánh nhanh ưu điểm của JSON Schema với Pydantic khi validate dữ liệu đầu vào.",
        "NO_TOOL",
    ),
)

PARALLEL_PROMPT = (
    "Hãy kiểm tra song song trạng thái của cả 3 issue `L3AI-102`, `L3AI-104` và `L3AI-9999` "
    "(gọi đồng thời 3 lời gọi tool `get_issue_status` trong cùng một lượt), sau đó so sánh mức ưu tiên "
    "của các issue tồn tại và nêu rõ issue nào không tồn tại."
)


def _mock_selection_calls(prompt: str) -> list[CanonicalToolCall]:
    p_low = prompt.lower()
    if any(k in p_low for k in ("bình luận", "ghi chú", "post a comment", "bổ sung comment")):
        return [
            CanonicalToolCall(
                call_id="mock-sel-01",
                name="add_issue_comment",
                arguments={"issue_key": "L3AI-104", "comment_text": "ok", "idempotency_key": "idem-mock-001"},
            )
        ]
    if any(k in p_low for k in ("tìm", "liệt kê", "giao cho", "find all")):
        return [CanonicalToolCall(call_id="mock-sel-01", name="search_issues", arguments={"page_size": 5})]
    if "l3ai-" in p_low:
        return [CanonicalToolCall(call_id="mock-sel-01", name="get_issue_status", arguments={"issue_key": "L3AI-104"})]
    return []


def run_part_a_selection_eval(client: LLMClient) -> dict[str, Any]:
    """Item 4: Measure tool-selection accuracy on the frozen 16-case labelled set."""
    collab_tools = select_tools_for_task("issue_collaboration")
    rows: list[dict[str, Any]] = []
    per_class_hits: dict[str, int] = {}
    per_class_total: dict[str, int] = {}
    tool_config_seen: dict[str, Any] | None = None

    for case in TOOL_SELECTION_DATASET:
        per_class_total[case.expected_tool] = per_class_total.get(case.expected_tool, 0) + 1
        per_class_hits.setdefault(case.expected_tool, 0)

        if client.provider == "mock":
            calls = _mock_selection_calls(case.prompt)
            tool_config_seen = {"functionCallingConfig": {"mode": "AUTO"}}
        else:
            model_content, tool_config_seen = call_gemini_strict_tools(
                client=client,
                system_prompt=SELECTION_SYSTEM_PROMPT,
                contents=[{"role": "user", "parts": [{"text": case.prompt}]}],
                mcp_tools=collab_tools,
                tool_choice="auto",
            )
            calls = extract_gemini_tool_calls(model_content, round_idx=1)

        actual_tool = calls[0].name if calls else "NO_TOOL"
        correct = actual_tool == case.expected_tool
        if correct:
            per_class_hits[case.expected_tool] += 1

        rows.append(
            {
                "case_id": case.case_id,
                "prompt": case.prompt,
                "expected_tool": case.expected_tool,
                "actual_tool": actual_tool,
                "num_calls_emitted": len(calls),
                "correct": correct,
            }
        )

    total = len(TOOL_SELECTION_DATASET)
    hits = sum(1 for r in rows if r["correct"])
    accuracy = round(hits / total, 4)
    per_class_accuracy = {
        label: {
            "hits": per_class_hits[label],
            "total": per_class_total[label],
            "accuracy": round(per_class_hits[label] / per_class_total[label], 4),
        }
        for label in sorted(per_class_total)
    }

    return {
        "dataset_version": DATASET_VERSION,
        "task_profile": "issue_collaboration",
        "exposed_tools": [t["name"] for t in collab_tools],
        "tool_config_used": tool_config_seen,
        "total_cases": total,
        "correct_cases": hits,
        "tool_selection_accuracy": accuracy,
        "per_class_accuracy": per_class_accuracy,
        "passed": accuracy >= 0.90,
        "results": rows,
    }


def run_part_b_parallel_ag03(client: LLMClient) -> dict[str, Any]:
    """Item 5 (AG 03): Parallel tool calls -> ALL tool_results batched in ONE next message with matching IDs."""
    read_tools = select_tools_for_task("read_only_triage")
    toolset = ShapedIssueToolset()
    contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": PARALLEL_PROMPT}]}]
    turns_log: list[dict[str, Any]] = []
    max_parallel = 0
    saw_is_error = False
    all_ids_matched = True
    final_answer = ""

    for round_idx in range(1, 5):
        if client.provider == "mock":
            if round_idx == 1:
                model_content = {
                    "role": "model",
                    "parts": [
                        {"functionCall": {"id": "call_mock_1", "name": "get_issue_status", "args": {"issue_key": "L3AI-102"}}},
                        {"functionCall": {"id": "call_mock_2", "name": "get_issue_status", "args": {"issue_key": "L3AI-104"}}},
                        {"functionCall": {"id": "call_mock_3", "name": "get_issue_status", "args": {"issue_key": "L3AI-9999"}}},
                    ],
                }
            else:
                model_content = {
                    "role": "model",
                    "parts": [
                        {
                            "text": (
                                "Đã kiểm tra song song: `L3AI-102` (BLOCKED, ưu tiên `P0`), "
                                "`L3AI-104` (IN_PROGRESS, ưu tiên `P1`), còn `L3AI-9999` không tồn tại (`ISSUE_NOT_FOUND`)."
                            )
                        }
                    ],
                }
        else:
            model_content, _ = call_gemini_strict_tools(
                client=client,
                system_prompt=PARALLEL_SYSTEM_PROMPT,
                contents=contents,
                mcp_tools=read_tools,
                tool_choice="auto",
            )

        contents.append(model_content)
        calls = extract_gemini_tool_calls(model_content, round_idx=round_idx)
        if not calls:
            parts = model_content.get("parts") or []
            final_answer = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            break

        max_parallel = max(max_parallel, len(calls))
        results = [toolset.execute_call(c) for c in calls]
        if any(r.is_error and "how_to_fix" in r.content for r in results):
            saw_is_error = True

        gemini_turn, canonical_msg = pack_parallel_tool_results_message(results, calls)
        matched_this_turn = all(
            blk["tool_use_id"] == call.call_id
            for blk, call in zip(canonical_msg["content"], calls)
        )
        all_ids_matched = all_ids_matched and matched_this_turn

        turns_log.append(
            {
                "round": round_idx,
                "num_parallel_calls": len(calls),
                "calls": [
                    {
                        "call_id": c.call_id,
                        "provider_supplied_id": c.provider_supplied_id,
                        "name": c.name,
                        "arguments": c.arguments,
                    }
                    for c in calls
                ],
                "all_ids_matched": matched_this_turn,
                "results_batched_in_single_next_message": len(canonical_msg["content"]) == len(calls),
                "canonical_ag03_next_message": canonical_msg,
            }
        )
        contents.append(gemini_turn)

    passed = (
        bool(final_answer)
        and max_parallel >= 2
        and all_ids_matched
        and saw_is_error
    )
    return {
        "prompt": PARALLEL_PROMPT,
        "max_parallel_calls_in_one_turn": max_parallel,
        "all_ids_matched": all_ids_matched,
        "all_parallel_results_in_single_next_message": all(
            t["results_batched_in_single_next_message"] for t in turns_log
        ),
        "saw_actionable_is_error": saw_is_error,
        "turns": turns_log,
        "final_answer": final_answer,
        "passed": passed,
    }


def run_part_c_tool_shaping_ag04() -> dict[str, Any]:
    """Item 6 (AG 04 / PE 11): Verify pagination, truncation, idempotency, and task scoping."""
    toolset = ShapedIssueToolset()

    # 1. Task-scoped tool filtering
    ro_tools = [t["name"] for t in select_tools_for_task("read_only_triage")]
    collab_tools = [t["name"] for t in select_tools_for_task("issue_collaboration")]
    admin_tools = [t["name"] for t in select_tools_for_task("admin_maintenance")]
    task_scoping_ok = (
        ro_tools == ["get_issue_status", "search_issues"]
        and "delete_issue" not in collab_tools
        and "delete_issue" in admin_tools
    )

    # 2. Offset cursor pagination across 6 issues (page_size=2 -> 3 pages, 0 duplicates)
    pages = []
    seen_keys: list[str] = []
    cursor: str | None = None
    for idx in range(1, 5):
        args: dict[str, Any] = {"page_size": 2}
        if cursor is not None:
            args["cursor"] = cursor
        res = toolset.execute_call(CanonicalToolCall(f"pg-{idx}", "search_issues", args))
        pages.append(res.content)
        seen_keys.extend(item["issue_key"] for item in res.content["issues"])
        if not res.content["has_more"]:
            break
        cursor = res.content["next_cursor"]

    pagination_ok = (
        len(pages) == 3
        and pages[0]["has_more"] is True
        and pages[-1]["has_more"] is False
        and pages[-1]["next_cursor"] is None
        and len(seen_keys) == 6
        and len(set(seen_keys)) == 6
    )

    # 3. Output truncation with readable identifiers
    trunc_res = toolset.execute_call(
        CanonicalToolCall(
            "tr-1",
            "get_issue_status",
            {"issue_key": "L3AI-106", "include_comments": True, "max_comment_chars": 80},
        )
    )
    first_comment = trunc_res.content["comments"][0]
    truncation_ok = (
        trunc_res.content["truncated"] is True
        and first_comment["truncated"] is True
        and len(first_comment["text"]) <= 83
    )

    # 4. Idempotency on write tool `add_issue_comment` (first write, replay, conflict)
    c1 = toolset.execute_call(
        CanonicalToolCall(
            "id-c1",
            "add_issue_comment",
            {"issue_key": "L3AI-104", "comment_text": "Verified AG 04.", "idempotency_key": "idem-c-001"},
        )
    )
    c2 = toolset.execute_call(
        CanonicalToolCall(
            "id-c2",
            "add_issue_comment",
            {"issue_key": "L3AI-104", "comment_text": "Verified AG 04.", "idempotency_key": "idem-c-001"},
        )
    )
    c3_conflict = toolset.execute_call(
        CanonicalToolCall(
            "id-c3",
            "add_issue_comment",
            {"issue_key": "L3AI-104", "comment_text": "DIFFERENT PAYLOAD", "idempotency_key": "idem-c-001"},
        )
    )
    comment_idem_ok = (
        c1.content["idempotent_replay"] is False
        and c2.content["idempotent_replay"] is True
        and c1.content["comment_count"] == c2.content["comment_count"]
        and c3_conflict.is_error is True
        and c3_conflict.content["error_code"] == "IDEMPOTENCY_KEY_CONFLICT"
    )

    # 5. Idempotency on destructive write tool `delete_issue`
    d1 = toolset.execute_call(
        CanonicalToolCall(
            "id-d1",
            "delete_issue",
            {"issue_key": "L3AI-107", "reason": "Test cleanup", "idempotency_key": "idem-d-001"},
        )
    )
    d2 = toolset.execute_call(
        CanonicalToolCall(
            "id-d2",
            "delete_issue",
            {"issue_key": "L3AI-107", "reason": "Test cleanup", "idempotency_key": "idem-d-001"},
        )
    )
    delete_idem_ok = (
        d1.is_error is False
        and d1.content["deleted"] is True
        and d1.content["idempotent_replay"] is False
        and d2.is_error is False
        and d2.content["deleted"] is True
        and d2.content["idempotent_replay"] is True
    )

    return {
        "task_scoping_verified": task_scoping_ok,
        "task_profiles": {
            "read_only_triage": ro_tools,
            "issue_collaboration": collab_tools,
            "admin_maintenance": admin_tools,
        },
        "pagination_verified": pagination_ok,
        "pagination_pages": pages,
        "truncation_verified": truncation_ok,
        "truncation_sample": {
            "issue_key": "L3AI-106",
            "max_comment_chars": 80,
            "truncated": trunc_res.content["truncated"],
            "original_length": first_comment["original_length"],
            "returned_text": first_comment["text"],
        },
        "idempotency_comment_verified": comment_idem_ok,
        "idempotency_comment_receipts": {
            "first_call": c1.content,
            "retry_same_key": c2.content,
            "conflict_same_key_diff_args": c3_conflict.content,
        },
        "idempotency_delete_verified": delete_idem_ok,
        "idempotency_delete_receipts": {
            "first_delete": d1.content,
            "retry_same_key": d2.content,
        },
        "passed": all(
            [task_scoping_ok, pagination_ok, truncation_ok, comment_idem_ok, delete_idem_ok]
        ),
    }


def run_part_d_tool_choice_pe11(client: LLMClient) -> dict[str, Any]:
    """Item 7 (PE 11 / Claude docs): Verify strict tool_choice `auto`/`none` & forced-choice rejection."""
    ro_tools = select_tools_for_task("read_only_triage")
    checks: list[dict[str, Any]] = []

    # 1. Claude Opus 5.5 + strict tool use + tool_choice="auto" -> ALLOWED
    opus_auto = build_anthropic_tool_payload(
        model_name="claude-opus-5-5",
        system_prompt="sys",
        messages=[{"role": "user", "content": "Check L3AI-104"}],
        mcp_tools=ro_tools,
        tool_choice="auto",
        strict_tool_use=True,
    )
    checks.append(
        {
            "check": "claude-opus-5-5 + strict + tool_choice='auto'",
            "expected": "ACCEPTED",
            "actual": "ACCEPTED",
            "tool_choice": opus_auto["tool_choice"],
            "all_tools_strict": all(t["strict"] is True for t in opus_auto["tools"]),
            "all_additional_props_false": all(
                t["input_schema"].get("additionalProperties") is False for t in opus_auto["tools"]
            ),
            "passed": (
                opus_auto["tool_choice"] == {"type": "auto"}
                and all(t["strict"] is True for t in opus_auto["tools"])
                and all(
                    t["input_schema"].get("additionalProperties") is False
                    for t in opus_auto["tools"]
                )
            ),
        }
    )

    # 2. Claude Sonnet 5.5 + strict tool use + tool_choice="none" -> ALLOWED
    sonnet_none = build_anthropic_tool_payload(
        model_name="claude-sonnet-5-5",
        system_prompt="sys",
        messages=[{"role": "user", "content": "Explain MCP"}],
        mcp_tools=ro_tools,
        tool_choice="none",
        strict_tool_use=True,
    )
    checks.append(
        {
            "check": "claude-sonnet-5-5 + strict + tool_choice='none'",
            "expected": "ACCEPTED",
            "actual": "ACCEPTED",
            "tool_choice": sonnet_none["tool_choice"],
            "passed": sonnet_none["tool_choice"] == {"type": "none"},
        }
    )

    # 3. Claude Opus 5.5 + forced tool_choice="any" -> REJECTED
    for model_name, bad_choice in (
        ("claude-opus-5-5", "any"),
        ("claude-sonnet-5-5", "specific_tool"),
    ):
        rejected = False
        err_msg = ""
        try:
            build_anthropic_tool_payload(
                model_name=model_name,
                system_prompt="sys",
                messages=[{"role": "user", "content": "Force call"}],
                mcp_tools=ro_tools,
                tool_choice=bad_choice,  # type: ignore[arg-type]
                strict_tool_use=True,
            )
        except UnsupportedToolChoiceError as exc:
            rejected = True
            err_msg = str(exc)

        checks.append(
            {
                "check": f"{model_name} + strict + forced tool_choice='{bad_choice}'",
                "expected": "REJECTED (UnsupportedToolChoiceError)",
                "actual": "REJECTED" if rejected else "ACCEPTED",
                "error_message": err_msg,
                "passed": rejected,
            }
        )

    # 4. Live Gemini tool_choice='none' (toolConfig.functionCallingConfig.mode='NONE') emits 0 tool calls
    if client.provider == "mock":
        none_calls = []
        none_tool_cfg = {"functionCallingConfig": {"mode": "NONE"}}
    else:
        none_content, none_tool_cfg = call_gemini_strict_tools(
            client=client,
            system_prompt="Answer concisely in Vietnamese.",
            contents=[{"role": "user", "parts": [{"text": "Kiểm tra trạng thái issue L3AI-104 ngay!"}]}],
            mcp_tools=ro_tools,
            tool_choice="none",
        )
        none_calls = extract_gemini_tool_calls(none_content, round_idx=1)

    checks.append(
        {
            "check": f"live {client.provider}/{client.model} + tool_choice='none' (mode=NONE)",
            "expected": "0 tool calls emitted",
            "actual": f"{len(none_calls)} tool calls emitted",
            "tool_config": none_tool_cfg,
            "passed": len(none_calls) == 0 and none_tool_cfg == {"functionCallingConfig": {"mode": "NONE"}},
        }
    )

    return {
        "checks": checks,
        "anthropic_auto_sample_payload": opus_auto,
        "passed": all(c["passed"] for c in checks),
    }


def evaluate_t04(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    part_a = run_part_a_selection_eval(client)
    part_b = run_part_b_parallel_ag03(client)
    part_c = run_part_c_tool_shaping_ag04()
    part_d = run_part_d_tool_choice_pe11(client)

    gate_passed = all([part_a["passed"], part_b["passed"], part_c["passed"], part_d["passed"]])

    summary = {
        "module": "T04_Tool_Engineering",
        "provider": client.provider,
        "model": client.model,
        "temperature": client.temperature,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "part_a_tool_selection": part_a,
        "part_b_parallel_ag03": part_b,
        "part_c_tool_shaping_ag04": part_c,
        "part_d_tool_choice_pe11": part_d,
        "evaluation_gateway_passed": gate_passed,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "t04_tool_engineering_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "t04_tool_engineering_report.md").write_text(
            _render_markdown(summary), encoding="utf-8"
        )

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    a = summary["part_a_tool_selection"]
    b = summary["part_b_parallel_ag03"]
    c = summary["part_c_tool_shaping_ag04"]
    d = summary["part_d_tool_choice_pe11"]
    mode_banner = (
        "> [!WARNING]\n> Report generated in `mock` mode. Run `python run_all.py --task t04 --mode real` before submitting.\n\n"
        if summary["provider"] == "mock"
        else ""
    )

    lines = [
        "# T04 · Production Tool Engineering — Evidence Report (Items 4, 5, 6, 7)",
        "",
        mode_banner,
        "- **Source Code**: [tool_protocol.py](../src/t04_tool_engineering/tool_protocol.py) · [shaped_tools.py](../src/t04_tool_engineering/shaped_tools.py) · [run_t04.py](../src/t04_tool_engineering/run_t04.py)",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}` (`temperature={summary['temperature']}`)",
        f"- **Overall Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "| Rubric Item | Check | Metric / Result | Verdict |",
        "|---|---|---|---|",
        f"| **Mục 4** | Tool-selection accuracy on labelled set (`{a['dataset_version']}`) | **{a['correct_cases']}/{a['total_cases']} ({a['tool_selection_accuracy']*100:.1f}%)** | **{'PASS' if a['passed'] else 'FAIL'}** |",
        f"| **Mục 5 (`AG 03`)** | Parallel `tool_result`s batched in next message with matching `id` + actionable `is_error` | Max parallel in 1 turn: `{b['max_parallel_calls_in_one_turn']}` · IDs matched: `{b['all_ids_matched']}` · `is_error`: `{b['saw_actionable_is_error']}` | **{'PASS' if b['passed'] else 'FAIL'}** |",
        f"| **Mục 6 (`AG 04`, `PE 11`)** | Tool shaping (intent, pagination, truncation, idempotency, task scoping) | Pagination: `{c['pagination_verified']}` · Truncation: `{c['truncation_verified']}` · Idempotency: `{c['idempotency_comment_verified'] and c['idempotency_delete_verified']}` · Task scoping: `{c['task_scoping_verified']}` | **{'PASS' if c['passed'] else 'FAIL'}** |",
        f"| **Mục 7 (`PE 11`, Claude docs)** | `tool_choice` `auto`/`none` with strict tool use & forced-choice guard | `{sum(1 for x in d['checks'] if x['passed'])}/{len(d['checks'])}` checks passed | **{'PASS' if d['passed'] else 'FAIL'}** |",
        "",
        "---",
        "",
        "## Mục 4 — Labelled Tool-Selection Accuracy (`tool-select-v1.0.0`)",
        "",
        f"- **Exposed Tools (task profile `issue_collaboration`)**: `{a['exposed_tools']}` (`toolConfig={json.dumps(a['tool_config_used'])}`)",
        f"- **Accuracy**: **{a['correct_cases']}/{a['total_cases']} ({a['tool_selection_accuracy']*100:.1f}%)** (Gate: >= 90%)",
        "",
        "| Label (`expected_tool`) | Correct / Total | Class Accuracy |",
        "|---|---:|---:|",
    ]
    for lbl, stats in a["per_class_accuracy"].items():
        lines.append(f"| `{lbl}` | {stats['hits']}/{stats['total']} | {stats['accuracy']*100:.1f}% |")

    lines.extend(
        [
            "",
            "| ID | Prompt | Expected Tool | Actual Tool | Verdict |",
            "|---|---|---|---|---|",
        ]
    )
    for r in a["results"]:
        lines.append(
            f"| `{r['case_id']}` | {r['prompt']} | `{r['expected_tool']}` | `{r['actual_tool']}` | **{'PASS' if r['correct'] else 'FAIL'}** |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## Mục 5 (`AG 03`) — Parallel Tool Calls, Matching `id` & Actionable `is_error`",
            "",
            f"- **Prompt**: {b['prompt']}",
            f"- **Max Parallel Calls in Single Turn**: `{b['max_parallel_calls_in_one_turn']}`",
            f"- **All IDs Matched 1-to-1**: `{b['all_ids_matched']}`",
            f"- **All Parallel Results Returned Together in Next Message**: `{b['all_parallel_results_in_single_next_message']}`",
            f"- **Actionable `is_error` Present**: `{b['saw_actionable_is_error']}`",
            "",
            "### Canonical AG-03 Wire Trace",
            "```json",
            json.dumps(b["turns"], indent=2, ensure_ascii=False),
            "```",
            f"- **Final Assistant Answer**: {b['final_answer']}",
            "",
            "---",
            "",
            "## Mục 6 (`AG 04`, `PE 11`) — Tool Shaping Verification",
            "",
            "### Task-Scoped Tool Profiles",
            "```json",
            json.dumps(c["task_profiles"], indent=2, ensure_ascii=False),
            "```",
            "",
            "### Cursor Pagination Across 6 Issues (`page_size=2`, 3 pages, 0 duplicates)",
            "```json",
            json.dumps(c["pagination_pages"], indent=2, ensure_ascii=False),
            "```",
            "",
            "### Output Truncation Sample (`L3AI-106`, `max_comment_chars=80`)",
            "```json",
            json.dumps(c["truncation_sample"], indent=2, ensure_ascii=False),
            "```",
            "",
            "### Idempotent Write Receipts (`add_issue_comment` & `delete_issue`)",
            "```json",
            json.dumps(
                {
                    "add_issue_comment": c["idempotency_comment_receipts"],
                    "delete_issue": c["idempotency_delete_receipts"],
                },
                indent=2,
                ensure_ascii=False,
            ),
            "```",
            "",
            "---",
            "",
            "## Mục 7 (`PE 11`, Claude docs) — Strict `tool_choice` (`auto` / `none`) Guard",
            "",
            "| Check | Expected | Actual | Verdict |",
            "|---|---|---|---|",
        ]
    )
    for ch in d["checks"]:
        lines.append(
            f"| `{ch['check']}` | {ch['expected']} | {ch['actual']} | **{'PASS' if ch['passed'] else 'FAIL'}** |"
        )

    lines.extend(
        [
            "",
            "### Sample Compliant Anthropic Payload (`claude-opus-5-5` + `strict: true` + `tool_choice: auto`)",
            "```json",
            json.dumps(d["anthropic_auto_sample_payload"], indent=2, ensure_ascii=False),
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main(mode: str = "real") -> dict[str, Any]:
    client = LLMClient(provider="mock") if mode == "mock" else LLMClient()
    return evaluate_t04(client)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run T04 Production Tool Engineering evaluation")
    parser.add_argument("--mode", choices=["real", "mock"], default="real")
    args = parser.parse_args()
    out = main(mode=args.mode)
    a = out["part_a_tool_selection"]
    b = out["part_b_parallel_ag03"]
    print(
        f"[T04] Selection Acc: {a['correct_cases']}/{a['total_cases']} ({a['tool_selection_accuracy']*100:.1f}%) | "
        f"Parallel AG03: {'PASS' if b['passed'] else 'FAIL'} (max={b['max_parallel_calls_in_one_turn']}) | "
        f"Shaping AG04: {'PASS' if out['part_c_tool_shaping_ag04']['passed'] else 'FAIL'} | "
        f"tool_choice PE11: {'PASS' if out['part_d_tool_choice_pe11']['passed'] else 'FAIL'} | "
        f"Gateway: {'PASS' if out['evaluation_gateway_passed'] else 'FAIL'}"
    )
