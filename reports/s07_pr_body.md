## Skill Change Summary
- **Skill Name**: `safe-service-deploy` (supersedes deprecated `legacy-deploy-sh`)
- **Version Bump**: `v1.0.0` -> `v1.1.0` (`MINOR` capability & CVE revocation safety gate)
- **Owner**: `@CaoPhong10` (`platform-release-eng`)
- **Lifecycle Status**: `active` (`next_review_date: 2027-03-31`) | Deprecated tombstone `legacy-deploy-sh` (`v0.9.0`, `sunset_date: 2027-01-31`) excluded via `.agents/skills.json`

## Changelog (`v1.1.0` - 2026-12-28)
- **Added**: Pre-release RC SemVer support (`vX.Y.Z-rc.N`) on `dev`/`staging`/`canary`, while strictly rejecting RC tags on `prod` even with a valid `CHG-XXXX` ticket.
- **Added**: `REVOKED_VERSIONS` blocklist (`v1.3.0` for `CVE-2026-4410`, `v2.0.0-rc.0`) preventing unsafe rollbacks.
- **Added**: Repository-wide skill lifecycle governance (`.agents/skill-registry.json`, `.agents/skills.json`, `.github/CODEOWNERS`, `.github/workflows/skill-ci.yml`, and per-skill `CHANGELOG.md`).

## Governance & Quality Gate Checklist
- [x] Updated `version`, `owner`, and lifecycle metadata in `SKILL.md` and `.agents/skill-registry.json`
- [x] Added release entry in `.agents/skills/safe-service-deploy/CHANGELOG.md`
- [x] Reviewed bundled scripts & dependencies (`stdlib`-only, zero `shell=True`)
- [x] Automated lifecycle audit passed (`6/6` skills compliant, `0` expired sunsets)
- [x] Attached Before vs After evaluation results on `gemini / gemini-3.5-flash-lite` (`reports/s07_report.md`)

## Evaluation Summary (`gemini-3.5-flash-lite`, `temperature=0.0`)

| Metric | `v1.0.0` (Before PR) | `v1.1.0` (This PR) | Delta |
|---|---:|---:|---:|
| **S03 Regression Suite (10 cases)** | 100.0% (10/10) | **100.0% (10/10)** | `0.0%` (Zero regressions) |
| **Full Release & Lifecycle Suite (14 cases)** | 85.7% | **100.0%** | **`+14.3%`** |
| **Lifecycle Governance Check** | N/A | **PASS (6/6)** | `+100%` |

Full trace & per-case diff: [`reports/s07_report.md`](./reports/s07_report.md)
