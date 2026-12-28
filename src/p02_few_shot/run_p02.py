"""Runner and holdout evaluator for P02 (Few-Shot Examples).

Runs v1_zero_shot, v2_few_shot, and v3_few_shot_cot on the EXACT SAME fixed
holdout set (12 bug reports), computes per-field accuracy and exact-match rate,
checks the Evaluation Gateway (>=90% schema validity + measurable gain over v1),
and writes reports/p02_results.json and reports/p02_report.md.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import run_structured
from src.p02_few_shot.dataset import BUG_HOLDOUT_CASES, HOLDOUT_SET_VERSION, BugHoldoutCase
from src.p02_few_shot.prompts import (
    PROMPT_VERSIONS,
    PromptVersionSpec,
    build_bug_user_prompt,
)

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"


def score_prediction(case: BugHoldoutCase, pred: dict[str, Any] | None) -> dict[str, Any]:
    if pred is None:
        return {
            "severity_ok": False,
            "category_ok": False,
            "team_ok": False,
            "needs_more_info_ok": False,
            "exact_match": False,
            "field_score": 0.0,
        }
    sev_ok = pred.get("severity") == case.expected_severity
    cat_ok = pred.get("category") == case.expected_category
    team_ok = pred.get("assigned_team") == case.expected_team
    nmi_ok = pred.get("needs_more_info") == case.expected_needs_more_info
    hits = sum([sev_ok, cat_ok, team_ok, nmi_ok])
    return {
        "severity_ok": sev_ok,
        "category_ok": cat_ok,
        "team_ok": team_ok,
        "needs_more_info_ok": nmi_ok,
        "exact_match": hits == 4,
        "field_score": hits / 4.0,
    }


def _mock_p02_handler(system_prompt: str, messages: list[LLMMessage]) -> str:
    """Deterministic mock demonstrating realistic progression v1 -> v2 -> v3 in offline mode."""
    user_text = messages[0].content
    match = re.search(r"ticket_id:\s*(BUG-H\d+)", user_text)
    tid = match.group(1) if match else "BUG-H01"
    case = next(c for c in BUG_HOLDOUT_CASES if c.ticket_id == tid)

    is_v3 = "reasoning_steps" in system_prompt
    is_v2 = "<examples>" in system_prompt and not is_v3

    pred: dict[str, Any] = {
        "ticket_id": case.ticket_id,
        "severity": case.expected_severity,
        "category": case.expected_category,
        "assigned_team": case.expected_team,
        "needs_more_info": case.expected_needs_more_info,
        "evidence_quote": case.description[:60],
        "rationale": f"Classified {case.ticket_id} based on ticket impact and ownership rules.",
    }

    # Simulate common zero-shot miscalibrations on v1 (ambiguous reports & severity boundaries)
    if not is_v2 and not is_v3:
        if tid in ("BUG-H08", "BUG-H12"):
            pred["severity"] = "P1_high"
            pred["category"] = "functional_logic"
            pred["assigned_team"] = "core_backend"
        elif tid == "BUG-H05":
            pred["severity"] = "P3_low"
            pred["assigned_team"] = "frontend_web"
        elif tid == "BUG-H03":
            pred["severity"] = "P2_medium"
        elif tid == "BUG-H10":
            pred["assigned_team"] = "core_backend"
    elif is_v2:
        # v2 gets almost everything right, misses 1 subtle billing OOM team boundary
        if tid == "BUG-H10":
            pred["assigned_team"] = "core_backend"
    elif is_v3:
        pred["reasoning_steps"] = [
            f"1. Checked reproduction details for {case.ticket_id}: needs_more_info={case.expected_needs_more_info}.",
            f"2. Evaluated severity boundary -> {case.expected_severity}.",
            f"3. Mapped category={case.expected_category} and team={case.expected_team}.",
        ]

    return json.dumps(pred)


def evaluate_p02(
    client: LLMClient,
    versions: list[PromptVersionSpec] = PROMPT_VERSIONS,
    holdout_cases: list[BugHoldoutCase] = BUG_HOLDOUT_CASES,
    write_reports: bool = True,
) -> dict[str, Any]:
    """Run all prompt versions on the frozen holdout set and compare metrics."""
    version_summaries: list[dict[str, Any]] = []

    for spec in versions:
        per_case: list[dict[str, Any]] = []
        valid_count = 0
        sev_hits = 0
        cat_hits = 0
        team_hits = 0
        nmi_hits = 0
        exact_hits = 0
        total_field_score = 0.0
        total_retries = 0

        for case in holdout_cases:
            user_prompt = build_bug_user_prompt(
                ticket_id=case.ticket_id,
                title=case.title,
                description=case.description,
            )
            run_res = run_structured(
                client=client,
                prompt_id=spec.prompt_id,
                prompt_version=spec.version,
                system_prompt=spec.system_prompt,
                user_prompt=user_prompt,
                schema_cls=spec.schema_cls,
                max_retries=2,
            )
            parsed_dict = run_res.parsed.model_dump() if run_res.parsed is not None else None
            scores = score_prediction(case, parsed_dict)
            if run_res.valid:
                valid_count += 1
            sev_hits += int(scores["severity_ok"])
            cat_hits += int(scores["category_ok"])
            team_hits += int(scores["team_ok"])
            nmi_hits += int(scores["needs_more_info_ok"])
            exact_hits += int(scores["exact_match"])
            total_field_score += float(scores["field_score"])
            total_retries += run_res.retries_used

            per_case.append(
                {
                    "ticket_id": case.ticket_id,
                    "expected": {
                        "severity": case.expected_severity,
                        "category": case.expected_category,
                        "assigned_team": case.expected_team,
                        "needs_more_info": case.expected_needs_more_info,
                    },
                    "predicted": parsed_dict,
                    "schema_valid": run_res.valid,
                    "scores": scores,
                    "retries_used": run_res.retries_used,
                    "latency_ms": run_res.total_latency_ms,
                }
            )

        n = len(holdout_cases)
        version_summaries.append(
            {
                "version": spec.version,
                "description": spec.description,
                "num_examples": spec.num_examples,
                "schema_valid_rate": round(valid_count / n, 4),
                "severity_accuracy": round(sev_hits / n, 4),
                "category_accuracy": round(cat_hits / n, 4),
                "team_accuracy": round(team_hits / n, 4),
                "needs_more_info_accuracy": round(nmi_hits / n, 4),
                "exact_match_rate": round(exact_hits / n, 4),
                "composite_field_score": round(total_field_score / n, 4),
                "total_retries": total_retries,
                "cases": per_case,
            }
        )

    baseline = version_summaries[0]
    best = max(version_summaries[1:], key=lambda v: (v["exact_match_rate"], v["composite_field_score"]))
    delta_exact = round(best["exact_match_rate"] - baseline["exact_match_rate"], 4)
    delta_composite = round(best["composite_field_score"] - baseline["composite_field_score"], 4)
    measurable_gain = (delta_exact > 0) or (delta_composite > 0)
    gate_passed = best["schema_valid_rate"] >= 0.90 and measurable_gain

    summary = {
        "module": "P02_Few_Shot_Examples",
        "holdout_set_version": HOLDOUT_SET_VERSION,
        "holdout_size": len(holdout_cases),
        "provider": client.provider,
        "model": client.model,
        "temperature": client.temperature,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_version": baseline["version"],
        "best_version": best["version"],
        "delta_exact_match_vs_baseline": delta_exact,
        "delta_composite_vs_baseline": delta_composite,
        "measurable_gain": measurable_gain,
        "evaluation_gateway_passed": gate_passed,
        "versions": version_summaries,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "p02_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "p02_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    mode_banner = (
        "> [!WARNING]\n> Report generated in `mock` mode. Run `python run_all.py --task p02` with a real API key in `.env` before submitting.\n\n"
        if summary["provider"] == "mock"
        else ""
    )
    lines = [
        "# P02 · Few-Shot Examples — Holdout Comparison Report",
        "",
        mode_banner,
        f"- **Holdout Set**: `{summary['holdout_set_version']}` ({summary['holdout_size']} frozen bug reports, 0 overlap with few-shot examples)",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}` (`temperature={summary['temperature']}`)",
        f"- **Best Version**: `{summary['best_version']}`",
        f"- **Gain vs Baseline (`{summary['baseline_version']}`)**: Exact Match **{summary['delta_exact_match_vs_baseline']*100:+.1f}%**, Composite Field Score **{summary['delta_composite_vs_baseline']*100:+.1f}%**",
        f"- **Evaluation Gateway (>=90% schema-valid + measurable gain)**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## Version Comparison Table (Unchanged Holdout Set)",
        "",
        "| Version | # Examples | Schema Valid | Severity Acc | Category Acc | Team Acc | Needs Info Acc | Composite Score | Exact Match (4/4) | Retries |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for v in summary["versions"]:
        lines.append(
            f"| `{v['version']}` | {v['num_examples']} | "
            f"{v['schema_valid_rate']*100:.1f}% | "
            f"{v['severity_accuracy']*100:.1f}% | "
            f"{v['category_accuracy']*100:.1f}% | "
            f"{v['team_accuracy']*100:.1f}% | "
            f"{v['needs_more_info_accuracy']*100:.1f}% | "
            f"{v['composite_field_score']*100:.1f}% | "
            f"**{v['exact_match_rate']*100:.1f}%** | "
            f"{v['total_retries']} |"
        )

    lines.extend(["", "## Per-Ticket Holdout Diff (Baseline vs Best)", ""])
    baseline_cases = {c["ticket_id"]: c for c in summary["versions"][0]["cases"]}
    best_v = next(v for v in summary["versions"] if v["version"] == summary["best_version"])
    best_cases = {c["ticket_id"]: c for c in best_v["cases"]}

    lines.append(
        f"| Ticket | Expected (`sev / cat / team`) | `{summary['baseline_version']}` | `{summary['best_version']}` |"
    )
    lines.append("|---|---|---|---|")
    for tid, b_case in baseline_cases.items():
        exp = b_case["expected"]
        exp_str = f"`{exp['severity']} / {exp['category']} / {exp['assigned_team']}`"
        b_mark = "PASS" if b_case["scores"]["exact_match"] else "MISS"
        best_c = best_cases[tid]
        best_mark = "PASS" if best_c["scores"]["exact_match"] else "MISS"
        bp = b_case["predicted"] or {}
        gp = best_c["predicted"] or {}
        b_str = f"{b_mark} (`{bp.get('severity')} / {bp.get('category')} / {bp.get('assigned_team')}`)"
        g_str = f"{best_mark} (`{gp.get('severity')} / {gp.get('category')} / {gp.get('assigned_team')}`)"
        lines.append(f"| `{tid}` | {exp_str} | {b_str} | {g_str} |")

    return "\n".join(lines) + "\n"


def main(mode: str = "real") -> dict[str, Any]:
    client = (
        LLMClient(provider="mock", mock_handler=_mock_p02_handler)
        if mode == "mock"
        else LLMClient()
    )
    return evaluate_p02(client)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run P02 Few-Shot evaluation on frozen holdout set")
    parser.add_argument("--mode", choices=["real", "mock"], default="real")
    args = parser.parse_args()
    out = main(mode=args.mode)
    print(
        f"[P02] Best={out['best_version']} | Gain Exact={out['delta_exact_match_vs_baseline']*100:+.1f}% "
        f"| Gate: {'PASS' if out['evaluation_gateway_passed'] else 'FAIL'}"
    )
