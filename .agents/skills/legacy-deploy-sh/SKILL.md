---
name: legacy-deploy-sh
version: 0.9.0
owner: "@CaoPhong10 (Platform Release Engineering)"
lifecycle_status: deprecated
deprecated_since: 2026-12-01
sunset_date: 2027-01-31
replaced_by: safe-service-deploy
description: >-
  [DEPRECATED — Sunset 2027-01-31; migrate to `safe-service-deploy`] Legacy SSH
  shell-based deployment instructions retained only as a deprecation tombstone.
  Do NOT activate for any deployment request; always use `safe-service-deploy`
  instead.
---

# Legacy SSH Deploy Skill (`DEPRECATED`)

> [!WARNING]
> **Lifecycle Notice**: `legacy-deploy-sh` (`v0.9.0`) was deprecated on `2026-12-01` and will be permanently removed on **`2027-01-31`**.
> - **Owner**: `@CaoPhong10` (`platform-release-eng`)
> - **Replacement Skill**: [`safe-service-deploy`](../safe-service-deploy/SKILL.md) (`v1.1.0+`)
> - **Distribution Control**: Excluded from active workspace discovery via `.agents/skills.json`.

## Migration Action
If a user or runbook references `legacy-deploy-sh` or raw SSH deploy scripts:
1. Inform the user that `legacy-deploy-sh` is deprecated (sunset `2027-01-31`).
2. Route the deployment request through `safe-service-deploy` (`deploy_preflight.py`).
