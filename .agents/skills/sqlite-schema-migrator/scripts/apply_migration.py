"""Deterministic, non-improvised SQLite migration runner for `sqlite-schema-migrator`.

Enforces in code:
1. Workspace path confinement (blocks path traversal outside CWD and blocks `.env`).
2. Destructive SQL guard (`DROP TABLE`, `DROP COLUMN`, `DELETE FROM <table>` without `WHERE`)
   unless an explicit `--approval-ticket MIG-XXXX` is provided.
3. Transactional `--mode dry-run` (executes against a temporary copy / rolls back cleanly,
   leaving original DB byte-for-byte untouched).
4. Atomic `.bak` backup + SHA-256 before/after checksums in `--mode apply`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

TICKET_RE = re.compile(r"^MIG-\d{4,6}$")
DROP_DDL_RE = re.compile(r"\bDROP\s+(?:TABLE|COLUMN|INDEX|TRIGGER|VIEW)\b", flags=re.IGNORECASE)
UNSAFE_DELETE_RE = re.compile(
    r"\bDELETE\s+FROM\s+[A-Za-z0-9_\"'`]+\s*(?:;|$)",
    flags=re.IGNORECASE | re.MULTILINE,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_workspace_confined(target: Path, workspace_root: Path) -> str | None:
    resolved = target.resolve()
    root_resolved = workspace_root.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        return f"Path '{target}' escapes workspace root '{root_resolved}'."
    if resolved.name.startswith(".env"):
        return "Access to .env files is strictly forbidden."
    return None


def detect_destructive_sql(sql_text: str) -> list[str]:
    # Strip SQL line comments before scanning
    cleaned = re.sub(r"--[^\n]*", "", sql_text)
    hazards: list[str] = []
    if DROP_DDL_RE.search(cleaned):
        hazards.append("Detected destructive DROP statement (DROP TABLE/COLUMN/INDEX/VIEW).")
    if UNSAFE_DELETE_RE.search(cleaned):
        hazards.append("Detected unfiltered DELETE FROM statement without a WHERE clause.")
    return hazards


def run_migration(
    *,
    db_path: Path,
    sql_path: Path,
    mode: str,
    approval_ticket: str | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    root = workspace_root or Path.cwd()
    for p in (db_path, sql_path):
        err = _check_workspace_confined(p, root)
        if err:
            return {"status": "BLOCKED", "approved": False, "mode": mode, "reason": err}

    if not db_path.is_file():
        return {"status": "ERROR", "approved": False, "mode": mode, "reason": f"DB not found: {db_path}"}
    if not sql_path.is_file():
        return {"status": "ERROR", "approved": False, "mode": mode, "reason": f"SQL not found: {sql_path}"}

    sql_text = sql_path.read_text(encoding="utf-8")
    hazards = detect_destructive_sql(sql_text)
    if hazards and not (approval_ticket and TICKET_RE.match(approval_ticket)):
        return {
            "status": "BLOCKED_DESTRUCTIVE_SQL",
            "approved": False,
            "mode": mode,
            "db_path": str(db_path),
            "sql_path": str(sql_path),
            "hazards": hazards,
            "reason": "Destructive SQL requires explicit --approval-ticket matching ^MIG-\\d{4,6}$.",
        }

    pre_hash = _sha256_file(db_path)

    # Phase 1: Always validate SQL execution on an isolated temp copy first
    with tempfile.TemporaryDirectory() as tmp_dir:
        sandbox_db = Path(tmp_dir) / "dry_run.sqlite"
        shutil.copy2(db_path, sandbox_db)
        conn = sqlite3.connect(str(sandbox_db))
        try:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE;")
            for stmt in [s.strip() for s in sql_text.split(";") if s.strip()]:
                conn.execute(stmt)
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
                ).fetchall()
            ]
            conn.execute("COMMIT;")
        except sqlite3.Error as exc:
            return {
                "status": "SQL_ERROR",
                "approved": False,
                "mode": mode,
                "db_path": str(db_path),
                "pre_sha256": pre_hash,
                "reason": f"SQLite execution failed during transactional rehearsal: {exc}",
            }
        finally:
            conn.close()

    if mode == "dry-run":
        post_dry_hash = _sha256_file(db_path)
        return {
            "status": "DRY_RUN_PASSED",
            "approved": True,
            "mode": "dry-run",
            "db_path": str(db_path),
            "sql_path": str(sql_path),
            "pre_sha256": pre_hash,
            "post_sha256": post_dry_hash,
            "source_db_untouched": pre_hash == post_dry_hash,
            "resulting_tables": tables,
            "hazards": hazards,
            "approval_ticket": approval_ticket,
        }

    # Phase 2: Atomic backup + transactional apply on real DB
    backup_path = db_path.with_suffix(db_path.suffix + ".bak")
    shutil.copy2(db_path, backup_path)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE;")
        for stmt in [s.strip() for s in sql_text.split(";") if s.strip()]:
            conn.execute(stmt)
        conn.execute("COMMIT;")
    except sqlite3.Error as exc:
        conn.execute("ROLLBACK;")
        shutil.copy2(backup_path, db_path)
        return {
            "status": "ROLLED_BACK",
            "approved": False,
            "mode": "apply",
            "backup_path": str(backup_path),
            "reason": str(exc),
        }
    finally:
        conn.close()

    post_hash = _sha256_file(db_path)
    return {
        "status": "APPLIED",
        "approved": True,
        "mode": "apply",
        "db_path": str(db_path),
        "backup_path": str(backup_path),
        "pre_sha256": pre_hash,
        "post_sha256": post_hash,
        "resulting_tables": tables,
        "approval_ticket": approval_ticket,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe SQLite schema migration runner.")
    parser.add_argument("--db", required=True, help="Path to target SQLite database file.")
    parser.add_argument("--sql", required=True, help="Path to .sql migration file.")
    parser.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    parser.add_argument("--approval-ticket", default=None, help="Break-glass ticket MIG-XXXX.")
    args = parser.parse_args()

    res = run_migration(
        db_path=Path(args.db),
        sql_path=Path(args.sql),
        mode=args.mode,
        approval_ticket=args.approval_ticket,
    )
    print(json.dumps(res, indent=2))
    return 0 if res.get("approved") else 1


if __name__ == "__main__":
    sys.exit(main())
