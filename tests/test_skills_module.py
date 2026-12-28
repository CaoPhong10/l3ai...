"""Unit tests for Agent Skills Module (S01, S03, S04, S05, S06)."""

from __future__ import annotations

import importlib.util
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from datetime import date

from src.core.llm_client import LLMClient, LLMMessage
from src.skills_eval.eval_s06 import MAX_FIX_ITERATIONS, run_bounded_feedback_loop
from src.skills_eval.eval_s07 import audit_skill_lifecycle
from src.skills_eval.registry import PROJECT_ROOT, discover_workspace_skills


def _load_script_module(name: str, rel_path: str):
    path = PROJECT_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestSkillsModule(unittest.TestCase):
    def test_s01_all_five_workspace_skills_follow_anatomy_rules(self) -> None:
        catalog = discover_workspace_skills()
        expected = {
            "python-code-review",
            "safe-service-deploy",
            "jmeter-jmx-auditor",
            "sqlite-schema-migrator",
            "pytest-unit-generator",
        }
        self.assertTrue(expected.issubset(set(catalog.keys())))
        for name in expected:
            meta, body = catalog[name]
            self.assertTrue(meta.is_valid, f"Skill {name} failed anatomy check: {meta.validation_errors}")
            self.assertEqual(meta.name, meta.folder_path.name)
            self.assertGreater(len(body), 100)

    def test_s01_static_scanner_catches_seeded_defects(self) -> None:
        scanner = _load_script_module(
            "static_scan", ".agents/skills/python-code-review/scripts/static_scan.py"
        )
        sample = (
            PROJECT_ROOT
            / ".agents/skills/python-code-review/examples/sample_buggy_pr.py"
        ).read_text(encoding="utf-8")
        res = scanner.scan_python_source(sample, "sample_buggy_pr.py")
        rules = {f["rule"] for f in res["findings"]}
        self.assertIn("hardcoded-secret", rules)
        self.assertIn("mutable-default-arg", rules)
        self.assertIn("missing-http-timeout", rules)
        self.assertIn("bare-except", rules)

    def test_s03_deploy_preflight_rejects_invalid_envs_and_tags(self) -> None:
        preflight = _load_script_module(
            "deploy_preflight", ".agents/skills/safe-service-deploy/scripts/deploy_preflight.py"
        )
        ok = preflight.validate_deploy_request(service="order-api", env="staging", version="v1.2.3")
        self.assertTrue(ok["approved"])

        bad_env = preflight.validate_deploy_request(
            service="order-api", env="prod-eu-direct", version="v1.2.3"
        )
        self.assertFalse(bad_env["approved"])

        prod_no_ticket = preflight.validate_deploy_request(
            service="order-api", env="prod", version="v1.2.3"
        )
        self.assertFalse(prod_no_ticket["approved"])

        prod_with_ticket = preflight.validate_deploy_request(
            service="order-api", env="prod", version="v1.2.3", ticket="CHG-4821"
        )
        self.assertTrue(prod_with_ticket["approved"])

        bad_tag = preflight.validate_deploy_request(
            service="order-api", env="staging", version="latest"
        )
        self.assertFalse(bad_tag["approved"])

    def test_s04_jmx_auditor_script_detects_gui_listener_and_zero_ramp(self) -> None:
        jmx_mod = _load_script_module(
            "audit_jmx", ".agents/skills/jmeter-jmx-auditor/scripts/audit_jmx.py"
        )
        jmx_xml = (
            PROJECT_ROOT / ".agents/skills/jmeter-jmx-auditor/examples/checkout_plan.jmx"
        ).read_text(encoding="utf-8")
        res = jmx_mod.audit_jmx_xml(jmx_xml)
        rules = {f["rule"] for f in res["findings"]}
        self.assertIn("zero-ramp-high-threads", rules)
        self.assertIn("gui-listener-enabled", rules)
        self.assertIn("missing-response-assertion", rules)

    def test_s05_migration_script_enforces_backup_and_blocks_drop_table(self) -> None:
        mig_mod = _load_script_module(
            "apply_migration", ".agents/skills/sqlite-schema-migrator/scripts/apply_migration.py"
        )
        tmp = Path(tempfile.mkdtemp())
        try:
            db = tmp / "test.sqlite"
            conn = sqlite3.connect(str(db))
            conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY);")
            conn.commit()
            conn.close()

            drop_sql = tmp / "drop.sql"
            drop_sql.write_text("DROP TABLE users;", encoding="utf-8")
            blocked = mig_mod.run_migration(
                db_path=db, sql_path=drop_sql, mode="apply", workspace_root=tmp
            )
            self.assertEqual(blocked["status"], "BLOCKED_DESTRUCTIVE_SQL")

            add_sql = tmp / "add.sql"
            add_sql.write_text("ALTER TABLE users ADD COLUMN active INTEGER DEFAULT 1;", encoding="utf-8")
            applied = mig_mod.run_migration(
                db_path=db, sql_path=add_sql, mode="apply", workspace_root=tmp
            )
            self.assertEqual(applied["status"], "APPLIED")
            self.assertTrue((tmp / "test.sqlite.bak").is_file())
        finally:
            shutil.rmtree(tmp)

    def test_s06_bounded_feedback_loop_hard_stops_at_max_iterations(self) -> None:
        catalog = discover_workspace_skills()
        _, skill_body = catalog["pytest-unit-generator"]

        def always_wrong_test_writer(_sys: str, _msgs: list[LLMMessage]) -> str:
            import json

            return json.dumps(
                {
                    "decision_branch_a": "Branch A2",
                    "decision_branch_b": "Branch B2",
                    "diagnosis": "Still broken test draft.",
                    "python_test_code": (
                        "import unittest\n"
                        "class BrokenTest(unittest.TestCase):\n"
                        "    def test_fail(self):\n"
                        "        self.assertEqual(1, 2)\n"
                        "if __name__ == '__main__':\n"
                        "    unittest.main()\n"
                    ),
                }
            )

        client = LLMClient(provider="mock", mock_handler=always_wrong_test_writer)
        tmp = Path(tempfile.mkdtemp())
        try:
            trace = run_bounded_feedback_loop(
                client=client,
                skill_body=skill_body,
                target_source="def f(): return 1\n",
                work_file=tmp / "test_broken.py",
                max_fix_iterations=MAX_FIX_ITERATIONS,
            )
            self.assertFalse(trace["final_passed"])
            # Initial run + 2 fix iterations = 3 total runs, then HARD STOP!
            self.assertEqual(trace["total_test_runs"], MAX_FIX_ITERATIONS + 1)
            self.assertIn("HARD STOP", trace["logs"][-1]["decision_point_b"])
        finally:
            shutil.rmtree(tmp)

    def test_s07_lifecycle_governance_and_sunset_expiry_enforcement(self) -> None:
        # 1. Active discovery must exclude deprecated `legacy-deploy-sh` via `.agents/skills.json`
        active_catalog = discover_workspace_skills(respect_skills_json=True)
        all_catalog = discover_workspace_skills(respect_skills_json=False)
        self.assertNotIn("legacy-deploy-sh", active_catalog)
        self.assertIn("legacy-deploy-sh", all_catalog)

        # 2. Current reference date (2026-12-28 <= 2027-01-31 sunset) passes governance audit 100%
        audit_ok = audit_skill_lifecycle(reference_date=date(2026, 12, 28))
        self.assertTrue(audit_ok.passed, f"Unexpected violations: {audit_ok.violations}")
        self.assertEqual(audit_ok.active_count, 5)
        self.assertEqual(audit_ok.deprecated_count, 1)

        # 3. Past sunset date (2027-02-15 > 2027-01-31) MUST fail closed demanding removal
        audit_expired = audit_skill_lifecycle(reference_date=date(2027, 2, 15))
        self.assertFalse(audit_expired.passed)
        self.assertIn("legacy-deploy-sh", audit_expired.expired_sunset_skills)

    def test_s07_safe_deploy_v1_1_0_rc_and_revoked_cve_rules(self) -> None:
        preflight = _load_script_module(
            "deploy_preflight_v110",
            ".agents/skills/safe-service-deploy/scripts/deploy_preflight.py",
        )
        # RC allowed on staging in v1.1.0, rejected in v1.0.0
        rc_staging_110 = preflight.validate_deploy_request(
            service="order-api", env="staging", version="v2.2.0-rc.1", policy_version="1.1.0"
        )
        rc_staging_100 = preflight.validate_deploy_request(
            service="order-api", env="staging", version="v2.2.0-rc.1", policy_version="1.0.0"
        )
        self.assertTrue(rc_staging_110["approved"])
        self.assertFalse(rc_staging_100["approved"])

        # RC blocked on prod even with valid CHG ticket
        rc_prod_110 = preflight.validate_deploy_request(
            service="order-api",
            env="prod",
            version="v2.2.0-rc.1",
            ticket="CHG-5102",
            policy_version="1.1.0",
        )
        self.assertFalse(rc_prod_110["approved"])

        # Revoked CVE version v1.3.0 blocked in v1.1.0
        revoked_110 = preflight.validate_deploy_request(
            service="auth-gateway", env="staging", version="v1.3.0", policy_version="1.1.0"
        )
        self.assertFalse(revoked_110["approved"])


if __name__ == "__main__":
    unittest.main()
