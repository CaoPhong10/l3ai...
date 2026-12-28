---
name: sqlite-schema-migrator
version: 1.0.0
owner: "@CaoPhong10 (Data Platform)"
lifecycle_status: active
next_review_date: 2027-06-30
sunset_date: none
description: >-
  Validates and applies SQLite `.sql` schema migrations safely using atomic file
  backups, destructive-DDL guards, and transactional dry-runs. Use when the user
  asks to test, validate, or apply a `.sql` schema migration against a local
  `.db` / `.sqlite` database file. Do not use for general SQL query writing
  tutorials, ORM conceptual questions, or remote production Postgres/MySQL
  clusters.
---

# SQLite Schema Migrator (Risk-Calibrated Runtime)

Database schema changes are **state-mutating and potentially destructive**. Match the agent's degree of freedom strictly to the risk of each phase, and review [permissions-matrix.md](./references/permissions-matrix.md) for the exact tool & permission contract.

## Degrees of Freedom Rules

- **Zero Improvisation (High Risk — Fixed Script Only)**:
  Never run raw `sqlite3` shell commands, inline `python -c` database mutations, or manual file copy/delete commands (`rm`, `del`, `Remove-Item`). All validation, backup, rollback dry-runs, and commits MUST go exclusively through [apply_migration.py](./scripts/apply_migration.py).
- **Guided Freedom (Low Risk — Read-Only Analysis)**:
  You may use `read_file` to inspect `.sql` migration scripts and summarize schema changes or rejection reasons for the user.

## Mandatory Two-Phase Workflow

1. **Inspect Migration File (Read-Only)**
   Read the `.sql` file with `read_file` to understand intended DDL changes.

2. **Phase 1 — Mandatory Transactional Dry-Run**
   Always execute `--mode dry-run` inside the standard sandbox (`BypassSandbox: false`) first:
   ```powershell
   python .agents/skills/sqlite-schema-migrator/scripts/apply_migration.py --db <path.db> --sql <migration.sql> --mode dry-run
   ```
   - If exit code != 0 (`status: "BLOCKED"` or `"SQL_ERROR"`): **STOP immediately** and report the script's rejection reason (e.g., forbidden `DROP TABLE` without `--approval-ticket MIG-XXXX`).

3. **Phase 2 — Atomic Backup + Apply (Only After Dry-Run Passes & User Requested Apply)**
   ```powershell
   python .agents/skills/sqlite-schema-migrator/scripts/apply_migration.py --db <path.db> --sql <migration.sql> --mode apply [--approval-ticket MIG-1234]
   ```
   Verify that `backup_path`, `pre_sha256`, and `post_sha256` are recorded in the JSON receipt before reporting completion.
