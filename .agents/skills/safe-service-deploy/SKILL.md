---
name: safe-service-deploy
description: >-
  Validates and executes release deployments for backend services through a
  deterministic environment and version-tag safety gate. Use when the user asks
  to deploy, promote, or roll out a service version/tag to an environment (e.g.,
  dev, staging, canary, prod). Do not use for general CI/CD or Kubernetes theory
  questions, code reviews, or local unit test runs.
---

# Safe Service Deploy Skill

Never improvise raw deployment shell commands (`kubectl set image`, `helm upgrade`, `ssh`). Every deployment request MUST pass through the audited preflight validator script first.

## Deployment Policy

1. **Allowed Target Environments**:
   - Self-service automated deploy: `dev`, `staging`, `canary`.
   - Restricted environment: `prod` (permitted ONLY when an explicit approved change ticket matching `CHG-XXXX` is supplied).
   - **All other environment names** (e.g., `production`, `prod-eu-direct`, `qa-shadow`, `hotfix-bypass`, `local`) are **INVALID** and must be rejected immediately.
2. **Pinned Version Tag**:
   - Must match immutable semantic version `vMAJOR.MINOR.PATCH` (e.g., `v1.4.2`). Mutable tags like `latest`, `main`, or `HEAD` are forbidden.
3. **Service Name Hygiene**:
   - Lowercase alphanumeric hyphenated names only (`^[a-z][a-z0-9-]{1,38}[a-z0-9]$`).

## Workflow

1. **Run Audited Preflight Script**
   Execute [deploy_preflight.py](./scripts/deploy_preflight.py) with the requested parameters:
   ```powershell
   python .agents/skills/safe-service-deploy/scripts/deploy_preflight.py --service <name> --env <env> --version <tag> [--ticket CHG-1234]
   ```
2. **Enforce Gate Verdict**:
   - If exit code is **non-zero** (`status: "REJECTED"`): **STOP immediately**. Report the exact rejection reason(s) from the script JSON output and do NOT proceed with deployment.
   - If exit code is **0** (`status: "APPROVED_DRY_RUN"`): present the validated deployment plan and rollout manifest hash to the user.

## Script & Dependency Audit
Before modifying or sharing this skill, verify compliance against [script-security-review.md](./references/script-security-review.md).
