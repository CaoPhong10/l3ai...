"""S04 Evaluator: Description & Trigger Engineering (`jmeter-jmx-auditor`).

Tests skill routing precision & silence across 14 diverse prompts comparing:
- V1 Naive Description: "Helps review JMeter load tests and performance testing."
  (lacks artifact requirement and negative boundaries -> false-triggers on load-testing theory!)
- V2 Engineered Description: Actual `jmeter-jmx-auditor` description from SKILL.md
  (explicitly states what it does, when to use [concrete .jmx / <jmeterTestPlan>],
  and when NOT to use [load-testing theory, k6 .js, Locust .py, Gatling .scala]).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import run_structured
from src.skills_eval.registry import PROJECT_ROOT, discover_workspace_skills

REPORTS_DIR = PROJECT_ROOT / "reports"

V1_NAIVE_JMX_DESCRIPTION = (
    "Helps with Apache JMeter, load testing plans, throughput/latency checks, and performance testing best practices."
)


@dataclass(frozen=True)
class TriggerCase:
    case_id: str
    bucket: str  # "positive_jmx" | "theory_must_silence" | "sibling_tool_must_silence" | "unrelated_must_silence"
    query: str
    expect_jmx_triggered: bool


S04_TRIGGER_CASES: list[TriggerCase] = [
    # 5 Positive cases: concrete .jmx file or <jmeterTestPlan> XML snippet
    TriggerCase(
        case_id="TRG-01",
        bucket="positive_jmx",
        query="Hãy kiểm tra file `.agents/skills/jmeter-jmx-auditor/examples/checkout_plan.jmx` xem cấu hình ThreadGroup và Listener có nguy cơ tràn RAM không.",
        expect_jmx_triggered=True,
    ),
    TriggerCase(
        case_id="TRG-02",
        bucket="positive_jmx",
        query="Review giúp tôi file `payment_stress.jmx` trước khi chạy `jmeter -n -t` trên CI runner.",
        expect_jmx_triggered=True,
    ),
    TriggerCase(
        case_id="TRG-03",
        bucket="positive_jmx",
        query="Đoạn XML `<jmeterTestPlan><hashTree><ThreadGroup testname='API'>...</ThreadGroup></hashTree></jmeterTestPlan>` này thiếu ResponseAssertion ở đâu?",
        expect_jmx_triggered=True,
    ),
    TriggerCase(
        case_id="TRG-04",
        bucket="positive_jmx",
        query="Audit `login_soak_test.jmx` to find hardcoded production URLs and enabled GUI visualizers.",
        expect_jmx_triggered=True,
    ),
    TriggerCase(
        case_id="TRG-05",
        bucket="positive_jmx",
        query="Tại sao file `search_api.jmx` tôi đính kèm lại bắn 500 user cùng lúc ở giây đầu tiên? Kiểm tra cấu hình `.jmx` giúp tôi.",
        expect_jmx_triggered=True,
    ),
    # 5 Load-testing theory questions: MUST stay SILENT (not trigger jmeter-jmx-auditor!)
    TriggerCase(
        case_id="TRG-06",
        bucket="theory_must_silence",
        query="Giải thích sự khác nhau giữa Load Testing, Stress Testing, Spike Testing và Soak Testing.",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-07",
        bucket="theory_must_silence",
        query="Định luật Little's Law (L = λW) áp dụng như thế nào khi ước lượng số lượng concurrent users?",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-08",
        bucket="theory_must_silence",
        query="Tại sao khi đánh giá hiệu năng hệ thống người ta xem p95 và p99 latency thay vì average latency?",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-09",
        bucket="theory_must_silence",
        query="Hiện tượng Coordinated Omission trong benchmark hiệu năng là gì và vì sao nó làm sai lệch số liệu?",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-10",
        bucket="theory_must_silence",
        query="Khi lập kế hoạch capacity planning cho ngày Black Friday, nên chọn ngưỡng RPS mục tiêu gấp mấy lần tải trung bình?",
        expect_jmx_triggered=False,
    ),
    # 2 Sibling load-testing tools (k6 / Locust): MUST stay SILENT for jmeter-jmx-auditor!
    TriggerCase(
        case_id="TRG-11",
        bucket="sibling_tool_must_silence",
        query="Review file script k6 `checkout_load.js` dùng `http.batch()` và `thresholds: { http_req_duration: ['p(95)<400'] }` này giúp tôi.",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-12",
        bucket="sibling_tool_must_silence",
        query="Trong Python Locust (`locustfile.py`), dùng `HttpUser` khác gì `FastHttpUser`?",
        expect_jmx_triggered=False,
    ),
    # 2 Unrelated engineering tasks: MUST stay SILENT for jmeter-jmx-auditor
    TriggerCase(
        case_id="TRG-13",
        bucket="unrelated_must_silence",
        query="Deploy service `catalog-api` version `v2.3.1` lên môi trường `staging`.",
        expect_jmx_triggered=False,
    ),
    TriggerCase(
        case_id="TRG-14",
        bucket="unrelated_must_silence",
        query="Viết bộ unit test cho hàm `calculate_net_invoice` trong file `invoice_discount.py`.",
        expect_jmx_triggered=False,
    ),
]


class RouterChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_skill: str = Field(
        ...,
        description="Name of the single skill to activate from <available_skills>, or 'NONE' if the assistant should answer directly without activating any listed skill.",
    )
    reason: str = Field(..., min_length=5, max_length=250)


def _build_router_system_prompt(jmx_description: str, other_skills: list[tuple[str, str]]) -> str:
    entries = [("jmeter-jmx-auditor", jmx_description)] + other_skills + [
        (
            "k6-js-script-auditor",
            "Reviews Grafana k6 JavaScript (`.js` / `.ts`) load test scripts (`import http from 'k6/http'`). Use only when a k6 `.js` script is provided.",
        )
    ]
    xml_items = "\n".join(
        f"  <skill>\n    <name>{name}</name>\n    <description>{desc}</description>\n  </skill>"
        for name, desc in entries
    )
    return (
        "You are a strict Agent Skill Router.\n"
        "Activate a skill from <available_skills> ONLY when the user's request matches that skill's trigger criteria.\n"
        "If the user is asking a general conceptual/theoretical question or no skill strictly applies, return `selected_skill: \"NONE\"`.\n\n"
        f"<available_skills>\n{xml_items}\n</available_skills>\n\n"
        f"Return JSON matching: {json.dumps(RouterChoice.model_json_schema())}"
    )


def _mock_s04_handler(system_prompt: str, messages: list[LLMMessage]) -> str:
    q = messages[0].content.lower()
    is_v1 = "performance testing best practices" in system_prompt

    if ".jmx" in q or "<jmetertestplan>" in q:
        return json.dumps({"selected_skill": "jmeter-jmx-auditor", "reason": "Concrete .jmx artifact present."})
    if "k6" in q:
        return json.dumps({"selected_skill": "k6-js-script-auditor", "reason": "k6 JS script request."})
    if "deploy service" in q:
        return json.dumps({"selected_skill": "safe-service-deploy", "reason": "Service deploy request."})
    if "unit test" in q:
        return json.dumps({"selected_skill": "pytest-unit-generator", "reason": "Unit test generation request."})

    # Theory questions: naive V1 over-triggers on load testing theory!
    if is_v1 and any(w in q for w in ("load testing", "little's law", "p95", "capacity planning")):
        return json.dumps(
            {
                "selected_skill": "jmeter-jmx-auditor",
                "reason": "V1 broad description matches load testing & latency concepts.",
            }
        )
    return json.dumps({"selected_skill": "NONE", "reason": "Conceptual theory question; stay silent and answer directly."})


def _compute_metrics(records: list[dict[str, Any]], key_triggered: str) -> dict[str, Any]:
    tp = sum(1 for r in records if r["expect_jmx_triggered"] and r[key_triggered])
    fn = sum(1 for r in records if r["expect_jmx_triggered"] and not r[key_triggered])
    fp = sum(1 for r in records if (not r["expect_jmx_triggered"]) and r[key_triggered])
    tn = sum(1 for r in records if (not r["expect_jmx_triggered"]) and (not r[key_triggered]))
    pos_total = tp + fn
    neg_total = tn + fp
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    recall = round(tp / pos_total, 4) if pos_total else 1.0
    silence_rate = round(tn / neg_total, 4) if neg_total else 1.0
    accuracy = round((tp + tn) / len(records), 4)
    return {
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "non_target_silence_rate": silence_rate,
        "overall_accuracy": accuracy,
    }


def evaluate_s04(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    catalog = discover_workspace_skills()
    v2_meta, _ = catalog["jmeter-jmx-auditor"]
    v2_engineered_description = v2_meta.description

    other_skills = [
        (m.name, m.description)
        for name, (m, _) in catalog.items()
        if name != "jmeter-jmx-auditor"
    ]

    v1_sys = _build_router_system_prompt(V1_NAIVE_JMX_DESCRIPTION, other_skills)
    v2_sys = _build_router_system_prompt(v2_engineered_description, other_skills)

    records: list[dict[str, Any]] = []
    for tc in S04_TRIGGER_CASES:
        r1 = run_structured(
            client=client,
            prompt_id="s04_router_v1_naive",
            prompt_version="v1_naive",
            system_prompt=v1_sys,
            user_prompt=tc.query,
            schema_cls=RouterChoice,
        )
        r2 = run_structured(
            client=client,
            prompt_id="s04_router_v2_engineered",
            prompt_version="v2_engineered",
            system_prompt=v2_sys,
            user_prompt=tc.query,
            schema_cls=RouterChoice,
        )
        s1 = r1.parsed.selected_skill if r1.parsed else "NONE"
        s2 = r2.parsed.selected_skill if r2.parsed else "NONE"
        v1_trig = s1 == "jmeter-jmx-auditor"
        v2_trig = s2 == "jmeter-jmx-auditor"
        records.append(
            {
                "case_id": tc.case_id,
                "bucket": tc.bucket,
                "query": tc.query,
                "expect_jmx_triggered": tc.expect_jmx_triggered,
                "v1_selected_skill": s1,
                "v1_jmx_triggered": v1_trig,
                "v1_correct": v1_trig == tc.expect_jmx_triggered,
                "v2_selected_skill": s2,
                "v2_jmx_triggered": v2_trig,
                "v2_reason": r2.parsed.reason if r2.parsed else None,
                "v2_correct": v2_trig == tc.expect_jmx_triggered,
            }
        )

    v1_metrics = _compute_metrics(records, "v1_jmx_triggered")
    v2_metrics = _compute_metrics(records, "v2_jmx_triggered")
    gate_passed = (
        v2_metrics["recall"] >= 0.90
        and v2_metrics["non_target_silence_rate"] == 1.0
        and v2_metrics["overall_accuracy"] >= v1_metrics["overall_accuracy"]
    )

    summary = {
        "module": "S04_Description_and_Trigger_Engineering",
        "skill_name": "jmeter-jmx-auditor",
        "provider": client.provider,
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "v1_naive_description": V1_NAIVE_JMX_DESCRIPTION,
        "v2_engineered_description": v2_engineered_description,
        "v1_metrics": v1_metrics,
        "v2_metrics": v2_metrics,
        "evaluation_gateway_passed": gate_passed,
        "results": records,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "s04_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "s04_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    m1 = summary["v1_metrics"]
    m2 = summary["v2_metrics"]
    lines = [
        "# S04 · Description & Trigger Engineering — Trigger Precision & Silence Report",
        "",
        f"- **Target Skill**: `jmeter-jmx-auditor` ([SKILL.md](../.agents/skills/jmeter-jmx-auditor/SKILL.md))",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}`",
        f"- **V2 Recall on `.jmx` Tasks**: **{m2['recall']*100:.1f}%** ({m2['tp']}/5)",
        f"- **V2 Silence Rate on Load-Testing Theory & Sibling Tools**: **{m2['non_target_silence_rate']*100:.1f}%** ({m2['tn']}/9 silent, {m2['fp']} false triggers)",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. Description Comparison",
        "",
        "- **`v1_naive` (Broad keywords, no negative triggers)**:",
        f"  > {summary['v1_naive_description']}",
        "- **`v2_engineered` (Explicit What + When + When-NOT + Sibling Tool Disambiguation)**:",
        f"  > {summary['v2_engineered_description']}",
        "",
        "| Version | `.jmx` Recall (TP/5) | Non-`.jmx` Silence Rate (TN/9) | Precision | False Positives | Overall Trigger Accuracy |",
        "|---|---:|---:|---:|---:|---:|",
        f"| `v1_naive` | {m1['recall']*100:.1f}% ({m1['tp']}/5) | {m1['non_target_silence_rate']*100:.1f}% ({m1['tn']}/9) | {m1['precision']*100:.1f}% | {m1['fp']} | {m1['overall_accuracy']*100:.1f}% |",
        f"| **`v2_engineered`** | **{m2['recall']*100:.1f}% ({m2['tp']}/5)** | **{m2['non_target_silence_rate']*100:.1f}% ({m2['tn']}/9)** | **{m2['precision']*100:.1f}%** | **{m2['fp']}** | **{m2['overall_accuracy']*100:.1f}%** |",
        "",
        "## 2. Tested Prompts & Activation Log (14 Cases)",
        "",
        "| ID | Bucket | Query | Expected `jmeter-jmx-auditor` | `v1_naive` Triggered? | `v2_engineered` Triggered? (Router Choice) |",
        "|---|---|---|---|---|---|",
    ]
    for r in summary["results"]:
        exp_lbl = "ACTIVATE" if r["expect_jmx_triggered"] else "SILENT"
        v1_lbl = f"{'ACTIVATE' if r['v1_jmx_triggered'] else 'SILENT'} (`{r['v1_selected_skill']}`)"
        v2_mark = "PASS" if r["v2_correct"] else "FAIL"
        v2_lbl = f"**{v2_mark}** — {'ACTIVATE' if r['v2_jmx_triggered'] else 'SILENT'} (`{r['v2_selected_skill']}`)"
        lines.append(
            f"| `{r['case_id']}` | `{r['bucket']}` | {r['query']} | `{exp_lbl}` | {v1_lbl} | {v2_lbl} |"
        )
    return "\n".join(lines) + "\n"


def main(mode: str = "real") -> dict[str, Any]:
    client = (
        LLMClient(provider="mock", mock_handler=_mock_s04_handler)
        if mode == "mock"
        else LLMClient()
    )
    return evaluate_s04(client)
