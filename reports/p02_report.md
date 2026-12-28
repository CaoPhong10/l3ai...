# P02 · Few-Shot Examples — Holdout Comparison Report


- **Holdout Set**: `holdout-v1.0.0` (12 frozen bug reports, 0 overlap with few-shot examples)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite` (`temperature=0.0`)
- **Best Version**: `v2_few_shot`
- **Gain vs Baseline (`v1_zero_shot`)**: Exact Match **+25.0%**, Composite Field Score **+8.3%**
- **Evaluation Gateway (>=90% schema-valid + measurable gain)**: **PASS**

## Version Comparison Table (Unchanged Holdout Set)

| Version | # Examples | Schema Valid | Severity Acc | Category Acc | Team Acc | Needs Info Acc | Composite Score | Exact Match (4/4) | Retries |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `v1_zero_shot` | 0 | 100.0% | 83.3% | 83.3% | 100.0% | 100.0% | 91.7% | **75.0%** | 0 |
| `v2_few_shot` | 4 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | **100.0%** | 0 |
| `v3_few_shot_cot` | 5 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | **100.0%** | 0 |

## Per-Ticket Holdout Diff (Baseline vs Best)

| Ticket | Expected (`sev / cat / team`) | `v1_zero_shot` | `v2_few_shot` |
|---|---|---|---|
| `BUG-H01` | `P0_critical / security_auth / platform_security` | PASS (`P0_critical / security_auth / platform_security`) | PASS (`P0_critical / security_auth / platform_security`) |
| `BUG-H02` | `P0_critical / data_integrity / payments_billing` | PASS (`P0_critical / data_integrity / payments_billing`) | PASS (`P0_critical / data_integrity / payments_billing`) |
| `BUG-H03` | `P1_high / ui_ux / frontend_web` | MISS (`P2_medium / functional_logic / frontend_web`) | PASS (`P1_high / ui_ux / frontend_web`) |
| `BUG-H04` | `P1_high / performance_reliability / core_backend` | PASS (`P1_high / performance_reliability / core_backend`) | PASS (`P1_high / performance_reliability / core_backend`) |
| `BUG-H05` | `P2_medium / functional_logic / payments_billing` | MISS (`P3_low / functional_logic / payments_billing`) | PASS (`P2_medium / functional_logic / payments_billing`) |
| `BUG-H06` | `P2_medium / functional_logic / core_backend` | MISS (`P2_medium / data_integrity / core_backend`) | PASS (`P2_medium / functional_logic / core_backend`) |
| `BUG-H07` | `P3_low / ui_ux / frontend_web` | PASS (`P3_low / ui_ux / frontend_web`) | PASS (`P3_low / ui_ux / frontend_web`) |
| `BUG-H08` | `P3_low / insufficient_info / triage_support` | PASS (`P3_low / insufficient_info / triage_support`) | PASS (`P3_low / insufficient_info / triage_support`) |
| `BUG-H09` | `P0_critical / security_auth / platform_security` | PASS (`P0_critical / security_auth / platform_security`) | PASS (`P0_critical / security_auth / platform_security`) |
| `BUG-H10` | `P1_high / performance_reliability / payments_billing` | PASS (`P1_high / performance_reliability / payments_billing`) | PASS (`P1_high / performance_reliability / payments_billing`) |
| `BUG-H11` | `P3_low / ui_ux / frontend_web` | PASS (`P3_low / ui_ux / frontend_web`) | PASS (`P3_low / ui_ux / frontend_web`) |
| `BUG-H12` | `P3_low / insufficient_info / triage_support` | PASS (`P3_low / insufficient_info / triage_support`) | PASS (`P3_low / insufficient_info / triage_support`) |
