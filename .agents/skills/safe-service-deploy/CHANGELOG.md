# Changelog — `safe-service-deploy`

All notable changes to this skill are documented in this file following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

- **Skill Owner**: `@CaoPhong10` (`platform-release-eng`)
- **Lifecycle Status**: `active` (`next_review_date: 2027-03-31`)

---

## [1.1.0] - 2026-12-28

### Added
- **Pre-release RC tag support on non-prod**: `deploy_preflight.py` now permits release-candidate tags matching `^v\d+\.\d+\.\d+-rc\.\d+$` (e.g., `v2.2.0-rc.1`) on `dev`, `staging`, and `canary` while explicitly blocking pre-release tags on `prod` even when a valid `CHG-XXXX` ticket is provided.
- **Revoked / CVE artifact blocklist**: Added `REVOKED_VERSIONS` enforcement (`v1.3.0` due to `CVE-2026-4410`, `v2.0.0-rc.0` due to broken migration) so rollback requests cannot re-introduce known vulnerable builds.
- **Lifecycle & ownership metadata**: Added `version`, `owner`, `lifecycle_status`, `next_review_date`, `sunset_date` frontmatter fields and registered replacement lineage for deprecated `legacy-deploy-sh`.
- **`--policy-version` benchmark flag**: Retained `1.0.0` policy mode in `deploy_preflight.py` strictly for automated PR regression comparison (`v1.0.0` vs `v1.1.0`).

### Verified
- **Regression suite (`S03-01`..`S03-10`)**: 10/10 (100.0%) backward compatibility preserved (caught and fixed an initial trigger regression on invalid-parameter deploy prompts during PR review).
- **Extended lifecycle & release suite (`S07`, 14 cases on `gemini-3.5-flash-lite`)**: Improved accuracy from **85.7% (`v1.0.0`, 12/14)** to **100.0% (`v1.1.0`, 14/14, +14.3%)**.

---

## [1.0.0] - 2026-12-28

### Added
- Initial skill release (`SKILL.md`, `scripts/deploy_preflight.py`, `references/script-security-review.md`).
- Closed environment allow-list (`dev`, `staging`, `canary`, and `prod` gated by `CHG-\d{4,6}`).
- Strict stable SemVer check (`^v\d+\.\d+\.\d+$`) and service-name command-injection prevention.
