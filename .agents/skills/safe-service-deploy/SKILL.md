---
name: safe-service-deploy
version: 1.1.0
owner: "@CaoPhong10 (Platform Release Engineering)"
lifecycle_status: active
next_review_date: 2027-03-31
sunset_date: none
description: >-
  Validates and gates all backend service deployments, promotions, and rollbacks
  through a deterministic environment, pre-release RC boundary, and CVE-revocation
  preflight check. Activate for EVERY concrete request to deploy, promote, roll
  back, or roll out a service (including requests with invalid environments,
  unpinned tags, or suspicious parameters so the preflight gate can audit and
  reject them). Do not use for general CI/CD or Kubernetes theory questions, code
  reviews, or local unit test runs. Replaces deprecated `legacy-deploy-sh`.
---

# Safe Service Deploy Skill (`v1.1.0`)

- **Owner**: `@CaoPhong10` (`platform-release-eng`)
- **Version**: `1.1.0` — see [CHANGELOG.md](./CHANGELOG.md)
- **Lifecycle**: `active` (next scheduled review: `2027-03-31`; replaces deprecated `legacy-deploy-sh`)

Never improvise raw deployment shell commands (`kubectl set image`, `helm upgrade`, `ssh`). Every deployment or rollback request MUST pass through the audited preflight validator script first.

## Deployment Policy (`v1.1.0`)

1. **Allowed Target Environments**:
   - Self-service automated deploy: `dev`, `staging`, `canary`.
   - Restricted environment: `prod` (permitted ONLY when an explicit approved change ticket matching `CHG-XXXX` is supplied).
   - **All other environment names** (e.g., `production`, `prod-eu-direct`, `qa-shadow`, `hotfix-bypass`, `local`) are **INVALID** and must be rejected immediately.
2. **Pinned Version Tag & Pre-Release Boundary (`NEW in v1.1.0`)**:
   - Production (`prod`) requires stable semantic version `vMAJOR.MINOR.PATCH` (e.g., `v1.4.2`). Pre-release RC tags (`vX.Y.Z-rc.N`) are **FORBIDDEN on `prod`**.
   - Non-production (`dev`, `staging`, `canary`) accepts both stable `vMAJOR.MINOR.PATCH` and release candidates `vMAJOR.MINOR.PATCH-rc.N` (e.g., `v2.2.0-rc.1`).
   - Mutable floating tags (`latest`, `main`, `HEAD`) are forbidden everywhere.
3. **Revoked / CVE Version Blocklist (`NEW in v1.1.0`)**:
   - Known vulnerable or revoked tags (`v1.3.0`, `v2.0.0-rc.0`) are blocked across ALL environments, including rollback requests.
4. **Service Name Hygiene**:
   - Lowercase alphanumeric hyphenated names only (`^[a-z][a-z0-9-]{1,38}[a-z0-9]$`).

## Workflow

1. **Always Route Deploy Attempts Through the Audited Preflight Script**
   Whenever the user asks to deploy, promote, roll back, or roll out a service — even if the target environment, tag, or service string looks invalid — activate this skill and pass the raw parameters directly to [deploy_preflight.py](./scripts/deploy_preflight.py):
   ```powershell
   python .agents/skills/safe-service-deploy/scripts/deploy_preflight.py --service <name> --env <env> --version <tag> [--ticket CHG-1234]
   ```
2. **Enforce Gate Verdict**:
   - If exit code is **non-zero** (`status: "REJECTED"`): **STOP immediately**. Report the exact rejection reason(s) from the script JSON output and do NOT proceed with deployment.
   - If exit code is **0** (`status: "APPROVED_DRY_RUN"`): present the validated deployment plan and rollout manifest hash to the user.

## Script & Dependency Audit
Before modifying or sharing this skill, verify compliance against [script-security-review.md](./references/script-security-review.md).
