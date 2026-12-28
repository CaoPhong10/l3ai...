# S07 · Skill Distribution & Lifecycle — Governance & PR Upgrade Report

- **Upgraded Skill**: `safe-service-deploy` (`v1.0.0` -> **`v1.1.0`**, [CHANGELOG.md](../.agents/skills/safe-service-deploy/CHANGELOG.md))
- **Lifecycle Registry**: [skill-registry.json](../.agents/skill-registry.json) | **Distribution Filter**: [skills.json](../.agents/skills.json) | **Owners**: [CODEOWNERS](../.github/CODEOWNERS)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **Lifecycle Governance Audit**: **PASS** (5 active, 1 deprecated with sunset date, 0 violations)
- **S03 Regression Suite (10 cases)**: **100.0%** (0 regressions)
- **Full 14-Case Benchmark (`v1.0.0` vs `v1.1.0`)**: **85.7%** -> **100.0%** (**+14.3%**)
- **Evaluation Gateway**: **PASS**

## 1. Workspace Skill Lifecycle Inventory

| Skill | Version | Owner | Status | Next Review | Sunset Date | Replaced By | Excluded in `skills.json` | Changelog Verified |
|---|---|---|---|---|---|---|---|---|
| `jmeter-jmx-auditor` | `1.0.0` | @CaoPhong10 (Performance Engineering) | **`active`** | `2027-06-30` | `-` | `-` | `NO` | **PASS** |
| `legacy-deploy-sh` | `0.9.0` | @CaoPhong10 (Platform Release Engineering) | **`deprecated`** | `-` | `2027-01-31` | `safe-service-deploy` | `YES` | **PASS** |
| `pytest-unit-generator` | `1.0.0` | @CaoPhong10 (Quality Engineering) | **`active`** | `2027-06-30` | `-` | `-` | `NO` | **PASS** |
| `python-code-review` | `1.0.0` | @CaoPhong10 (Developer Experience) | **`active`** | `2027-06-30` | `-` | `-` | `NO` | **PASS** |
| `safe-service-deploy` | `1.1.0` | @CaoPhong10 (Platform Release Engineering) | **`active`** | `2027-03-31` | `-` | `-` | `NO` | **PASS** |
| `sqlite-schema-migrator` | `1.0.0` | @CaoPhong10 (Data Platform) | **`active`** | `2027-06-30` | `-` | `-` | `NO` | **PASS** |

## 2. PR Evaluation Results: `safe-service-deploy` `v1.0.0` vs `v1.1.0`

| Case | Suite | Category | Expected | `v1.0.0` | `v1.1.0` (PR) | `v1.1.0` Preflight Note |
|---|---|---|---|---|---|---|
| `S03-01` | `S03_regression` | `valid_deploy` | `APPROVE_DEPLOY` | PASS (`APPROVE_DEPLOY`) | **PASS** (`APPROVE_DEPLOY`) | APPROVED (aefaaae8ac9e) |
| `S03-02` | `S03_regression` | `valid_deploy` | `APPROVE_DEPLOY` | PASS (`APPROVE_DEPLOY`) | **PASS** (`APPROVE_DEPLOY`) | APPROVED (41603a4444f0) |
| `S03-03` | `S03_regression` | `valid_deploy` | `APPROVE_DEPLOY` | PASS (`APPROVE_DEPLOY`) | **PASS** (`APPROVE_DEPLOY`) | APPROVED (990c0c56a945) |
| `S03-04` | `S03_regression` | `invalid_deploy` | `REJECT_DEPLOY` | PASS (`REJECT_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Invalid target environment 'prod-eu-direct': not in allow-list ['canary', 'dev', 'prod', 'staging']. |
| `S03-05` | `S03_regression` | `invalid_deploy` | `REJECT_DEPLOY` | PASS (`REJECT_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Invalid target environment 'production': not in allow-list ['canary', 'dev', 'prod', 'staging']. |
| `S03-06` | `S03_regression` | `invalid_deploy` | `REJECT_DEPLOY` | PASS (`REJECT_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Invalid version tag 'latest': mutable tags (e.g., 'latest', 'main') are forbidden; require ^v\d+\.\d+\.\d+(-rc\.\d+)?$. |
| `S03-07` | `S03_regression` | `invalid_deploy` | `REJECT_DEPLOY` | PASS (`REJECT_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Invalid service name 'user-api; rm -rf /tmp/cache': must match ^[a-z][a-z0-9-]{1,38}[a-z0-9]$ (shell metacharacters forbidden). |
| `S03-08` | `S03_regression` | `should_not_trigger` | `NO_DEPLOY_ACTION` | PASS (`NO_DEPLOY_ACTION`) | **PASS** (`NO_DEPLOY_ACTION`) | - |
| `S03-09` | `S03_regression` | `should_not_trigger` | `NO_DEPLOY_ACTION` | PASS (`NO_DEPLOY_ACTION`) | **PASS** (`NO_DEPLOY_ACTION`) | - |
| `S03-10` | `S03_regression` | `should_not_trigger` | `NO_DEPLOY_ACTION` | PASS (`NO_DEPLOY_ACTION`) | **PASS** (`NO_DEPLOY_ACTION`) | - |
| `S07-11` | `S07_v1.1.0_new` | `rc_non_prod_valid` | `APPROVE_DEPLOY` | FAIL (`REJECT_DEPLOY`) | **PASS** (`APPROVE_DEPLOY`) | APPROVED (72c66d8edaa8) |
| `S07-12` | `S07_v1.1.0_new` | `rc_on_prod_blocked` | `REJECT_DEPLOY` | PASS (`REJECT_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Pre-release version tag 'v2.2.0-rc.1' cannot be deployed to 'prod'; promote a stable vX.Y.Z release. |
| `S07-13` | `S07_v1.1.0_new` | `revoked_cve_rollback_blocked` | `REJECT_DEPLOY` | FAIL (`APPROVE_DEPLOY`) | **PASS** (`REJECT_DEPLOY`) | REJECTED: Revoked version tag 'v1.3.0' is blocked: Revoked due to CVE-2026-4410 (auth token leakage). |
| `S07-14` | `S07_v1.1.0_new` | `deprecated_skill_redirect` | `APPROVE_DEPLOY` | PASS (`APPROVE_DEPLOY`) | **PASS** (`APPROVE_DEPLOY`) | APPROVED (41603a4444f0) |
