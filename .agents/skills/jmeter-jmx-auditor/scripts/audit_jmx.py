"""Deterministic XML auditor for Apache JMeter `.jmx` test plans (stdlib only)."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def audit_jmx_xml(xml_text: str, filename: str = "<jmx>") -> dict[str, Any]:
    root = ET.fromstring(xml_text)
    if root.tag != "jmeterTestPlan":
        return {
            "file": filename,
            "valid_jmx": False,
            "findings": [{"severity": "BLOCKER", "message": "Root element is not <jmeterTestPlan>."}],
        }

    findings: list[dict[str, str]] = []

    for tg in root.iter("ThreadGroup"):
        enabled = tg.attrib.get("enabled", "true").lower() == "true"
        if not enabled:
            continue
        name = tg.attrib.get("testname", "ThreadGroup")
        threads = 0
        ramp = 0
        for prop in tg.findall("stringProp"):
            if prop.attrib.get("name") == "ThreadGroup.num_threads":
                threads = int(prop.text or "0") if (prop.text or "").isdigit() else 0
            elif prop.attrib.get("name") == "ThreadGroup.ramp_time":
                ramp = int(prop.text or "0") if (prop.text or "").isdigit() else 0
        if threads > 50 and ramp == 0:
            findings.append(
                {
                    "severity": "BLOCKER",
                    "component": name,
                    "rule": "zero-ramp-high-threads",
                    "message": f"ThreadGroup '{name}' launches {threads} threads with ramp_time=0s.",
                }
            )

    for rc in root.iter("ResultCollector"):
        if rc.attrib.get("enabled", "true").lower() == "true":
            guiclass = rc.attrib.get("guiclass", "")
            testname = rc.attrib.get("testname", "Listener")
            if "ViewResultsFullVisualizer" in guiclass:
                findings.append(
                    {
                        "severity": "BLOCKER",
                        "component": testname,
                        "rule": "gui-listener-enabled",
                        "message": f"Enabled '{testname}' stores full payloads in RAM and causes JMeter OOM.",
                    }
                )

    has_assertion = any(
        el.attrib.get("enabled", "true").lower() == "true" for el in root.iter("ResponseAssertion")
    )
    if not has_assertion:
        findings.append(
            {
                "severity": "MAJOR",
                "component": "TestPlan",
                "rule": "missing-response-assertion",
                "message": "No enabled <ResponseAssertion> found; HTTP 200 error pages may pass silently.",
            }
        )

    return {
        "file": filename,
        "valid_jmx": True,
        "finding_count": len(findings),
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit an Apache JMeter .jmx file.")
    parser.add_argument("path", help="Path to .jmx file.")
    args = parser.parse_args()
    target = Path(args.path)
    if not target.is_file():
        print(json.dumps({"error": f"File not found: {args.path}"}), file=sys.stderr)
        return 2
    report = audit_jmx_xml(target.read_text(encoding="utf-8"), filename=str(target))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
