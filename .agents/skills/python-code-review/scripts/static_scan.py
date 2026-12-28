"""Deterministic AST + regex static pre-scanner for python-code-review skill.

Detects high-signal Python anti-patterns with exact line numbers:
- Mutable default arguments (list/dict/set literals)
- Bare `except:` or silent `except ...: pass`
- Dangerous calls (`eval`, `exec`, `subprocess...(..., shell=True)`)
- `requests.*` HTTP calls missing `timeout=`
- Suspected hardcoded secret literals
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

SECRET_PATTERN = re.compile(
    r"""(?i)\b(?:api_key|secret_key|password|access_token)\s*=\s*["'][A-Za-z0-9_\-]{8,}["']"""
)


def scan_python_source(source: str, filename: str = "<input>") -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    for idx, line in enumerate(source.splitlines(), start=1):
        if SECRET_PATTERN.search(line):
            findings.append(
                {
                    "line": idx,
                    "severity": "BLOCKER",
                    "rule": "hardcoded-secret",
                    "message": "Potential hardcoded credential/secret assigned in source code.",
                }
            )

    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {
            "file": filename,
            "syntax_valid": False,
            "findings": [
                {
                    "line": exc.lineno or 1,
                    "severity": "BLOCKER",
                    "rule": "syntax-error",
                    "message": f"SyntaxError: {exc.msg}",
                }
            ],
        }

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None
            ]
            for default_node in defaults:
                if isinstance(default_node, (ast.List, ast.Dict, ast.Set)):
                    findings.append(
                        {
                            "line": node.lineno,
                            "severity": "MAJOR",
                            "rule": "mutable-default-arg",
                            "message": f"Function '{node.name}' uses a mutable default argument.",
                        }
                    )

        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                findings.append(
                    {
                        "line": node.lineno,
                        "severity": "MAJOR",
                        "rule": "bare-except",
                        "message": "Bare `except:` catches SystemExit/KeyboardInterrupt and hides root causes.",
                    }
                )
            elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                findings.append(
                    {
                        "line": node.lineno,
                        "severity": "MAJOR",
                        "rule": "silent-except-pass",
                        "message": "Exception handler silently swallows error with `pass`.",
                    }
                )

        elif isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                owner = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                func_name = f"{owner}.{node.func.attr}" if owner else node.func.attr

            if func_name in ("eval", "exec"):
                findings.append(
                    {
                        "line": node.lineno,
                        "severity": "BLOCKER",
                        "rule": "dangerous-exec",
                        "message": f"Use of `{func_name}()` enables arbitrary code execution.",
                    }
                )

            if func_name.startswith("subprocess."):
                for kw in node.keywords:
                    if (
                        kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                    ):
                        findings.append(
                            {
                                "line": node.lineno,
                                "severity": "BLOCKER",
                                "rule": "subprocess-shell-true",
                                "message": "`subprocess` invoked with `shell=True`; vulnerable to command injection.",
                            }
                        )

            if func_name in ("requests.get", "requests.post", "requests.put", "requests.delete"):
                has_timeout = any(kw.arg == "timeout" for kw in node.keywords)
                if not has_timeout:
                    findings.append(
                        {
                            "line": node.lineno,
                            "severity": "MAJOR",
                            "rule": "missing-http-timeout",
                            "message": f"`{func_name}()` called without `timeout=`; can hang worker indefinitely.",
                        }
                    )

    findings.sort(key=lambda f: f["line"])
    return {
        "file": filename,
        "syntax_valid": True,
        "finding_count": len(findings),
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run static Python code review pre-checks.")
    parser.add_argument("path", help="Path to Python file to inspect.")
    args = parser.parse_args()

    target = Path(args.path)
    if not target.is_file():
        print(json.dumps({"error": f"File not found: {args.path}"}), file=sys.stderr)
        return 2

    source = target.read_text(encoding="utf-8")
    report = scan_python_source(source, filename=str(target))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
