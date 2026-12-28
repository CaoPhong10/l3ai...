"""S06 Evaluator: Skill Instructions — Workflows & Bounded Feedback Loops (`pytest-unit-generator`).

Executes the ordered 5-step workflow in `.agents/skills/pytest-unit-generator/SKILL.md`
with explicit Decision Points and a hard-bounded Verify-and-Fix Loop (`MAX_FIX_ITERATIONS = 2`):

1. **Workflow Run 1 (Autonomous Generation & Verification)**:
   Agent inspects `invoice_discount.py`, passes Decision Point A (Branch A2: Pure Business
   Logic -> deterministic `unittest.TestCase`, zero mocks), generates a comprehensive test
   suite, and verifies via `run_and_verify_tests.py` (with up to 2 bounded repair iterations).
2. **Workflow Run 2 (Verified Self-Correction Feedback Loop Log)**:
   Starts from a seeded defective initial test draft (`Attempt 1`) containing realistic
   contract mismatches (passing `float` instead of `Decimal` + expecting `ValueError` on
   `float` instead of `TypeError`, and wrong capped net payable math). Runs
   `run_and_verify_tests.py` -> captures real Python traceback -> enters **Decision Point B
   (Branch B2: Test Defect, `fix_iteration 1 <= 2`)** -> calls the LLM with the exact
   traceback to repair the test file -> re-runs `run_and_verify_tests.py` -> **PASSES 100%**.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import run_structured
from src.skills_eval.registry import PROJECT_ROOT, discover_workspace_skills

REPORTS_DIR = PROJECT_ROOT / "reports"
SKILL_DIR = PROJECT_ROOT / ".agents" / "skills" / "pytest-unit-generator"
TARGET_MODULE = SKILL_DIR / "examples" / "invoice_discount.py"
VERIFY_SCRIPT = SKILL_DIR / "scripts" / "run_and_verify_tests.py"

MAX_FIX_ITERATIONS = 2


def _load_verify_fn():
    spec = importlib.util.spec_from_file_location("run_and_verify_tests", VERIFY_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.verify_test_file


class GeneratedTestArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_branch_a: str = Field(
        ...,
        description="Chosen branch at Decision Point A (e.g., 'Branch A2: Pure Business Logic').",
    )
    decision_branch_b: str = Field(
        ...,
        description="Current status or repair branch at Decision Point B.",
    )
    diagnosis: str = Field(..., min_length=10, max_length=400)
    python_test_code: str = Field(
        ...,
        min_length=100,
        description="Complete runnable Python unittest file source code ending with unittest.main().",
    )


SEEDED_DEFECTIVE_TEST_DRAFT = '''"""Attempt 1 draft with intentional test-contract defects to exercise Step 5 Branch B2."""

import importlib.util
from decimal import Decimal
from pathlib import Path
import unittest

MOD_PATH = Path(".agents/skills/pytest-unit-generator/examples/invoice_discount.py").resolve()
spec = importlib.util.spec_from_file_location("invoice_discount", MOD_PATH)
invoice_discount = importlib.util.module_from_spec(spec)
spec.loader.exec_module(invoice_discount)


class TestInvoiceDiscount(unittest.TestCase):
    def test_standard_tier_no_coupon(self) -> None:
        # DEFECT 1: passes float 100.00 instead of Decimal("100.00") -> raises TypeError!
        res = invoice_discount.calculate_net_invoice(subtotal=100.00, tier="standard")
        self.assertEqual(res["net_payable"], Decimal("100.00"))

    def test_enterprise_plus_high_coupon_hits_30_pct_cap(self) -> None:
        # DEFECT 2: enterprise (18%) + 25% coupon = 43%, capped at 30% -> net should be 70.00, not 57.00!
        res = invoice_discount.calculate_net_invoice(
            subtotal=Decimal("100.00"),
            tier="enterprise",
            coupon_pct=Decimal("25"),
        )
        self.assertEqual(res["net_payable"], Decimal("57.00"))

    def test_negative_subtotal_raises_domain_error(self) -> None:
        with self.assertRaises(invoice_discount.NegativeSubtotalError):
            invoice_discount.calculate_net_invoice(subtotal=Decimal("-0.01"), tier="gold")

    def test_unknown_tier_raises_invalid_tier_error(self) -> None:
        with self.assertRaises(invoice_discount.InvalidTierError):
            invoice_discount.calculate_net_invoice(subtotal=Decimal("50.00"), tier="vip_unknown")

    def test_coupon_above_50_raises_invalid_coupon_rate(self) -> None:
        with self.assertRaises(invoice_discount.InvalidCouponRateError):
            invoice_discount.calculate_net_invoice(
                subtotal=Decimal("50.00"),
                tier="silver",
                coupon_pct=Decimal("50.01"),
            )


if __name__ == "__main__":
    unittest.main()
'''


CLEAN_WORKING_TEST_CODE = '''"""Verified unittest suite for invoice_discount.py."""

import importlib.util
from decimal import Decimal
from pathlib import Path
import unittest

MOD_PATH = Path(".agents/skills/pytest-unit-generator/examples/invoice_discount.py").resolve()
spec = importlib.util.spec_from_file_location("invoice_discount", MOD_PATH)
invoice_discount = importlib.util.module_from_spec(spec)
spec.loader.exec_module(invoice_discount)


class TestInvoiceDiscount(unittest.TestCase):
    def test_standard_tier_no_coupon_happy_path(self) -> None:
        res = invoice_discount.calculate_net_invoice(subtotal=Decimal("100.00"), tier="standard")
        self.assertEqual(res["gross"], Decimal("100.00"))
        self.assertEqual(res["discount_amount"], Decimal("0.00"))
        self.assertEqual(res["net_payable"], Decimal("100.00"))

    def test_enterprise_plus_coupon_capped_at_30_percent(self) -> None:
        res = invoice_discount.calculate_net_invoice(
            subtotal=Decimal("100.00"),
            tier="enterprise",
            coupon_pct=Decimal("25"),
        )
        self.assertEqual(res["effective_rate"], Decimal("0.3000"))
        self.assertEqual(res["discount_amount"], Decimal("30.00"))
        self.assertEqual(res["net_payable"], Decimal("70.00"))

    def test_half_up_cent_rounding_boundary(self) -> None:
        res = invoice_discount.calculate_net_invoice(
            subtotal=Decimal("19.99"),
            tier="silver",
            coupon_pct=Decimal("0"),
        )
        self.assertEqual(res["discount_amount"], Decimal("1.00"))
        self.assertEqual(res["net_payable"], Decimal("18.99"))

    def test_float_input_rejected_with_type_error(self) -> None:
        with self.assertRaises(TypeError):
            invoice_discount.calculate_net_invoice(subtotal=100.0, tier="standard")  # type: ignore[arg-type]

    def test_negative_subtotal_raises_negative_subtotal_error(self) -> None:
        with self.assertRaises(invoice_discount.NegativeSubtotalError):
            invoice_discount.calculate_net_invoice(subtotal=Decimal("-1.00"), tier="gold")

    def test_unknown_tier_and_out_of_range_coupon_raise_domain_errors(self) -> None:
        with self.assertRaises(invoice_discount.InvalidTierError):
            invoice_discount.calculate_net_invoice(subtotal=Decimal("50.00"), tier="platinum_plus")
        with self.assertRaises(invoice_discount.InvalidCouponRateError):
            invoice_discount.calculate_net_invoice(
                subtotal=Decimal("50.00"), tier="gold", coupon_pct=Decimal("55")
            )


if __name__ == "__main__":
    unittest.main()
'''


def _mock_s06_handler(_system_prompt: str, messages: list[LLMMessage]) -> str:
    is_repair = "<failure_traceback>" in messages[-1].content
    return json.dumps(
        {
            "decision_branch_a": "Branch A2: Pure Business Logic (no external I/O; direct Decimal assertions)",
            "decision_branch_b": (
                "Branch B2 -> B1: Repaired float-vs-Decimal TypeError and 30% discount cap assertion in Fix Iteration 1"
                if is_repair
                else "Initial draft generation following Step 1-3"
            ),
            "diagnosis": (
                "Traceback showed TypeError on float subtotal=100.00 and AssertionError 70.00 != 57.00 due to MAX_COMBINED_DISCOUNT_RATE=0.30 cap."
                if is_repair
                else "Mapped happy path, 30% cap boundary, HALF_UP rounding, TypeError on float, and 3 PricingDomainError subclasses."
            ),
            "python_test_code": CLEAN_WORKING_TEST_CODE,
        }
    )


def run_bounded_feedback_loop(
    *,
    client: LLMClient,
    skill_body: str,
    target_source: str,
    work_file: Path,
    initial_test_code: str | None = None,
    max_fix_iterations: int = MAX_FIX_ITERATIONS,
) -> dict[str, Any]:
    """Execute Step 3 -> Step 4 -> Step 5 bounded verify-and-fix loop (`max_fix_iterations <= 2`)."""
    if max_fix_iterations < 0 or max_fix_iterations > MAX_FIX_ITERATIONS:
        raise ValueError(f"Bounded loop guard: max_fix_iterations must be in [0, {MAX_FIX_ITERATIONS}].")

    verify_fn = _load_verify_fn()
    sys_prompt = (
        "You are executing the `pytest-unit-generator` skill.\n"
        f"<skill_instructions>\n{skill_body}\n</skill_instructions>\n"
        "IMPORTANT IMPORT RULE: Load the target module via `importlib.util.spec_from_file_location` from "
        "`Path('.agents/skills/pytest-unit-generator/examples/invoice_discount.py').resolve()` so tests run cleanly from project root.\n"
        "Include `if __name__ == '__main__': unittest.main()` at the bottom of `python_test_code`.\n"
        f"Return JSON matching: {json.dumps(GeneratedTestArtifact.model_json_schema())}"
    )

    iteration_logs: list[dict[str, Any]] = []

    if initial_test_code is not None:
        current_code = initial_test_code
        current_meta = {
            "decision_branch_a": "Branch A2: Pure Business Logic",
            "decision_branch_b": "Initial Draft (Attempt 1 before verification)",
            "diagnosis": "Initial test suite draft queued for Step 4 verification.",
        }
    else:
        gen_res = run_structured(
            client=client,
            prompt_id="s06_generate_initial_tests",
            prompt_version="v1.0.0",
            system_prompt=sys_prompt,
            user_prompt=(
                f"Generate a complete unittest suite (>=5 tests) for `{TARGET_MODULE.as_posix()}`:\n"
                f"```python\n{target_source}\n```"
            ),
            schema_cls=GeneratedTestArtifact,
        )
        if not gen_res.valid or gen_res.parsed is None:
            return {"final_passed": False, "fix_iterations_used": 0, "logs": [], "error": gen_res.final_error}
        current_code = gen_res.parsed.python_test_code
        current_meta = {
            "decision_branch_a": gen_res.parsed.decision_branch_a,
            "decision_branch_b": gen_res.parsed.decision_branch_b,
            "diagnosis": gen_res.parsed.diagnosis,
        }

    for fix_idx in range(max_fix_iterations + 1):
        work_file.write_text(current_code, encoding="utf-8")
        ver = verify_fn(work_file, project_root=PROJECT_ROOT)
        passed = bool(ver["passed"] and ver["tests_run"] >= 4)

        branch_verdict = (
            "Branch B1: PASS (all assertions green)"
            if passed
            else (
                f"Branch B2: Test Defect detected -> entering Fix Iteration {fix_idx + 1}/{max_fix_iterations}"
                if fix_idx < max_fix_iterations
                else f"Branch B4: HARD STOP reached (MAX_FIX_ITERATIONS={max_fix_iterations} exhausted)"
            )
        )

        iteration_logs.append(
            {
                "run_number": fix_idx + 1,
                "fix_iteration": fix_idx,
                "passed": passed,
                "tests_run": ver["tests_run"],
                "decision_branch_a": current_meta["decision_branch_a"],
                "decision_point_b": branch_verdict,
                "agent_diagnosis": current_meta["diagnosis"],
                "runner_output_excerpt": (ver["output"] or "")[-1200:],
            }
        )

        if passed:
            return {
                "final_passed": True,
                "fix_iterations_used": fix_idx,
                "total_test_runs": fix_idx + 1,
                "tests_run": ver["tests_run"],
                "logs": iteration_logs,
            }

        if fix_idx < max_fix_iterations:
            repair_prompt = (
                f"<target_module path='{TARGET_MODULE.as_posix()}'>\n{target_source}\n</target_module>\n\n"
                f"<failing_test_code>\n{current_code}\n</failing_test_code>\n\n"
                f"<failure_traceback>\n{ver['failure_details']}\n</failure_traceback>\n\n"
                f"Apply Step 5 Branch B2 (Fix Iteration {fix_idx + 1} of {max_fix_iterations}): "
                "Diagnose the exact test defect(s) from <failure_traceback> against <target_module>'s true contract "
                "(do NOT weaken valid checks or delete tests) and return the repaired full test file."
            )
            rep_res = run_structured(
                client=client,
                prompt_id="s06_repair_tests",
                prompt_version="v1.0.0",
                system_prompt=sys_prompt,
                user_prompt=repair_prompt,
                schema_cls=GeneratedTestArtifact,
            )
            if not rep_res.valid or rep_res.parsed is None:
                break
            current_code = rep_res.parsed.python_test_code
            current_meta = {
                "decision_branch_a": rep_res.parsed.decision_branch_a,
                "decision_branch_b": rep_res.parsed.decision_branch_b,
                "diagnosis": rep_res.parsed.diagnosis,
            }

    return {
        "final_passed": False,
        "fix_iterations_used": max_fix_iterations,
        "total_test_runs": len(iteration_logs),
        "tests_run": iteration_logs[-1]["tests_run"] if iteration_logs else 0,
        "logs": iteration_logs,
    }


def evaluate_s06(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    catalog = discover_workspace_skills()
    _, skill_body = catalog["pytest-unit-generator"]
    target_source = TARGET_MODULE.read_text(encoding="utf-8")

    scratch_dir = REPORTS_DIR / "_s06_sandbox"
    if scratch_dir.exists():
        shutil.rmtree(scratch_dir)
    scratch_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Run 1: Autonomous end-to-end generation + verification
        autonomous_trace = run_bounded_feedback_loop(
            client=client,
            skill_body=skill_body,
            target_source=target_source,
            work_file=scratch_dir / "test_autonomous_invoice.py",
            initial_test_code=None,
        )

        # Run 2: Explicit self-correction feedback loop demonstration (Attempt 1 FAIL -> Fix Iteration 1 PASS)
        self_correction_trace = run_bounded_feedback_loop(
            client=client,
            skill_body=skill_body,
            target_source=target_source,
            work_file=scratch_dir / "test_self_correction_invoice.py",
            initial_test_code=SEEDED_DEFECTIVE_TEST_DRAFT,
        )
    finally:
        if scratch_dir.exists():
            shutil.rmtree(scratch_dir)

    gate_passed = (
        autonomous_trace["final_passed"]
        and self_correction_trace["final_passed"]
        and self_correction_trace["fix_iterations_used"] >= 1
        and self_correction_trace["fix_iterations_used"] <= MAX_FIX_ITERATIONS
    )

    summary = {
        "module": "S06_Skill_Instructions_Workflows_and_Feedback_Loops",
        "skill_name": "pytest-unit-generator",
        "max_fix_iterations_cap": MAX_FIX_ITERATIONS,
        "provider": client.provider,
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "autonomous_workflow_run": autonomous_trace,
        "self_correction_loop_run": self_correction_trace,
        "evaluation_gateway_passed": gate_passed,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "s06_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "s06_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    auto = summary["autonomous_workflow_run"]
    corr = summary["self_correction_loop_run"]
    lines = [
        "# S06 · Skill Instructions: Workflows & Feedback Loops — Execution Log",
        "",
        f"- **Skill**: `pytest-unit-generator` ([SKILL.md](../.agents/skills/pytest-unit-generator/SKILL.md), [run_and_verify_tests.py](../.agents/skills/pytest-unit-generator/scripts/run_and_verify_tests.py))",
        f"- **Target Module**: [invoice_discount.py](../.agents/skills/pytest-unit-generator/examples/invoice_discount.py)",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}`",
        f"- **Bounded Loop Cap**: `MAX_FIX_ITERATIONS = {summary['max_fix_iterations_cap']}` (hard stop after 3 total test runs)",
        f"- **Run 1 (Autonomous E2E Generation)**: **{'PASS' if auto['final_passed'] else 'FAIL'}** ({auto.get('tests_run', 0)} tests, {auto['fix_iterations_used']} fix iterations)",
        f"- **Run 2 (Verify-and-Fix Self-Correction Trace)**: **{'PASS' if corr['final_passed'] else 'FAIL'}** (Attempt 1 FAILED -> Repaired in **{corr['fix_iterations_used']}** iteration(s) -> {corr.get('tests_run', 0)} tests PASSED)",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. Logged Run with Error-Correction Loop (Step 4 -> Step 5 Branch B2 -> Step 4 Branch B1)",
        "",
    ]
    for entry in corr["logs"]:
        status_str = "PASSED" if entry["passed"] else "FAILED"
        lines.extend(
            [
                f"### Run #{entry['run_number']} (`fix_iteration={entry['fix_iteration']}`) — **{status_str}**",
                f"- **Decision Point A**: `{entry['decision_branch_a']}`",
                f"- **Decision Point B**: `{entry['decision_point_b']}`",
                f"- **Agent Diagnosis**: {entry['agent_diagnosis']}",
                f"- **Tests Executed**: `{entry['tests_run']}`",
                "- **Runner Traceback / Output**:",
                "```text",
                entry["runner_output_excerpt"],
                "```",
                "",
            ]
        )

    lines.extend(
        [
            "## 2. Autonomous End-to-End Generation Log",
            "",
        ]
    )
    for entry in auto["logs"]:
        lines.extend(
            [
                f"- **Run #{entry['run_number']} (`fix_iteration={entry['fix_iteration']}`)**: "
                f"**{'PASSED' if entry['passed'] else 'FAILED'}** ({entry['tests_run']} tests) — `{entry['decision_point_b']}`",
            ]
        )
    return "\n".join(lines) + "\n"


def main(mode: str = "real") -> dict[str, Any]:
    client = (
        LLMClient(provider="mock", mock_handler=_mock_s06_handler)
        if mode == "mock"
        else LLMClient()
    )
    return evaluate_s06(client)
