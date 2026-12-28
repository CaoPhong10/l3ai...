"""Deterministic test runner & JSON verifier for `pytest-unit-generator`.

Runs a specific Python unittest file in an isolated subprocess with a hard
timeout (15s) and returns structured JSON diagnostics so the bounded
verify-and-fix loop has exact tracebacks to act on.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def verify_test_file(test_file: Path, project_root: Path | None = None, timeout_s: int = 15) -> dict[str, Any]:
    if not test_file.is_file():
        return {
            "passed": False,
            "tests_run": 0,
            "exit_code": 2,
            "failure_details": f"Test file does not exist: {test_file}",
        }

    root = (project_root or Path.cwd()).resolve()
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing_pp}" if existing_pp else str(root)

    proc = subprocess.run(
        [sys.executable, str(test_file.resolve()), "-v"],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    ran_match = re.search(r"Ran\s+(\d+)\s+test", combined)
    tests_run = int(ran_match.group(1)) if ran_match else 0
    passed = proc.returncode == 0 and tests_run > 0

    return {
        "passed": passed,
        "tests_run": tests_run,
        "exit_code": proc.returncode,
        "test_file": str(test_file),
        "output": combined,
        "failure_details": None if passed else combined[-2500:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute and verify generated Python unit tests.")
    parser.add_argument("--test-file", required=True, help="Path to generated unittest .py file.")
    args = parser.parse_args()

    res = verify_test_file(Path(args.test_file))
    print(json.dumps(res, indent=2))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
