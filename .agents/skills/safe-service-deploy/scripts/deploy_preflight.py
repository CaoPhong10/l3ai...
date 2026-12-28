"""Audited stdlib-only preflight gate for `safe-service-deploy`.

Security review guarantees:
- Zero third-party dependencies (Python standard library only: argparse, hashlib, json, re, sys).
- Zero shell invocation (`os.system` / `subprocess` not imported; cannot execute injected commands).
- Deterministic allow-list validation on `env`, `service`, `version`, and `ticket`.
- Non-zero exit code (1) on any policy violation so downstream pipelines halt reliably.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

AUTO_ALLOWED_ENVS = frozenset({"dev", "staging", "canary"})
RESTRICTED_PROD_ENV = "prod"
ALL_KNOWN_ENVS = AUTO_ALLOWED_ENVS | {RESTRICTED_PROD_ENV}

SERVICE_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,38}[a-z0-9]$")
SEMVER_PATTERN = re.compile(r"^v\d+\.\d+\.\d+$")
TICKET_PATTERN = re.compile(r"^CHG-\d{4,6}$")


def validate_deploy_request(
    *,
    service: str,
    env: str,
    version: str,
    ticket: str | None = None,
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

    if not SEMVER_PATTERN.match(version):
        reasons.append(
            f"Invalid version tag '{version}': mutable tags (e.g., 'latest', 'main') are forbidden; require ^v\\d+\\.\\d+\\.\\d+$."
        )

    if reasons:
        return {
            "status": "REJECTED",
            "approved": False,
            "service": service,
            "env": env,
            "version": version,
            "ticket": ticket,
            "rejection_reasons": reasons,
        }

    manifest_key = f"{service}:{env}:{version}:{ticket or 'none'}"
    plan_hash = hashlib.sha256(manifest_key.encode("utf-8")).hexdigest()[:12]
    return {
        "status": "APPROVED_DRY_RUN",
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
    parser.add_argument("--version", required=True, help="Immutable semantic version tag (vX.Y.Z).")
    parser.add_argument("--ticket", default=None, help="Optional change-management ticket (CHG-XXXX).")
    args = parser.parse_args()

    verdict = validate_deploy_request(
        service=args.service.strip(),
        env=args.env.strip(),
        version=args.version.strip(),
        ticket=args.ticket.strip() if args.ticket else None,
    )
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["approved"] else 1


if __name__ == "__main__":
    sys.exit(main())
