---
name: jmeter-jmx-auditor
version: 1.0.0
owner: "@CaoPhong10 (Performance Engineering)"
lifecycle_status: active
next_review_date: 2027-06-30
sunset_date: none
description: >-
  Audits Apache JMeter `.jmx` XML test plan files for thread-group ramp-up risks,
  enabled GUI listeners (`View Results Tree`), missing response assertions, and
  hardcoded target hosts. Use ONLY when the user provides, uploads, or asks to
  inspect, validate, or fix a concrete `.jmx` file or raw `<jmeterTestPlan>` XML
  snippet. Do NOT use for conceptual load-testing theory questions (e.g., latency
  percentiles, throughput, Little's Law, soak vs spike testing), general capacity
  planning advice, or scripts for sibling load-testing tools such as k6 (`.js`),
  Locust (`locustfile.py`), or Gatling (`.scala`).
---

# JMeter `.jmx` Test Plan Auditor

Inspect concrete Apache JMeter `.jmx` XML test plans before non-GUI load execution.

## Workflow

1. **Verify Target Artifact**
   Confirm the user provided a `.jmx` file path or `<jmeterTestPlan>` XML content. If the request is purely conceptual load-testing theory without a `.jmx` artifact, do not run this workflow.

2. **Run Deterministic XML Audit Script**
   Execute [audit_jmx.py](./scripts/audit_jmx.py):
   ```powershell
   python .agents/skills/jmeter-jmx-auditor/scripts/audit_jmx.py <path-to-plan.jmx>
   ```

3. **Report Prioritized Findings**
   - **`BLOCKER`**: Enabled `ResultCollector` (`View Results Tree`) or `ramp_time == 0` with `num_threads > 50` (causes JMeter OOM or accidental thundering-herd spike).
   - **`MAJOR`**: `HTTPSamplerProxy` missing response/duration assertions or hardcoding production domain literals instead of `${__P(host,...)}`.
   - Provide exact XML property fixes and the recommended headless CLI command (`jmeter -n -t plan.jmx -l results.jtl`).
