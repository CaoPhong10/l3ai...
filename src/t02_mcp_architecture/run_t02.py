"""T02 Evaluator & Interactive Wire-Trace Runner (`stdio` & `Streamable HTTP`).

Verifies and logs 4 end-to-end MCP scenarios:
1. `T02-S1` (MCP Protocol & All 3 Primitives over `stdio`):
   Spawns `server.py --transport stdio` as a separate subprocess, completes JSON-RPC
   `initialize`, discovers `tools/list` (2 tools), reads `resources/read` (2 URIs),
   and renders `prompts/get` (`blocker_standup_digest`).
2. `T02-S2` (End-to-End Host -> StdioClient -> MCPServer Keyword Search with Gemini):
   User asks to search issues related to `Redis` -> Gemini proposes `search_issues` ->
   `StdioMCPClient` sends JSON-RPC `tools/call` to `server.py` -> Gemini summarizes `L3AI-102`.
3. `T02-S3` (User Prompt Template + Attached SLA Resource + MCP Search):
   Host fetches MCP Prompt `blocker_standup_digest(project_key='L3AI')` and attaches
   MCP Resource `issue://guides/triage-sla`, then runs Gemini + `search_issues(status='BLOCKED')`
   to produce an SLA-aware blocker standup report (`L3AI-102`, `P0`, `4h` SLA).
4. `T02-S4` (Streamable HTTP Transport Parity `POST /mcp` + `Mcp-Session-Id`):
   Starts `StreamableHTTPMCPServer` on an ephemeral localhost port (`127.0.0.1:0`),
   connects `StreamableHTTPMCPClient`, verifies `Mcp-Session-Id` issuance, and executes
   live Gemini + HTTP MCP search for `schema` (`L3AI-101`, `L3AI-104`).

CLI Modes for Hands-On Demo & Screenshot/Video:
- `python -m src.t02_mcp_architecture.run_t02 --demo-wire`
- `python -m src.t02_mcp_architecture.run_t02 --interactive`
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.core.llm_client import LLMClient
from src.t02_mcp_architecture.client import StdioMCPClient, StreamableHTTPMCPClient, WireEvent
from src.t02_mcp_architecture.host_app import MCPHostApp
from src.t02_mcp_architecture.server import StreamableHTTPMCPServer

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_ROOT / "reports"


def _mock_t02_turn(contents: list[dict[str, Any]]) -> dict[str, Any]:
    first_text = contents[0]["parts"][0]["text"]
    has_tool_resp = any(
        any("functionResponse" in p for p in c.get("parts", [])) for c in contents
    )
    if not has_tool_resp:
        if "Redis" in first_text or "redis" in first_text:
            return {
                "role": "model",
                "parts": [{"functionCall": {"name": "search_issues", "args": {"query": "redis"}}}],
            }
        if "BLOCKED" in first_text:
            return {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "search_issues", "args": {"status": "BLOCKED"}}}
                ],
            }
        return {
            "role": "model",
            "parts": [{"functionCall": {"name": "search_issues", "args": {"query": "schema"}}}],
        }

    if "Redis" in first_text or "redis" in first_text:
        return {
            "role": "model",
            "parts": [
                {
                    "text": "Tìm thấy 1 issue liên quan đến Redis: `L3AI-102` (BLOCKED, P0), phụ trách bởi `linh.nguyen` — đang chờ firewall rule `CHG-4910`."
                }
            ],
        }
    if "BLOCKED" in first_text:
        return {
            "role": "model",
            "parts": [
                {
                    "text": "Báo cáo Standup Blocker: `L3AI-102` (P0 - SLA phản hồi 15m, xử lý trong 4h) do `linh.nguyen` phụ trách đang bị chặn bởi `CHG-4910`."
                }
            ],
        }
    return {
        "role": "model",
        "parts": [
            {
                "text": "Qua Streamable HTTP MCP (`/mcp`), tìm thấy 2 issue liên quan đến `schema`: `L3AI-101` (DONE) và `L3AI-104` (IN_PROGRESS, `phong.cao`)."
            }
        ],
    }


def _serialize_wire(events: list[WireEvent], limit: int = 10) -> list[dict[str, Any]]:
    return [
        {
            "direction": e.direction,
            "transport": e.transport,
            "metadata": e.metadata,
            "payload": e.payload,
        }
        for e in events[:limit]
    ]


def evaluate_t02(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    mock_fn = _mock_t02_turn if client.provider == "mock" else None
    scenarios: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # T02-S1, S2, S3 over real `stdio` subprocess transport
    # ------------------------------------------------------------------
    with StdioMCPClient() as stdio_client:
        tools = stdio_client.list_tools()
        resources = stdio_client.list_resources()
        summary_res = stdio_client.read_resource("issue://projects/L3AI/summary")
        prompts = stdio_client.list_prompts()
        standup_prompt = stdio_client.get_prompt(
            "blocker_standup_digest", {"project_key": "L3AI"}
        )
        bad_call = stdio_client.call_tool("get_issue_status", {"issue_key": "bad_key"})

        s1_ok = (
            stdio_client.server_info.get("name") == "l3ai-issue-search-mcp"
            and {t["name"] for t in tools} == {"search_issues", "get_issue_status"}
            and len(resources) == 2
            and "total_issues" in summary_res[0]["text"]
            and len(prompts) == 1
            and bad_call.get("isError") is True
        )
        scenarios.append(
            {
                "scenario_id": "T02-S1",
                "transport": "stdio",
                "title": "Stdio Handshake & All 3 Primitives (`tools`, `resources`, `prompts` + `isError`)",
                "passed": s1_ok,
                "details": {
                    "server_info": stdio_client.server_info,
                    "discovered_tools": [t["name"] for t in tools],
                    "discovered_resources": [r["uri"] for r in resources],
                    "discovered_prompts": [p["name"] for p in prompts],
                    "invalid_call_returned_isError": bad_call.get("isError"),
                },
                "wire_sample": _serialize_wire(stdio_client.wire_log, limit=8),
            }
        )

        host_stdio = MCPHostApp(llm_client=client, mcp_client=stdio_client)

        # T02-S2: Keyword search via Gemini + Stdio MCP
        wire_start_s2 = len(stdio_client.wire_log)
        s2_out = host_stdio.run_query(
            user_prompt="Tìm các issue liên quan đến `redis` trong hệ thống và cho biết trạng thái, người phụ trách cùng lý do bị chặn (nếu có).",
            mock_turn_fn=mock_fn,
        )
        s2_ok = (
            s2_out["completed"]
            and len(s2_out["tool_steps"]) >= 1
            and "l3ai-102" in s2_out["final_answer"].lower()
            and "linh.nguyen" in s2_out["final_answer"].lower()
        )
        scenarios.append(
            {
                "scenario_id": "T02-S2",
                "transport": "stdio",
                "title": "Gemini Host -> StdioMCPClient -> MCPServer (`search_issues` keyword='redis')",
                "passed": s2_ok,
                "tool_steps": s2_out["tool_steps"],
                "final_answer": s2_out["final_answer"],
                "wire_sample": _serialize_wire(stdio_client.wire_log[wire_start_s2:], limit=6),
            }
        )

        # T02-S3: Combine MCP Prompt + MCP Resource + MCP Tool
        wire_start_s3 = len(stdio_client.wire_log)
        rendered_prompt_text = standup_prompt["messages"][0]["content"]["text"]
        s3_out = host_stdio.run_query(
            user_prompt=rendered_prompt_text,
            attach_resource_uris=["issue://guides/triage-sla"],
            mock_turn_fn=mock_fn,
        )
        s3_ans_low = s3_out["final_answer"].lower()
        s3_ok = (
            s3_out["completed"]
            and len(s3_out["attached_resources"]) == 1
            and "l3ai-102" in s3_ans_low
            and ("4h" in s3_ans_low or "15m" in s3_ans_low or "4 giờ" in s3_ans_low or "15 phút" in s3_ans_low)
        )
        scenarios.append(
            {
                "scenario_id": "T02-S3",
                "transport": "stdio",
                "title": "Combined Primitives — MCP Prompt + Attached SLA Resource + `search_issues(status='BLOCKED')`",
                "passed": s3_ok,
                "attached_resources": s3_out["attached_resources"],
                "tool_steps": s3_out["tool_steps"],
                "final_answer": s3_out["final_answer"],
                "wire_sample": _serialize_wire(stdio_client.wire_log[wire_start_s3:], limit=6),
            }
        )

    # ------------------------------------------------------------------
    # T02-S4: Streamable HTTP Transport (`POST /mcp` + `Mcp-Session-Id`)
    # ------------------------------------------------------------------
    http_server = StreamableHTTPMCPServer(host="127.0.0.1", port=0)
    endpoint = http_server.start_in_background()
    try:
        with StreamableHTTPMCPClient(endpoint_url=endpoint) as http_client:
            host_http = MCPHostApp(llm_client=client, mcp_client=http_client)
            s4_out = host_http.run_query(
                user_prompt="Tìm các issue có liên quan đến từ khóa `schema` và liệt kê mã kèm trạng thái của chúng.",
                mock_turn_fn=mock_fn,
            )
            s4_low = s4_out["final_answer"].lower()
            s4_ok = (
                bool(http_client.session_id)
                and s4_out["completed"]
                and "l3ai-101" in s4_low
                and "l3ai-104" in s4_low
            )
            scenarios.append(
                {
                    "scenario_id": "T02-S4",
                    "transport": "streamable-http",
                    "title": f"Streamable HTTP Transport Parity (`POST /mcp`, session_id issued) + Gemini Search",
                    "passed": s4_ok,
                    "session_id_assigned": bool(http_client.session_id),
                    "tool_steps": s4_out["tool_steps"],
                    "final_answer": s4_out["final_answer"],
                    "wire_sample": _serialize_wire(http_client.wire_log, limit=8),
                }
            )
    finally:
        http_server.shutdown()

    passed_count = sum(1 for s in scenarios if s["passed"])
    total = len(scenarios)
    pass_rate = round(passed_count / total, 4)

    summary = {
        "module": "T02_MCP_Architecture",
        "server_info": {"name": "l3ai-issue-search-mcp", "protocolVersion": "2025-03-26"},
        "provider": client.provider,
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scenarios_total": total,
        "scenarios_passed": passed_count,
        "pass_rate": pass_rate,
        "evaluation_gateway_passed": pass_rate == 1.0,
        "scenarios": scenarios,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "t02_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "t02_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# T02 · MCP Architecture — Host, Client, Server & Transport Verification",
        "",
        "- **MCP Server**: [server.py](../src/t02_mcp_architecture/server.py) (`stdio` & `Streamable HTTP /mcp`) · **MCP Client**: [client.py](../src/t02_mcp_architecture/client.py) · **MCP Host**: [host_app.py](../src/t02_mcp_architecture/host_app.py)",
        "- **Antigravity Plugin Bundle**: [.agents/plugins/issue-search-mcp/mcp_config.json](../.agents/plugins/issue-search-mcp/mcp_config.json)",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}`",
        f"- **Scenarios Passed**: **{summary['scenarios_passed']}/{summary['scenarios_total']} ({summary['pass_rate']*100:.1f}%)**",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. MCP Primitives Comparison (`Tools` vs `Resources` vs `Prompts`)",
        "",
        "| Primitive | Controlled By | Side Effects | Implemented in `l3ai-issue-search-mcp` |",
        "|---|---|---|---|",
        "| **`Tools`** | **Model (LLM)** decides when & with what args to call | May compute, search, or mutate external state | `search_issues(query, status, priority, assignee, limit)`, `get_issue_status(issue_key, include_comments)` |",
        "| **`Resources`** | **Application / Host** attaches URI data into context | Read-only data fetch (like HTTP `GET`) | `issue://projects/L3AI/summary` (JSON), `issue://guides/triage-sla` (Markdown) |",
        "| **`Prompts`** | **User** explicitly triggers (e.g., `/slash-command`) | Pure template rendering | `blocker_standup_digest(project_key)` |",
        "",
        "## 2. Transport Comparison (`stdio` vs `Streamable HTTP`)",
        "",
        "| Dimension | `stdio` (`stdin`/`stdout` child process) | `Streamable HTTP` (`POST /mcp` + `Mcp-Session-Id`) |",
        "|---|---|---|",
        "| **When to use** | Local IDE/desktop tools (Antigravity, Claude Desktop, local git/DB/filesystem helpers) | Shared team/cloud services, multi-user enterprise APIs, remote microservices |",
        "| **Process lifecycle** | 1 Client spawns 1 dedicated local child process | 1 central server handles many concurrent remote Clients |",
        "| **Network & Auth** | Zero open network ports; inherits local OS user permissions | Standard HTTPS, OAuth2 / Bearer tokens, API gateways, `Mcp-Session-Id` |",
        "| **Client dependency** | Host machine must have server runtime (`python`/`node`/binary) installed | Zero server runtime needed on client machine — only HTTP |",
        "",
        "## 3. End-to-End Verification Scenarios",
        "",
        "| ID | Transport | Scenario | Verdict |",
        "|---|---|---|---|",
    ]
    for sc in summary["scenarios"]:
        lines.append(
            f"| `{sc['scenario_id']}` | `{sc['transport']}` | {sc['title']} | **{'PASS' if sc['passed'] else 'FAIL'}** |"
        )

    lines.extend(["", "## 4. Captured JSON-RPC 2.0 Wire Logs & Host Responses", ""])
    for sc in summary["scenarios"]:
        lines.append(f"### {sc['scenario_id']} (`{sc['transport']}`) — {sc['title']}")
        if "final_answer" in sc:
            lines.append(f"- **Host Final Answer**: {sc['final_answer']}")
        lines.append("- **JSON-RPC Wire Sample (`-->` Client to Server, `<--` Server to Client)**:")
        lines.append("```json")
        lines.append(json.dumps(sc["wire_sample"], indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def run_demo_wire(mode: str = "real", query: str | None = None) -> None:
    """Print a clean, screenshot-ready Host -> Client -> Server JSON-RPC wire trace."""
    llm = LLMClient(provider="mock") if mode == "mock" else LLMClient()
    prompt = query or "Tìm các issue liên quan đến `redis` hoặc đang bị `BLOCKED` trong dự án L3AI và nêu rõ người phụ trách, SLA và lý do bị chặn."

    print("\n" + "=" * 80)
    print(f" T02 MCP LIVE WIRE DEMO  |  LLM: {llm.provider}/{llm.model}")
    print(" Architecture: MCPHostApp -> StdioMCPClient -> [JSON-RPC stdio] -> server.py")
    print("=" * 80)

    with StdioMCPClient() as mcp_client:
        host = MCPHostApp(llm_client=llm, mcp_client=mcp_client)
        out = host.run_query(
            user_prompt=prompt,
            attach_resource_uris=["issue://guides/triage-sla"],
            mock_turn_fn=_mock_t02_turn if llm.provider == "mock" else None,
        )

        print(f"\n[1] Connected to MCP Server: {mcp_client.server_info}")
        print("[2] JSON-RPC 2.0 Packets Exchanged Over Stdio Pipe:")
        for idx, ev in enumerate(mcp_client.wire_log, start=1):
            direction_lbl = "Client --> Server" if ev.direction == "-->" else "Server <-- Client"
            compact = json.dumps(ev.payload, ensure_ascii=False)
            if len(compact) > 220:
                compact = compact[:217] + "..."
            print(f"    #{idx:02d} [{direction_lbl}] {compact}")

        print("\n[3] User Query:")
        print(f"    {prompt}")
        print("\n[4] Final Answer from MCP Host (Gemini + MCP Tool + MCP SLA Resource):")
        print(out["final_answer"])
        print("=" * 80 + "\n")


def run_interactive(mode: str = "real") -> None:
    llm = LLMClient(provider="mock") if mode == "mock" else LLMClient()
    print(f"=== T02 Interactive MCP Host ({llm.provider}/{llm.model} + stdio server.py) ===")
    with StdioMCPClient() as mcp_client:
        print(f"Connected to MCP Server: {mcp_client.server_info}")
        print("Try asking: 'Tìm issue liên quan đến redis' or 'Có issue nào của phong.cao đang IN_PROGRESS không?'")
        print("Type 'exit' to quit.\n")
        host = MCPHostApp(llm_client=llm, mcp_client=mcp_client)
        while True:
            try:
                q = input("You > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye!")
                break
            if not q or q.lower() in ("exit", "quit", "q"):
                print("Bye!")
                break
            prev_len = len(mcp_client.wire_log)
            out = host.run_query(
                user_prompt=q,
                attach_resource_uris=["issue://guides/triage-sla"],
                mock_turn_fn=_mock_t02_turn if llm.provider == "mock" else None,
            )
            for ev in mcp_client.wire_log[prev_len:]:
                print(f"  [MCP {ev.direction}] {json.dumps(ev.payload, ensure_ascii=False)[:200]}")
            print(f"\nAssistant > {out['final_answer']}\n")


def main(mode: str = "real") -> dict[str, Any]:
    client = LLMClient(provider="mock") if mode == "mock" else LLMClient()
    return evaluate_t02(client)


if __name__ == "__main__":
    import argparse
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Run T02 MCP Architecture evaluation or live demo.")
    parser.add_argument("--mode", choices=["real", "mock"], default="real")
    parser.add_argument("--demo-wire", action="store_true", help="Run a visual JSON-RPC wire trace demo for screenshot/video.")
    parser.add_argument("--interactive", action="store_true", help="Interactive chat backed by spawned stdio MCP server.")
    parser.add_argument("--query", type=str, default=None, help="Optional custom query for --demo-wire.")
    args = parser.parse_args()

    if args.demo_wire:
        run_demo_wire(mode=args.mode, query=args.query)
        sys.exit(0)
    if args.interactive:
        run_interactive(mode=args.mode)
        sys.exit(0)

    res = main(mode=args.mode)
    print(
        f"[T02] Passed: {res['scenarios_passed']}/{res['scenarios_total']} "
        f"| Gate: {'PASS' if res['evaluation_gateway_passed'] else 'FAIL'}"
    )
