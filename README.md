# L3AI — AI Engineer Roadmap (`Prompting` & `Agent Skills`)

Production-grade Python repository implementing the **Prompting Module (`P01–P04`)**, **Agent Skills Module (`S01, S03–S07`)**, and **Tool & MCP Module (`T01–T04`)**, evaluated end-to-end on **`gemini-3.5-flash-lite`** (`temperature=0.0`).

---

## 1. Prompting Module (`P01`, `P02`, `P03`, `P04`)

| Checkpoint | Case Study | Code & Report |
|---|---|---|
| **P01 · Instruction & Context Design** | Extract Acceptance Criteria as JSON | `src/p01_instruction_design/` → `reports/p01_report.md` |
| **P02 · Few-Shot Examples** | Classify Bug Reports (Frozen Holdout Comparison) | `src/p02_few_shot/` → `reports/p02_report.md` |
| **P03 · Prompt Robustness** | Malicious Instruction inside Retrieved Support Ticket | `src/p03_prompt_robustness/` → `reports/p03_report.md` |
| **P04 · Production Standards (Rubric 4–10)** | Versioned `.prompt.md` templates, strict escaping, SHA-256 hash audit, calm authoring lint (`0` shouted rules), quote-first + escape hatch, abstention vs accuracy, per-route `thinkingLevel` effort sweep & `<thinking>`/`<answer>` | `src/p04_prompt_standards/` → `reports/p04_prompt_standards_report.md` & `reports/p04_prompt_standards_results.json` |

## 2. Agent Skills Module (`S01`, `S03`, `S04`, `S05`, `S06`)

All 5 skills live in `.agents/skills/<skill-name>/SKILL.md` following progressive-disclosure discovery rules:

| Checkpoint | Workspace Skill (`.agents/skills/`) | Evaluation Harness & Report |
|---|---|---|
| **S01 · Agent Skill Anatomy** | `.agents/skills/python-code-review/` (`SKILL.md`, `scripts/static_scan.py`, `references/`, `examples/`) | `src/skills_eval/eval_s01.py` → `reports/s01_report.md` |
| **S03 · Skill Testing & Safety** | `.agents/skills/safe-service-deploy/` (`SKILL.md`, `scripts/deploy_preflight.py`, `references/script-security-review.md`) | `src/skills_eval/eval_s03.py` → `reports/s03_report.md` |
| **S04 · Description & Trigger Engineering** | `.agents/skills/jmeter-jmx-auditor/` (`SKILL.md`, `scripts/audit_jmx.py`, `examples/checkout_plan.jmx`) | `src/skills_eval/eval_s04.py` → `reports/s04_report.md` |
| **S05 · Skill Runtime: Tools, Scripts & Permissions** | `.agents/skills/sqlite-schema-migrator/` (`SKILL.md`, `scripts/apply_migration.py`, `references/permissions-matrix.md`) | `src/skills_eval/eval_s05.py` → `reports/s05_report.md` |
| **S06 · Skill Instructions: Workflows & Feedback Loops** | `.agents/skills/pytest-unit-generator/` (`SKILL.md`, `scripts/run_and_verify_tests.py`, `examples/invoice_discount.py`) | `src/skills_eval/eval_s06.py` → `reports/s06_report.md` |
| **S07 · Skill Distribution & Lifecycle** | `safe-service-deploy` (`v1.0.0` -> `v1.1.0` + `CHANGELOG.md`), deprecated `legacy-deploy-sh` (`sunset_date: 2027-01-31`), `.agents/skill-registry.json`, `.agents/skills.json`, `.github/CODEOWNERS`, `.github/workflows/skill-ci.yml` | `src/skills_eval/eval_s07.py` → `reports/s07_report.md` & `reports/s07_pr_body.md` |

## 3. Tool & MCP Module (`T01`, `T02`, `T03`, `T04`)

| Checkpoint | Case Study & Implementation | Evaluation Harness & Report |
|---|---|---|
| **T01 · Tool Schemas** | Look up Issue Status (`get_issue_status`, `list_project_issues`) — Model proposes, `ToolHost` validates schema (`extra="forbid"`, strict types, regex/range) & returns structured `is_error` feedback | `src/t01_tool_schemas/` → `reports/t01_report.md` & `reports/t01_results.json` |
| **T02 · MCP Architecture** | Issue Search MCP Server (`l3ai-issue-search-mcp`, JSON-RPC 2.0 `2025-03-26`) exposing `Tools`, `Resources`, `Prompts` across both `stdio` & `Streamable HTTP (/mcp)` + `MCPClient` + `MCPHostApp` | `src/t02_mcp_architecture/` → `reports/t02_report.md` & `reports/t02_results.json` |
| **T03 · MCP Permissions** | Least-Privilege `permissions_config.json` (`allow`/`ask`/`deny` + `default: deny`), Read-Only Connector Scope Guard (`issues:read` rejecting `delete_issue` at Server), and Trace Secret Redactor (`0` token leaks) | `src/t03_mcp_permissions/` → `reports/t03_report.md` & `reports/t03_results.json` |
| **T04 · Production Tool Engineering** | 16-case labelled tool-selection eval (`100%`), parallel `tool_result` batching with matching IDs (`AG 03`), tool shaping (pagination, truncation, idempotency keys, task scoping — `AG 04`), and strict `tool_choice` `auto`/`none` guard for Claude Opus/Sonnet 5.5 (`PE 11`) | `src/t04_tool_engineering/` → `reports/t04_tool_engineering_report.md` & `reports/t04_tool_engineering_results.json` |

---

## Quick Start

### 1. Install Dependencies & Run Unit Tests (44/44 Offline Tests)
```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

### 2. Configure `.env`
Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` (pinned to `gemini-3.5-flash-lite`, `temperature=0.0`).

### 3. Run Real Evaluations
```powershell
# Run Prompting module (P01-P04):
python run_all.py --task prompting --mode real
python run_all.py --task p04 --mode real

# Run Agent Skills module (S01, S03, S04, S05, S06):
python run_all.py --task skills --mode real

# Run Tool & MCP module (T01, T02, T03, T04):
python run_all.py --task tools --mode real

# Interactive MCP wire demo (great for T02 screenshot/video):
python -m src.t02_mcp_architecture.run_t02 --demo-wire
```

See `SUBMISSION_GUIDE.md` for ready-to-submit links, real empirical metrics, and pre-submission checklist answers for every checkpoint.
