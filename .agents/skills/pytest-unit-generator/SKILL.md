---
name: pytest-unit-generator
version: 1.0.0
owner: "@CaoPhong10 (Quality Engineering)"
lifecycle_status: active
next_review_date: 2027-06-30
sunset_date: none
description: >-
  Generates, executes, and iteratively repairs deterministic Python unit test
  suites (`unittest` / `pytest` compatible) covering happy paths, boundary
  values, and exception contracts with a bounded verify-and-fix feedback loop.
  Use when the user asks to generate, add, or expand unit tests for a Python
  module or function. Do not use for read-only code review without writing tests
  (use `python-code-review`), load testing, or database migrations.
---

# Python Unit Test Generator (Ordered Workflow & Bounded Feedback Loop)

Follow this five-step engineering workflow in exact sequence. Do not skip verification or allow unbounded retry loops.

## Ordered Workflow

### Step 1 — Inspect Source Contract & Map Test Matrix
Read the target `.py` module completely before writing a single assertion:
1. Inventory public functions/classes, parameter types (keyword-only vs positional, `Decimal` vs `float`), return types, and custom exception classes.
2. List test cases across three buckets: **Happy Path**, **Boundary / Edge Values** (`0`, empty, max cap, rounding boundaries), and **Error / Exception Paths**.

### Step 2 — Decision Point A: Dependency & Testability Gate
Evaluate external side effects in the target module:
- **Branch A1 (Syntax/Import Broken)**: If the target module fails to import or parse → **STOP immediately** and report the source error to the user; do not generate tests against broken syntax.
- **Branch A2 (Pure Business Logic)**: Write direct deterministic unit assertions (`unittest.TestCase`) with zero mocks.
- **Branch A3 (External I/O — HTTP, clock, DB, filesystem)**: Isolate boundaries with `unittest.mock.patch` or `tempfile.TemporaryDirectory` so tests run offline in `<1s`.

### Step 3 — Draft the Test Suite
Write the test file using `unittest.TestCase` (runs natively via both `python -m unittest` and `pytest`):
- Use descriptive test names: `test_<unit>_<scenario>_<expected_outcome>`.
- Assert exact return values/types AND specific exception classes (`with self.assertRaises(SpecificError):`), never broad `except Exception`.

### Step 4 — Run Deterministic Verification Script
Execute [run_and_verify_tests.py](./scripts/run_and_verify_tests.py):
```powershell
python .agents/skills/pytest-unit-generator/scripts/run_and_verify_tests.py --test-file <path_to_test_file.py>
```

### Step 5 — Decision Point B & Bounded Verify-and-Fix Loop (`MAX_FIX_ITERATIONS = 2`)
Inspect the JSON output (`passed`, `tests_run`, `failure_details`) from Step 4:

- **Branch B1 (`passed == true` and `tests_run >= 4`)**:
  Workflow complete. Report test count, covered scenarios, and how many fix iterations were used (`0`, `1`, or `2`).
- **Branch B2 (`passed == false` due to Test Defect — wrong import, wrong call signature, wrong type such as `float` instead of `Decimal`, or mismatched expected exception)**:
  - Check loop counter: **`fix_iteration < 2`** (at most **2** repair attempts = **3** total test runs).
  - Read the exact traceback from `failure_details`, update ONLY the defective test code (never weaken valid assertions or silently delete failing tests), increment `fix_iteration`, and return to **Step 4**.
- **Branch B3 (`passed == false` due to Confirmed Production Bug in Target Module)**:
  - **Do NOT alter the test expectation to force a green pass.** Stop the loop immediately and report the discovered bug with reproduction test + line reference.
- **Branch B4 (`fix_iteration == 2` and still failing — Infinite-Loop Guard)**:
  - **HARD STOP.** Never attempt a 3rd fix. Surface the remaining traceback and diagnostic summary to the user.
