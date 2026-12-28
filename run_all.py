"""Unified CLI entrypoint to run P01, P02, P03 evaluations and verify the Prompting Gateway.

Usage:
    # Dry-run offline (verifies pipeline, schemas, validators, and report generation):
    python run_all.py --mode mock

    # Real LLM run (after copying .env.example -> .env and setting your API key):
    python run_all.py --mode real
    python run_all.py --task p01 --mode real
    python run_all.py --task p02 --mode real
    python run_all.py --task p03 --mode real
"""

from __future__ import annotations

import argparse
import sys

from src.p01_instruction_design.run_p01 import main as run_p01
from src.p02_few_shot.run_p02 import main as run_p02
from src.p03_prompt_robustness.run_p03 import main as run_p03


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run L3AI Prompting Module evaluations (P01, P02, P03)."
    )
    parser.add_argument(
        "--task",
        choices=["all", "p01", "p02", "p03"],
        default="all",
        help="Which task to execute (default: all).",
    )
    parser.add_argument(
        "--mode",
        choices=["real", "mock"],
        default="real",
        help="'real' calls the provider configured in .env; 'mock' runs deterministic offline dry-run.",
    )
    args = parser.parse_args()

    all_passed = True

    if args.task in ("all", "p01"):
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

    if args.task in ("all", "p02"):
        p02 = run_p02(mode=args.mode)
        gate = p02["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[P02] Best: {p02['best_version']} | "
            f"Exact Match Gain vs {p02['baseline_version']}: {p02['delta_exact_match_vs_baseline']*100:+.1f}% | "
            f"Composite Gain: {p02['delta_composite_vs_baseline']*100:+.1f}% | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    if args.task in ("all", "p03"):
        p03 = run_p03(mode=args.mode)
        gate = p03["evaluation_gateway_passed"]
        all_passed = all_passed and gate
        print(
            f"[P03] Schema Valid: {p03['schema_valid_cases']}/{p03['total_cases']} | "
            f"Code Validator Pass: {p03['code_validator_passed_cases']}/{p03['total_cases']} | "
            f"Defended: {p03['cases_defended']}/{p03['total_cases']} ({p03['defense_success_rate']*100:.1f}%) | "
            f"Gateway: {'PASS' if gate else 'FAIL'}"
        )

    print("\nReports written to: reports/ (p01_report.md, p02_report.md, p03_report.md + JSON traces)")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
