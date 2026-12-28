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
