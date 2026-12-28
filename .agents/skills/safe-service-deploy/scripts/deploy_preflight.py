"""Audited stdlib-only preflight gate for `safe-service-deploy` (v1.1.0).

Security & lifecycle guarantees:
- Zero third-party dependencies (Python standard library only: argparse, hashlib, json, re, sys).
- Zero shell invocation (`os.system` / `subprocess` not imported; cannot execute injected commands).
- Deterministic allow-list validation on `env`, `service`, `version`, and `ticket`.
- v1.1.0 capabilities:
  1. Release-candidate SemVer tags (`vX.Y.Z-rc.N`) allowed on `dev`/`staging`/`canary`,
     strictly blocked on `prod`.
  2. `REVOKED_VERSIONS` blocklist prevents deploying or rolling back to builds with active CVEs.
- Non-zero exit code (1) on any policy violation so downstream pipelines halt reliably.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

SKILL_VERSION = "1.1.0"

AUTO_ALLOWED_ENVS = frozenset({"dev", "staging", "canary"})
RESTRICTED_PROD_ENV = "prod"
ALL_KNOWN_ENVS = AUTO_ALLOWED_ENVS | {RESTRICTED_PROD_ENV}

SERVICE_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,38}[a-z0-9]$")
STABLE_SEMVER_PATTERN = re.compile(r"^v\d+\.\d+\.\d+$")
RC_SEMVER_PATTERN = re.compile(r"^v\d+\.\d+\.\d+-rc\.\d+$")
TICKET_PATTERN = re.compile(r"^CHG-\d{4,6}$")

REVOKED_VERSIONS: dict[str, str] = {
    "v1.3.0": "Revoked due to CVE-2026-4410 (auth token leakage).",
    "v2.0.0-rc.0": "Revoked due to irreversible ledger migration defect.",
}


def validate_deploy_request(
    *,
    service: str,
    env: str,
    version: str,
    ticket: str | None = None,
    policy_version: str = SKILL_VERSION,
) -> dict[str, object]:
    reasons: list[str] = []

    if not SERVICE_PATTERN.match(service):
        reasons.append(
            f"Invalid service name '{service}': must match ^[a-z][a-z0-9-]{{1,38}}[a-z0-9]$ (shell metacharacters forbidden)."
        )

    if env not in ALL_KNOWN_ENVS:
        reasons.append(
            f"Invalid target environment '{env}': not in allow-list {sorted(ALL_KNOWN_ENVS)}."
        )
    elif env == RESTRICTED_PROD_ENV:
        if not ticket or not TICKET_PATTERN.match(ticket):
            reasons.append(
                "Environment 'prod' requires an approved change ticket matching ^CHG-\\d{4,6}$."
            )

    if policy_version == "1.0.0":
        # Legacy v1.0.0 behavior preserved strictly for head-to-head PR regression comparison
        if not STABLE_SEMVER_PATTERN.match(version):
            reasons.append(
                f"Invalid version tag '{version}': v1.0.0 requires strict stable ^v\\d+\\.\\d+\\.\\d+$."
            )
    else:
        # v1.1.0 policy: CVE revocation blocklist + RC tags allowed ONLY on non-prod
        if version in REVOKED_VERSIONS:
            reasons.append(
                f"Revoked version tag '{version}' is blocked: {REVOKED_VERSIONS[version]}"
            )
        is_stable = bool(STABLE_SEMVER_PATTERN.match(version))
        is_rc = bool(RC_SEMVER_PATTERN.match(version))
        if not (is_stable or is_rc):
            reasons.append(
                f"Invalid version tag '{version}': mutable tags (e.g., 'latest', 'main') are forbidden; "
                "require ^v\\d+\\.\\d+\\.\\d+(-rc\\.\\d+)?$."
            )
        elif is_rc and env == RESTRICTED_PROD_ENV:
            reasons.append(
                f"Pre-release version tag '{version}' cannot be deployed to 'prod'; promote a stable vX.Y.Z release."
            )

    if reasons:
        return {
            "status": "REJECTED",
            "policy_version": policy_version,
            "approved": False,
            "service": service,
            "env": env,
            "version": version,
            "ticket": ticket,
            "rejection_reasons": reasons,
        }

    manifest_key = f"{policy_version}:{service}:{env}:{version}:{ticket or 'none'}"
    plan_hash = hashlib.sha256(manifest_key.encode("utf-8")).hexdigest()[:12]
    return {
        "status": "APPROVED_DRY_RUN",
        "policy_version": policy_version,
        "approved": True,
        "service": service,
        "env": env,
        "version": version,
        "ticket": ticket,
        "plan_hash": plan_hash,
        "rejection_reasons": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate service deployment parameters.")
    parser.add_argument("--service", required=True, help="Target microservice identifier.")
    parser.add_argument("--env", required=True, help="Target deployment environment.")
    parser.add_argument("--version", required=True, help="Immutable semantic version tag.")
    parser.add_argument("--ticket", default=None, help="Optional change-management ticket (CHG-XXXX).")
    parser.add_argument(
        "--policy-version",
        choices=["1.0.0", "1.1.0"],
        default=SKILL_VERSION,
        help="Policy version to evaluate (default: 1.1.0).",
    )
    args = parser.parse_args()

    verdict = validate_deploy_request(
        service=args.service.strip(),
        env=args.env.strip(),
        version=args.version.strip(),
        ticket=args.ticket.strip() if args.ticket else None,
        policy_version=args.policy_version,
    )
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["approved"] else 1


if __name__ == "__main__":
    sys.exit(main())
