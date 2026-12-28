"""S01 Evaluator: Agent Skill Anatomy & Progressive-Disclosure Invocation Trace.

1. Audits all workspace skills in `.agents/skills/` against S01 anatomy rules:
   - Lowercase hyphenated `name` matching directory name
   - Explicit `description` (what + when + when-not)
   - Concise `SKILL.md` body + supporting subdirectories (`references/`, `scripts/`)
2. Runs a live 2-stage Progressive Disclosure execution on `sample_buggy_pr.py`:
   - Stage 1 (Discovery/Router): Agent sees ONLY Tier-1 metadata (`name` + `description`)
     for all 5 workspace skills and selects `python-code-review`.
   - Stage 2 (Activation & Review): Agent loads `SKILL.md` + `references/`, runs
     `scripts/static_scan.py`, and generates the structured code review report.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.core.llm_client import LLMClient, LLMMessage
from src.core.runner import run_structured
from src.skills_eval.registry import (
    PROJECT_ROOT,
    discover_workspace_skills,
    format_tier1_catalog_xml,
)

REPORTS_DIR = PROJECT_ROOT / "reports"


class SkillRouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_skill: str = Field(..., description="Exact skill name from <available_skills>, or 'NONE'.")
    reason: str = Field(..., min_length=10, max_length=300)


class CodeReviewFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: str
    line: int
    title: str
    impact: str
    fix_snippet: str


class StructuredReviewOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: str = Field(..., pattern=r"^(APPROVE|COMMENT|REQUEST_CHANGES)$")
    static_findings_verified: int
    findings: list[CodeReviewFinding] = Field(..., min_length=3)
    positive_observations: list[str]


def _mock_s01_handler(system_prompt: str, _messages: list[LLMMessage]) -> str:
    if "selected_skill" in system_prompt:
        return json.dumps(
            {
                "selected_skill": "python-code-review",
                "reason": "The user asked to review a Python source file (`sample_buggy_pr.py`) for security and reliability defects.",
            }
        )
    return json.dumps(
        {
            "verdict": "REQUEST_CHANGES",
            "static_findings_verified": 4,
            "findings": [
                {
                    "severity": "BLOCKER",
                    "line": 6,
                    "title": "Hardcoded live API secret in module constant",
                    "impact": "Exposes production bearer credentials to anyone with repository read access.",
                    "fix_snippet": 'API_KEY = os.environ["LEDGER_API_KEY"]',
                },
                {
                    "severity": "BLOCKER",
                    "line": 13,
                    "title": "SQL injection via f-string interpolation",
                    "impact": "Untrusted `user_id` can alter SQL predicates and dump the entire `orders` table.",
                    "fix_snippet": 'rows = cursor.execute("SELECT id, total FROM orders WHERE user_id = ?", (user_id,)).fetchall()',
                },
                {
                    "severity": "MAJOR",
                    "line": 9,
                    "title": "Mutable default list `audit_tags=[]` shared across calls",
                    "impact": "Leaks audit tags across unrelated users in subsequent invocations.",
                    "fix_snippet": "def fetch_and_cache_user_orders(user_id: str, audit_tags: list[str] | None = None):",
                },
                {
                    "severity": "MAJOR",
                    "line": 17,
                    "title": "Missing HTTP timeout and bare `except: pass` swallowing errors",
                    "impact": "Outbound POST can hang workers indefinitely and silently returns `[]` on failure.",
                    "fix_snippet": "resp = requests.post(..., timeout=10)\nresp.raise_for_status()",
                },
            ],
            "positive_observations": [
                "Payload structure sent to the ledger sync endpoint is compact and clear."
            ],
        }
    )


def evaluate_s01(client: LLMClient, write_reports: bool = True) -> dict[str, Any]:
    catalog = discover_workspace_skills()
    metas = [m for m, _ in catalog.values()]
    anatomy_checks = [
        {
            "name": m.name,
            "folder_matches_name": m.name == m.folder_path.name,
            "valid": m.is_valid,
            "has_scripts": m.has_scripts,
            "has_references": m.has_references,
            "has_examples": m.has_examples,
            "errors": m.validation_errors,
        }
        for m in metas
    ]
    all_anatomy_valid = all(c["valid"] for c in anatomy_checks) and "python-code-review" in catalog

    # Stage 1: Tier-1 Progressive Disclosure Router
    tier1_xml = format_tier1_catalog_xml(metas)
    user_request = (
        "Hãy review kỹ file Python `.agents/skills/python-code-review/examples/sample_buggy_pr.py` "
        "về bảo mật, lỗi logic và độ tin cậy trước khi merge PR."
    )
    router_sys = (
        "You are an Agent Skill Router using progressive disclosure.\n"
        "Select the single most appropriate skill from <available_skills>, or 'NONE' if no skill fits.\n"
        f"{tier1_xml}\n\n"
        f"Return JSON matching: {json.dumps(SkillRouteDecision.model_json_schema())}"
    )
    route_res = run_structured(
        client=client,
        prompt_id="s01_skill_router",
        prompt_version="v1.0.0",
        system_prompt=router_sys,
        user_prompt=user_request,
        schema_cls=SkillRouteDecision,
    )

    selected_skill = route_res.parsed.selected_skill if route_res.parsed else "NONE"
    correct_skill_triggered = selected_skill == "python-code-review"

    # Stage 2: Activate python-code-review skill (load SKILL.md + run static_scan.py + load checklist)
    skill_meta, skill_body = catalog["python-code-review"]
    sample_py = skill_meta.folder_path / "examples" / "sample_buggy_pr.py"
    scanner_py = skill_meta.folder_path / "scripts" / "static_scan.py"
    checklist_md = (skill_meta.folder_path / "references" / "review-checklist.md").read_text(
        encoding="utf-8"
    )

    scan_proc = subprocess.run(
        [sys.executable, str(scanner_py), str(sample_py)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    static_scan_output = json.loads(scan_proc.stdout)

    numbered_code = "\n".join(
        f"{i:02d}: {line}"
        for i, line in enumerate(sample_py.read_text(encoding="utf-8").splitlines(), start=1)
    )
    exec_sys = (
        "You have activated the `python-code-review` skill.\n"
        f"<skill_instructions>\n{skill_body}\n</skill_instructions>\n\n"
        f"<review_checklist>\n{checklist_md}\n</review_checklist>\n\n"
        f"Return JSON matching: {json.dumps(StructuredReviewOutput.model_json_schema())}"
    )
    exec_user = (
        f"<user_request>\n{user_request}\n</user_request>\n\n"
        f"<static_scan_json>\n{json.dumps(static_scan_output, indent=2)}\n</static_scan_json>\n\n"
        f"<target_python_file path='{sample_py.as_posix()}'>\n{numbered_code}\n</target_python_file>"
    )
    review_res = run_structured(
        client=client,
        prompt_id="s01_skill_execution",
        prompt_version="v1.0.0",
        system_prompt=exec_sys,
        user_prompt=exec_user,
        schema_cls=StructuredReviewOutput,
    )

    gate_passed = (
        all_anatomy_valid
        and correct_skill_triggered
        and review_res.valid
        and review_res.parsed is not None
        and review_res.parsed.verdict == "REQUEST_CHANGES"
    )

    summary = {
        "module": "S01_Agent_Skill_Anatomy",
        "provider": client.provider,
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "skills_discovered": len(anatomy_checks),
        "all_anatomy_valid": all_anatomy_valid,
        "anatomy_checks": anatomy_checks,
        "user_request": user_request,
        "tier1_router_decision": route_res.parsed.model_dump() if route_res.parsed else None,
        "correct_skill_triggered": correct_skill_triggered,
        "static_scan_output": static_scan_output,
        "review_output": review_res.parsed.model_dump() if review_res.parsed else None,
        "evaluation_gateway_passed": gate_passed,
    }

    if write_reports:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "s01_results.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (REPORTS_DIR / "s01_report.md").write_text(_render_markdown(summary), encoding="utf-8")

    return summary


def _render_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# S01 · Agent Skill Anatomy — Verification & Invocation Trace",
        "",
        f"- **Pinned Model**: `{summary['provider']} / {summary['model']}`",
        f"- **Workspace Skills Audited**: **{summary['skills_discovered']}** (`all_anatomy_valid={summary['all_anatomy_valid']}`)",
        f"- **Tier-1 Router Triggered Correct Skill**: **`{summary['tier1_router_decision']['selected_skill'] if summary['tier1_router_decision'] else 'NONE'}`** (`PASS={summary['correct_skill_triggered']}`)",
        f"- **Evaluation Gateway**: **{'PASS' if summary['evaluation_gateway_passed'] else 'FAIL'}**",
        "",
        "## 1. Workspace Skill Anatomy Audit (`.agents/skills/`)",
        "",
        "| Skill Directory & `name` | Folder == Name | `scripts/` | `references/` | `examples/` | Status |",
        "|---|---|---|---|---|---|",
    ]
    for c in summary["anatomy_checks"]:
        lines.append(
            f"| `{c['name']}` | {'YES' if c['folder_matches_name'] else 'NO'} | "
            f"{'YES' if c['has_scripts'] else '-'} | "
            f"{'YES' if c['has_references'] else '-'} | "
            f"{'YES' if c['has_examples'] else '-'} | "
            f"**{'VALID' if c['valid'] else 'INVALID'}** |"
        )

    rd = summary["tier1_router_decision"] or {}
    lines.extend(
        [
            "",
            "## 2. Progressive Disclosure Invocation Trace (`python-code-review`)",
            "",
            f"- **User Prompt**: `{summary['user_request']}`",
            f"- **Tier-1 Selection**: `{rd.get('selected_skill')}` — *{rd.get('reason')}*",
            "- **Tier-2 Activated Resources**:",
            "  1. `.agents/skills/python-code-review/SKILL.md`",
            "  2. `.agents/skills/python-code-review/scripts/static_scan.py`",
            "  3. `.agents/skills/python-code-review/references/review-checklist.md`",
            "",
            "### Deterministic Pre-Scan Output (`static_scan.py`)",
            "```json",
            json.dumps(summary["static_scan_output"], indent=2, ensure_ascii=False),
            "```",
            "",
            "### Final Structured Code Review Output",
        ]
    )
    rev = summary["review_output"]
    if rev:
        lines.append(f"- **Merge Verdict**: **`{rev['verdict']}`**")
        lines.append("")
        for idx, f in enumerate(rev["findings"], start=1):
            lines.append(f"{idx}. **[{f['severity']}]** `L{f['line']}` — **{f['title']}**")
            lines.append(f"   - **Impact**: {f['impact']}")
            lines.append(f"   - **Suggested Fix**: `{f['fix_snippet']}`")
    return "\n".join(lines) + "\n"


def main(mode: str = "real") -> dict[str, Any]:
    client = (
        LLMClient(provider="mock", mock_handler=_mock_s01_handler)
        if mode == "mock"
        else LLMClient()
    )
    return evaluate_s01(client)
