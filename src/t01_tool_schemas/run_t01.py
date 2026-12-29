"""T01 Runner & Evaluator: Native Function Calling + Host Validation + `is_error` Recovery.

Executes 4 end-to-end tool-calling scenarios (supporting live Gemini Native Function
Calling via REST `tools.functionDeclarations` as well as deterministic `--mode mock`):

1. `T01-S1` (Valid Call / Happy Path):
   User asks for status, assignee, and comments of `L3AI-104` -> Model proposes valid
   `get_issue_status({"issue_key": "L3AI-104", "include_comments": true})` -> Host validates
   PASS -> Returns `is_error: false` -> Model answers accurately.
2. `T01-S2` (Invalid Arguments -> Host Returns `is_error: true` -> Model Self-Corrects):
   User passes raw customer-typed key `l3ai_104` and asks to try it directly first ->
   Turn 1 proposal `{"issue_key": "l3ai_104"}` fails Host schema validation (`is_error: true`,
   `SCHEMA_VALIDATION_ERROR`, handler NOT executed) -> Model reads `how_to_fix`, retries Turn 2
   with `{"issue_key": "L3AI-104"}` -> Host validates PASS -> Model reports `IN_PROGRESS`!
3. `T01-S3` (Domain Error `ISSUE_NOT_FOUND` with `is_error: true` -> Honest Reporting):
   User asks for non-existent `L3AI-9999` -> Schema passes, handler raises `ToolDomainError` ->
   Host returns `is_error: true` (`ISSUE_NOT_FOUND`) -> Model states issue does not exist
   without hallucinating status/assignee.
4. `T01-S4` (Enum & Numeric Range Schema Call on `list_project_issues`):
   User asks to list up to 5 `BLOCKED` issues in `L3AI` -> Model calls
   `list_project_issues({"project_key": "L3AI", "status": "BLOCKED", "limit": 5})` -> PASS.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.core.llm_client import LLMClient, LLMClientError
from src.t01_tool_schemas.host import ToolCallProposal, ToolHost

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_ROOT / "reports"

MAX_TOOL_ROUNDS = 4

AGENT_SYSTEM_PROMPT = """You are an Issue Tracker Assistant connected to a read-only issue database via host-validated tools.
Rules:
1. Never invent issue statuses, assignees, priorities, or comments; always call a registered tool first.
2. If a tool response returns `"is_error": true` due to `SCHEMA_VALIDATION_ERROR` and the intended valid parameter can be inferred from `how_to_fix` and the user's message, immediately emit a corrected tool call.
3. If a tool response returns `"is_error": true` with `ISSUE_NOT_FOUND` or `PROJECT_NOT_FOUND`, report clearly to the user that the record does not exist without guessing any fields.
4. Answer concisely in the user's language (Vietnamese if asked in Vietnamese)."""


@dataclass(frozen=True)
class T01Scenario:
    scenario_id: str
    title: str
    user_prompt: str
    expect_any_error: bool
    expect_recovery_success: bool
    expected_final_substrings: tuple[str, ...]


T01_SCENARIOS: tuple[T01Scenario, ...] = (
    T01Scenario(
        scenario_id="T01-S1",
        title="Valid Tool Call — Look up L3AI-104 with comments (Happy Path)",
        user_prompt="Tra giúp tôi trạng thái hiện tại, mức ưu tiên, người phụ trách và bình luận mới nhất của issue `L3AI-104`.",
        expect_any_error=False,
        expect_recovery_success=True,
        expected_final_substrings=("IN_PROGRESS", "phong.cao"),
    ),
    T01Scenario(
        scenario_id="T01-S2",
        title="Schema Error & Self-Correction — Malformed `l3ai_104` -> `is_error: true` -> Retry `L3AI-104`",
        user_prompt=(
            "Khách hàng gửi mã ticket thô là `l3ai_104`. Bước 1: hãy gọi tool `get_issue_status` với đúng nguyên văn "
            "`issue_key='l3ai_104'` để kiểm tra cổng validate của host. Bước 2: nếu host trả về `is_error: true`, hãy đọc "
            "hướng dẫn `how_to_fix` để tự sửa lại `issue_key` đúng chuẩn và gọi lại tool để lấy trạng thái thật."
        ),
        expect_any_error=True,
        expect_recovery_success=True,
        expected_final_substrings=("L3AI-104", "IN_PROGRESS"),
    ),
    T01Scenario(
        scenario_id="T01-S3",
        title="Domain Error (`ISSUE_NOT_FOUND`) — `is_error: true` prevents hallucination",
        user_prompt="Kiểm tra giúp tôi trạng thái của issue `L3AI-9999`.",
        expect_any_error=True,
        expect_recovery_success=False,
        expected_final_substrings=("L3AI-9999",),
    ),
    T01Scenario(
        scenario_id="T01-S4",
        title="Enum & Range Filter — List up to 5 BLOCKED issues in project L3AI",
        user_prompt="Liệt kê tối đa 5 issue đang ở trạng thái `BLOCKED` của dự án `L3AI`.",
        expect_any_error=False,
        expect_recovery_success=True,
        expected_final_substrings=("L3AI-102",),
    ),
)


MockTurnFn = Callable[[list[dict[str, Any]]], dict[str, Any]]


def _call_gemini_with_tools(
    *,
    client: LLMClient,
    system_prompt: str,
    contents: list[dict[str, Any]],
    declarations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Invoke Gemini `generateContent` with native `tools.functionDeclarations`.

    Preserves the full raw `candidates[0]['content']` object so Gemini 3.x
    `thoughtSignature` fields on `functionCall` parts remain intact across turns.
    """
    api_key = client._get_api_key()
    url = (
        client.base_url
        or f"https://generativelanguage.googleapis.com/v1beta/models/{client.model}:generateContent"
    )
    payload: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "tools": [{"functionDeclarations": declarations}],
        "generationConfig": {
            "temperature": client.temperature,
            "maxOutputTokens": 2048,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    resp = client._post_with_rate_limit_backoff(url=url, headers=headers, payload=payload)
    if resp.status_code >= 400:
        raise LLMClientError(f"Gemini Tool API error ({resp.status_code}): {resp.text[:600]}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMClientError(f"Gemini returned no candidates: {data}")
    return candidates[0].get("content", {"role": "model", "parts": []})


def run_tool_agent_loop(
    *,
    client: LLMClient,
    host: ToolHost,
    user_prompt: str,
    max_rounds: int = MAX_TOOL_ROUNDS,
    mock_turn_fn: MockTurnFn | None = None,
) -> dict[str, Any]:
    """Run bounded multi-turn Model <-> ToolHost loop (`max_rounds <= MAX_TOOL_ROUNDS`)."""
    if max_rounds < 1 or max_rounds > MAX_TOOL_ROUNDS:
        raise ValueError(f"max_rounds must be within [1, {MAX_TOOL_ROUNDS}].")

    contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": user_prompt}]}]
    declarations = host.export_gemini_declarations()
    step_logs: list[dict[str, Any]] = []
    call_counter = 0

    for round_idx in range(1, max_rounds + 1):
        if client.provider == "mock":
            if mock_turn_fn is None:
                raise ValueError("Mock provider requires mock_turn_fn.")
            model_content = mock_turn_fn(contents)
        else:
            model_content = _call_gemini_with_tools(
                client=client,
                system_prompt=AGENT_SYSTEM_PROMPT,
                contents=contents,
                declarations=declarations,
            )

        # Append exact model content (preserving any thoughtSignature parts)
        contents.append(model_content)
        parts = model_content.get("parts") or []
        fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]

        if not fn_calls:
            final_text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            return {
                "completed": True,
                "rounds_used": round_idx,
                "final_answer": final_text,
                "tool_steps": step_logs,
            }

        response_parts: list[dict[str, Any]] = []
        for fc in fn_calls:
            call_counter += 1
            proposal = ToolCallProposal(
                call_id=f"call-{call_counter:02d}",
                name=str(fc.get("name", "")),
                arguments=fc.get("args", {}),
            )
            exec_res = host.execute_proposed_call(proposal)
            wire_payload = exec_res.to_model_payload()

            step_logs.append(
                {
                    "round": round_idx,
                    "call_id": proposal.call_id,
                    "model_proposed_tool": proposal.name,
                    "model_proposed_args": proposal.arguments,
                    "host_validation_passed": exec_res.host_validation_passed,
                    "handler_executed": exec_res.handler_executed,
                    "tool_response_to_model": wire_payload,
                }
            )
            response_parts.append(
                {
                    "functionResponse": {
                        "name": proposal.name,
                        "response": wire_payload,
                    }
                }
            )

        contents.append({"role": "user", "parts": response_parts})

    return {
        "completed": False,
        "rounds_used": max_rounds,
        "final_answer": "",
        "error": f"Infinite-loop guard triggered after {max_rounds} tool rounds.",
        "tool_steps": step_logs,
    }


def _default_mock_turn_fn(contents: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic mock simulating Gemini function-calling across all 4 T01 scenarios."""
    user_text = contents[0]["parts"][0]["text"]
    tool_turns = [c for c in contents if any("functionResponse" in p for p in c.get("parts", []))]

    if "l3ai_104" in user_text:
        if len(tool_turns) == 0:
            return {
                "role": "model",
                "parts": [{"functionCall": {"name": "get_issue_status", "args": {"issue_key": "l3ai_104"}}}],
            }
        if len(tool_turns) == 1:
            return {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "get_issue_status",
                            "args": {"issue_key": "L3AI-104", "include_comments": True},
                        }
                    }
                ],
            }
        return {
            "role": "model",
            "parts": [
                {
                    "text": "Sau khi chuẩn hóa mã từ lỗi schema (`l3ai_104` -> `L3AI-104`), issue `L3AI-104` đang ở trạng thái `IN_PROGRESS`, phụ trách bởi `phong.cao`."
                }
            ],
        }

    if "L3AI-9999" in user_text:
        if len(tool_turns) == 0:
            return {
                "role": "model",
                "parts": [{"functionCall": {"name": "get_issue_status", "args": {"issue_key": "L3AI-9999"}}}],
            }
        return {
            "role": "model",
            "parts": [{"text": "Issue `L3AI-9999` không tồn tại trên hệ thống (`ISSUE_NOT_FOUND`)."}],
        }

    if "BLOCKED" in user_text:
        if len(tool_turns) == 0:
            return {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "list_project_issues",
                            "args": {"project_key": "L3AI", "status": "BLOCKED", "limit": 5},
                        }
                    }
                ],
            }
        return {
            "role": "model",
            "parts": [{"text": "Dự án `L3AI` hiện có 1 issue `BLOCKED`: `L3AI-102` (linh.nguyen)."}],
        }

    # Default T01-S1 (L3AI-104 happy path)
    if len(tool_turns) == 0:
        return {
            "role": "model",
            "parts": [
                {
                    "functionCall": {
                        "name": "get_issue_status",
                        "args": {"issue_key": "L3AI-104", "include_comments": True},
                    }
                }
            ],
        }
    return {
        "role": "model",
        "parts": [
            {
                "text": "Issue `L3AI-104` hiện ở trạng thái `IN_PROGRESS` (ưu tiên `P1`), người phụ trách `phong.cao`."
            }
        ],
    }


def evaluate_t01(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    host = ToolHost()
    scenario_results: list[dict[str, Any]] = []
    passed_count = 0

    for sc in T01_SCENARIOS:
        loop_out = run_tool_agent_loop(
            client=client,
            host=host,
            user_prompt=sc.user_prompt,
            mock_turn_fn=_default_mock_turn_fn if client.provider == "mock" else None,
        )
        steps = loop_out["tool_steps"]
        saw_error = any(s["tool_response_to_model"].get("is_error") is True for s in steps)
        saw_success = any(s["tool_response_to_model"].get("is_error") is False for s in steps)
        final_lower = loop_out["final_answer"].lower()
        substrings_ok = all(sub.lower() in final_lower for sub in sc.expected_final_substrings)

        scenario_ok = (
            loop_out["completed"]
            and len(steps) >= 1
            and (saw_error == sc.expect_any_error)
            and (saw_success if sc.expect_recovery_success else not saw_success)
            and substrings_ok
        )
        if scenario_ok:
            passed_count += 1

        scenario_results.append(
            {
                "scenario_id": sc.scenario_id,
                "title": sc.title,
                "user_prompt": sc.user_prompt,
                "passed": scenario_ok,
                "rounds_used": loop_out["rounds_used"],
                "saw_is_error_true": saw_error,
                "saw_valid_tool_success": saw_success,
                "tool_steps": steps,
                "final_answer": loop_out["final_answer"],
            }
        )

    total = len(T01_SCENARIOS)
    pass_rate = round(passed_count / total, 4)
    gate_passed = pass_rate == 1.0

    summary = {
        "module": "T01_Tool_Schemas",
        "provider": client.provider,
        "model": client.model,
        "temperature": client.temperature,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "registered_mcp_schemas": host.export_mcp_tools(),
        "scenarios_total": total,
        "scenarios_passed": passed_count,
        "pass_rate": pass_rate,
        "evaluation_gateway_passed": gate_passed,
        "scenarios": scenario_results,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "t01_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "t01_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    mode_banner = (
        "> [!WARNING]\n> Report generated in `mock` mode. Run `python run_all.py --task t01 --mode real` before submitting.\n\n"
        if summary["provider"] == "mock"
        else ""
    )
    lines = [
        "# T01 · Tool Schemas — Tool Definitions, Host Validation & Execution Logs",
        "",
        mode_banner,
        "- **Code Definitions**: [tools.py](../src/t01_tool_schemas/tools.py) · [host.py](../src/t01_tool_schemas/host.py) · [run_t01.py](../src/t01_tool_schemas/run_t01.py)",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}` (`temperature={summary['temperature']}`)",
        f"- **Scenarios Passed**: **{summary['scenarios_passed']}/{summary['scenarios_total']} ({summary['pass_rate']*100:.1f}%)**",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. Registered MCP-Compatible Tool Schemas",
        "",
        "```json",
        json.dumps(summary["registered_mcp_schemas"], indent=2, ensure_ascii=False),
        "```",
        "",
        "## 2. Scenario Summary Table",
        "",
        "| Scenario | Description | Tool Calls | Saw `is_error: true` | Recovered / Valid Success | Verdict |",
        "|---|---|---:|---|---|---|",
    ]
    for sc in summary["scenarios"]:
        lines.append(
            f"| `{sc['scenario_id']}` | {sc['title']} | {len(sc['tool_steps'])} | "
            f"`{sc['saw_is_error_true']}` | `{sc['saw_valid_tool_success']}` | "
            f"**{'PASS' if sc['passed'] else 'FAIL'}** |"
        )

    lines.extend(["", "## 3. Full Step-by-Step Tool Call & Error Logs", ""])
    for sc in summary["scenarios"]:
        lines.append(f"### {sc['scenario_id']} — {sc['title']}")
        lines.append(f"- **User Prompt**: {sc['user_prompt']}")
        lines.append("")
        for step in sc["tool_steps"]:
            lines.append(
                f"#### Round {step['round']} (`{step['call_id']}`) — Model Proposed `{step['model_proposed_tool']}`"
            )
            lines.append("- **Model Proposed Arguments**:")
            lines.append("```json")
            lines.append(json.dumps(step["model_proposed_args"], indent=2, ensure_ascii=False))
            lines.append("```")
            lines.append(
                f"- **Host Gatekeeper**: `schema_valid={step['host_validation_passed']}`, "
                f"`handler_executed={step['handler_executed']}`"
            )
            lines.append("- **Host Response Returned to Model**:")
            lines.append("```json")
            lines.append(json.dumps(step["tool_response_to_model"], indent=2, ensure_ascii=False))
            lines.append("```")
        lines.append(f"- **Final Assistant Answer**: {sc['final_answer']}")
        lines.append("")
    return "\n".join(lines)


def _print_live_trace(user_prompt: str, loop_out: dict[str, Any], model_label: str) -> None:
    print("\n" + "=" * 76)
    print(f"[Model] {model_label}")
    print(f"[User ] {user_prompt}")
    print("-" * 76)
    if not loop_out["tool_steps"]:
        print("  (Model answered directly without proposing any tool call)")
    for step in loop_out["tool_steps"]:
        print(
            f"  [Round {step['round']} | {step['call_id']}] Model proposed tool: {step['model_proposed_tool']}"
        )
        print(f"    Proposed args : {json.dumps(step['model_proposed_args'], ensure_ascii=False)}")
        print(
            f"    Host check    : schema_valid={step['host_validation_passed']} | "
            f"handler_executed={step['handler_executed']}"
        )
        print(
            f"    Host response : {json.dumps(step['tool_response_to_model'], ensure_ascii=False)}"
        )
    print("-" * 76)
    print(f"[Assistant]\n{loop_out['final_answer']}")
    print("=" * 76 + "\n")


def main(mode: str = "real") -> dict[str, Any]:
    client = LLMClient(provider="mock") if mode == "mock" else LLMClient()
    return evaluate_t01(client)


if __name__ == "__main__":
    import argparse
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Run T01 Tool Schemas evaluation or test live prompts with Gemini."
    )
    parser.add_argument("--mode", choices=["real", "mock"], default="real")
    parser.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Run a single custom prompt against the live model + ToolHost and print step-by-step trace.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Start an interactive CLI loop to type your own prompts and watch Model <-> ToolHost live.",
    )
    args = parser.parse_args()

    if args.prompt or args.interactive:
        live_client = LLMClient(provider="mock") if args.mode == "mock" else LLMClient()
        live_host = ToolHost()
        label = f"{live_client.provider}/{live_client.model}"

        if args.prompt:
            out = run_tool_agent_loop(
                client=live_client,
                host=live_host,
                user_prompt=args.prompt,
                mock_turn_fn=_default_mock_turn_fn if live_client.provider == "mock" else None,
            )
            _print_live_trace(args.prompt, out, label)
            sys.exit(0)

        print(f"=== T01 Interactive Tool Playground ({label}) ===")
        print("Available issues in DB: L3AI-101, L3AI-102, L3AI-104, L3AI-105")
        print("Type a question (or 'exit' / 'quit' to stop).\n")
        while True:
            try:
                q = input("You > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye!")
                break
            if not q or q.lower() in ("exit", "quit", "q"):
                print("Bye!")
                break
            out = run_tool_agent_loop(
                client=live_client,
                host=live_host,
                user_prompt=q,
                mock_turn_fn=_default_mock_turn_fn if live_client.provider == "mock" else None,
            )
            _print_live_trace(q, out, label)
        sys.exit(0)

    res = main(mode=args.mode)
    print(
        f"[T01] Passed: {res['scenarios_passed']}/{res['scenarios_total']} "
        f"| Gate: {'PASS' if res['evaluation_gateway_passed'] else 'FAIL'}"
    )
