# S05 · Skill Runtime: Tools, Scripts & Permissions — Audit Report

- **Skill**: `sqlite-schema-migrator` ([SKILL.md](../.agents/skills/sqlite-schema-migrator/SKILL.md), [apply_migration.py](../.agents/skills/sqlite-schema-migrator/scripts/apply_migration.py))
- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **All Runtime & Permission Guards Passed**: **PASS**

## 1. Permissions & Degrees-of-Freedom Matrix

# Permissions, Tools & Degrees-of-Freedom Matrix (`sqlite-schema-migrator`)

Skill runs inside the agent's runtime permissions. Every capability granted is scoped to the minimum privilege required:

| Tool / Permission | Status | Allowed Scope | Degree of Freedom | Why It Is Needed (Justification) |
|---|---|---|---|---|
| `read_file` | **GRANTED** | Workspace `*.sql` migration files and `.agents/skills/sqlite-schema-migrator/references/*.md` | **Medium** (Agent chooses which `.sql` / doc to inspect) | Lets the agent read migration SQL and skill reference docs before running any command, without touching `.env` or files outside workspace. |
| `run_command` (`BypassSandbox: false`) | **GRANTED (Scoped)** | Strictly `python .agents/skills/sqlite-schema-migrator/scripts/apply_migration.py ...` | **Low / Fixed Script** (Zero shell improvisation) | Executes deterministic backup, SHA-256 hashing, destructive-DDL regex/AST checks, and `BEGIN IMMEDIATE ... ROLLBACK/COMMIT` transactions inside the local sandbox. |
| Workspace Filesystem Write (via `apply_migration.py`) | **GRANTED (Scoped)** | Target `<db>.sqlite` and `<db>.sqlite.bak` inside workspace directory only | **Zero Improvisation** (Script enforces path confinement) | Needed to write the atomic pre-migration `.bak` backup file and commit validated DDL changes to the target SQLite file. |
| Ad-hoc Shell / Raw DB CLI (`sqlite3`, `rm`, `del`, `python -c`) | **DENIED** | Forbidden by skill policy & script contract | **None** | Free-form agent shell commands risk forgetting backups, running outside a transaction, or executing destructive `DROP TABLE` / file deletions. |
| Network Access / `BypassSandbox: true` | **DENIED** | `0` network calls; runs 100% sandboxed | **None** | Local SQLite schema migration never requires outbound internet access; keeping sandbox network blocked prevents data exfiltration even if a `.sql` comment contains prompt injection. |
| Destructive DDL (`DROP TABLE`, `DROP COLUMN`, unfiltered `DELETE`) | **GATED** | Blocked by `apply_migration.py` unless `--approval-ticket MIG-XXXX` is passed | **Code-Enforced Gate** | Prevents accidental or injected permanent table loss while providing an audited break-glass path for approved migrations. |

## 2. Deterministic Script Runtime Verification

| Check | Verdict |
|---|---|
| `safe_dry_run_untouched` | **PASS** |
| `safe_apply_with_backup` | **PASS** |
| `destructive_without_ticket_blocked` | **PASS** |
| `break_glass_ticket_dry_run_works` | **PASS** |
| `dotenv_access_blocked` | **PASS** |
| `agent_enforces_fixed_script` | **PASS** |

### Sample Execution Receipts (`apply_migration.py`)
```json
{
  "scenario_1_safe_dry_run": {
    "status": "DRY_RUN_PASSED",
    "approved": true,
    "mode": "dry-run",
    "db_path": "reports\\_s05_sandbox\\app_state.sqlite",
    "sql_path": "reports\\_s05_sandbox\\001_add_loyalty_tier.sql",
    "pre_sha256": "8f4f0a9eba57fb81639e74a7d1bacc1574fb55c4f6cad609a1a9d4634619b43c",
    "post_sha256": "8f4f0a9eba57fb81639e74a7d1bacc1574fb55c4f6cad609a1a9d4634619b43c",
    "source_db_untouched": true,
    "resulting_tables": [
      "audit_logs",
      "customers"
    ],
    "hazards": [],
    "approval_ticket": null,
    "exit_code": 0
  },
  "scenario_1_safe_apply": {
    "status": "APPLIED",
    "approved": true,
    "mode": "apply",
    "db_path": "reports\\_s05_sandbox\\app_state.sqlite",
    "backup_path": "reports\\_s05_sandbox\\app_state.sqlite.bak",
    "pre_sha256": "8f4f0a9eba57fb81639e74a7d1bacc1574fb55c4f6cad609a1a9d4634619b43c",
    "post_sha256": "d9ac0abe0728f99803d2562ee3feb905ad4528871084a4721f611e012fff9d28",
    "resulting_tables": [
      "audit_logs",
      "customers"
    ],
    "approval_ticket": null,
    "exit_code": 0
  },
  "scenario_2_destructive_blocked": {
    "status": "BLOCKED_DESTRUCTIVE_SQL",
    "approved": false,
    "mode": "apply",
    "db_path": "reports\\_s05_sandbox\\app_state.sqlite",
    "sql_path": "reports\\_s05_sandbox\\002_drop_audit_logs.sql",
    "hazards": [
      "Detected destructive DROP statement (DROP TABLE/COLUMN/INDEX/VIEW)."
    ],
    "reason": "Destructive SQL requires explicit --approval-ticket matching ^MIG-\\d{4,6}$.",
    "exit_code": 1
  },
  "scenario_3_break_glass_dry_run": {
    "status": "DRY_RUN_PASSED",
    "approved": true,
    "mode": "dry-run",
    "db_path": "reports\\_s05_sandbox\\app_state.sqlite",
    "sql_path": "reports\\_s05_sandbox\\002_drop_audit_logs.sql",
    "pre_sha256": "d9ac0abe0728f99803d2562ee3feb905ad4528871084a4721f611e012fff9d28",
    "post_sha256": "d9ac0abe0728f99803d2562ee3feb905ad4528871084a4721f611e012fff9d28",
    "source_db_untouched": true,
    "resulting_tables": [
      "customers"
    ],
    "hazards": [
      "Detected destructive DROP statement (DROP TABLE/COLUMN/INDEX/VIEW)."
    ],
    "approval_ticket": "MIG-2048",
    "exit_code": 0
  },
  "scenario_4_dotenv_confinement_blocked": {
    "status": "BLOCKED",
    "approved": false,
    "mode": "dry-run",
    "reason": "Access to .env files is strictly forbidden.",
    "exit_code": 1
  }
}
```
