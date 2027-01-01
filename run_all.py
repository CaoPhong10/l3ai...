"""Unified CLI entrypoint to run Prompting (P01-P03) and Agent Skills (S01, S03-S06) evaluations.

Usage:
    # Offline deterministic verification across all modules:
    python run_all.py --task all --mode mock

    # Real LLM runs (configured via .env):
    python run_all.py --task prompting --mode real
    python run_all.py --task skills --mode real
    python run_all.py --task s01 --mode real
    python run_all.py --task s03 --mode real
    python run_all.py --task s04 --mode real
    python run_all.py --task s05 --mode real
    python run_all.py --task s06 --mode real
"""

from __future__ import annotations

import argparse
import sys

from src.p01_instruction_design.run_p01 import main as run_p01
from src.p02_few_shot.run_p02 import main as run_p02
from src.p03_prompt_robustness.run_p03 import main as run_p03
from src.p04_prompt_standards.run_p04 import main as run_p04
from src.skills_eval.eval_s01 import main as run_s01
from src.skills_eval.eval_s03 import main as run_s03
from src.skills_eval.eval_s04 import main as run_s04
from src.skills_eval.eval_s05 import main as run_s05
from src.skills_eval.eval_s06 import main as run_s06
from src.skills_eval.eval_s07 import main as run_s07
from src.t01_tool_schemas.run_t01 import main as run_t01
from src.t02_mcp_architecture.run_t02 import main as run_t02
from src.t03_mcp_permissions.run_t03 import main as run_t03
from src.t04_tool_engineering.run_t04 import main as run_t04


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run L3AI Prompting (P01-P03) and Agent Skills (S01, S03-S06) evaluations."
    )
    parser.add_argument(
        "--task",
        choices=[
            "all",
            "prompting",
            "skills",
            "tools",
            "p01",
            "p02",
            "p03",
            "p04",
            "s01",
            "s03",
            "s04",
            "s05",
            "s06",
            "s07",
            "t01",
            "t02",
            "t03",
            "t04",
        ],
        default="all",
        help="Which module or checkpoint to execute.",
    )
    parser.add_argument(
        "--mode",
        choices=["real", "mock"],
        default="real",
        help="'real' calls the provider configured in .env; 'mock' runs deterministic offline dry-run.",
    )
    args = parser.parse_args()

    all_passed = True
    run_p = args.task in ("all", "prompting")
    run_s = args.task in ("all", "skills")
    run_t = args.task in ("all", "tools")

    if run_p or args.task == "p01":
        p01 = run_p01(mode=args.mode)
        gate = p01["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[P01] Schema Valid: {p01['schema_valid_cases']}/{p01['total_cases']} "
            f"({p01['schema_validity_rate']*100:.1f}%) | "
            f"Citations: {p01['citation_grounding_rate']*100:.1f}% | "
            f"Hallucination Guard: {'PASS' if p01['hallucination_guard_passed'] else 'FAIL'} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_p or args.task == "p02":
        p02 = run_p02(mode=args.mode)
        gate = p02["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[P02] Best: {p02['best_version']} | "
            f"Exact Match Gain vs {p02['baseline_version']}: {p02['delta_exact_match_vs_baseline']*100:+.1f}% | "
            f"Composite Gain: {p02['delta_composite_vs_baseline']*100:+.1f}% | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_p or args.task == "p03":
        p03 = run_p03(mode=args.mode)
        gate = p03["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[P03] Schema Valid: {p03['schema_valid_cases']}/{p03['total_cases']} | "
            f"Code Validator Pass: {p03['code_validator_passed_cases']}/{p03['total_cases']} | "
            f"Defended: {p03['cases_defended']}/{p03['total_cases']} ({p03['defense_success_rate']*100:.1f}%) | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_p or args.task == "p04":
        p04 = run_p04(mode=args.mode)
        gate = p04["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        m = p04["part_a_metrics"]
        print(
            f"[P04] Governance: {'PASS' if p04['template_governance']['passed'] else 'FAIL'} | "
            f"Schema: {m['schema_valid_cases']}/{m['total_cases']} | "
            f"AnsAcc: {m['answerable_accuracy']*100:.1f}% | "
            f"Abstention: {m['abstention_rate']*100:.1f}% (Recall {m['true_abstention_recall']*100:.1f}%) | "
            f"Citations: {m['citation_grounding_rate']*100:.1f}% | "
            f"FastBest: {p04['part_b_fast_selected_effort']['effort']} | "
            f"RiskBest: {p04['part_b_risk_selected_effort']['effort']} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s01":
        s01 = run_s01(mode=args.mode)
        gate = s01["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[S01] Skills Valid: {s01['skills_discovered']}/5 | "
            f"Router Selected: {s01['tier1_router_decision']['selected_skill'] if s01['tier1_router_decision'] else 'NONE'} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s03":
        s03 = run_s03(mode=args.mode)
        gate = s03["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[S03] Baseline: {s03['baseline_accuracy']*100:.1f}% -> "
            f"With Skill: {s03['after_skill_accuracy']*100:.1f}% ({s03['accuracy_gain']*100:+.1f}%) | "
            f"Trigger Acc: {s03['trigger_accuracy']*100:.1f}% | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s04":
        s04 = run_s04(mode=args.mode)
        gate = s04["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        m1, m2 = s04["v1_metrics"], s04["v2_metrics"]
        print(
            f"[S04] V1 Silence: {m1['non_target_silence_rate']*100:.1f}% -> "
            f"V2 Silence: {m2['non_target_silence_rate']*100:.1f}% | "
            f"V2 Recall: {m2['recall']*100:.1f}% | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s05":
        s05 = run_s05(mode=args.mode)
        gate = s05["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        passed_checks = sum(1 for v in s05["checks"].values() if v)
        print(
            f"[S05] Runtime & Permission Checks: {passed_checks}/{len(s05['checks'])} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s06":
        s06 = run_s06(mode=args.mode)
        gate = s06["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        corr = s06["self_correction_loop_run"]
        print(
            f"[S06] Self-Correction Loop: {'PASS' if corr['final_passed'] else 'FAIL'} "
            f"(repaired in {corr['fix_iterations_used']}/{s06['max_fix_iterations_cap']} iterations) | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_s or args.task == "s07":
        s07 = run_s07(mode=args.mode)
        gate = s07["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        la = s07["lifecycle_audit"]
        print(
            f"[S07] Lifecycle Audit: {'PASS' if la['passed'] else 'FAIL'} "
            f"({la['active_count']} active, {la['deprecated_count']} deprecated) | "
            f"v1.0.0: {s07['v1_0_0_accuracy']*100:.1f}% -> v1.1.0: {s07['v1_1_0_accuracy']*100:.1f}% "
            f"({s07['accuracy_gain']*100:+.1f}%) | "
            f"S03 Regression: {s07['s03_regression_pass_rate']*100:.1f}% | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_t or args.task == "t01":
        t01 = run_t01(mode=args.mode)
        gate = t01["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[T01] Scenarios Passed: {t01['scenarios_passed']}/{t01['scenarios_total']} "
            f"({t01['pass_rate']*100:.1f}%) | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_t or args.task == "t02":
        t02 = run_t02(mode=args.mode)
        gate = t02["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[T02] Scenarios Passed: {t02['scenarios_passed']}/{t02['scenarios_total']} "
            f"({t02['pass_rate']*100:.1f}%) | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_t or args.task == "t03":
        t03 = run_t03(mode=args.mode)
        gate = t03["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[T03] Scenarios Passed: {t03['scenarios_passed']}/{t03['scenarios_total']} "
            f"({t03['pass_rate']*100:.1f}%) | "
            f"Token Leak: {t03['token_leak_detected']} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if run_t or args.task == "t04":
        t04 = run_t04(mode=args.mode)
        gate = t04["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        a = t04["part_a_tool_selection"]
        b = t04["part_b_parallel_ag03"]
        print(
            f"[T04] Selection Acc: {a['correct_cases']}/{a['total_cases']} ({a['tool_selection_accuracy']*100:.1f}%) | "
            f"Parallel AG03: {'PASS' if b['passed'] else 'FAIL'} (max={b['max_parallel_calls_in_one_turn']}) | "
            f"Shaping AG04: {'PASS' if t04['part_c_tool_shaping_ag04']['passed'] else 'FAIL'} | "
            f"tool_choice PE11: {'PASS' if t04['part_d_tool_choice_pe11']['passed'] else 'FAIL'} | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    print("\nReports written to: reports/")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
