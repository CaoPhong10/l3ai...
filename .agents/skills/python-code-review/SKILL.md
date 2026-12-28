---
name: python-code-review
version: 1.0.0
owner: "@CaoPhong10 (Developer Experience)"
lifecycle_status: active
next_review_date: 2027-06-30
sunset_date: none
description: >-
  Performs structured security, reliability, and maintainability code reviews on
  Python source files or git diffs using deterministic static pre-checks and a
  severity-ranked checklist. Use when the user asks to review, audit, or critique
  Python code (`.py` files, pull requests, or diffs). Do not use for non-Python
  languages, architecture brainstorming without code, or writing unit test suites
  from scratch (use `pytest-unit-generator` instead).
---

# Python Code Review Skill

Follow this workflow to produce an actionable, low-noise code review grounded in line numbers and concrete fixes.

## Workflow

1. **Run Deterministic Static Pre-Check**
   Execute [static_scan.py](./scripts/static_scan.py) against the target Python file(s):
   ```powershell
   python .agents/skills/python-code-review/scripts/static_scan.py <path-to-file.py>
   ```
   Use its JSON findings as guaranteed baseline anchors before reading the code manually.

2. **Load the Review Rubric (On-Demand)**
   Read [review-checklist.md](./references/review-checklist.md) to evaluate logic bugs, security boundaries, resource leaks, typing, and error handling that AST checks cannot catch alone.

3. **Classify & Filter Findings**
   - Report only verifiable defects or concrete risks (`BLOCKER`, `MAJOR`, `MINOR`, `NIT`).
   - Cite exact line numbers and explain **why** the issue matters in production before proposing minimal replacement code.
   - Skip subjective style preferences already handled by formatters (`black`/`ruff`).

4. **Format the Review Report**
   Structure your final output strictly following [output-template.md](./references/output-template.md) with a final Merge Verdict (`APPROVE`, `COMMENT`, or `REQUEST_CHANGES`).
