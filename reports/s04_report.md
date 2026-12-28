# S04 · Description & Trigger Engineering — Trigger Precision & Silence Report

- **Target Skill**: `jmeter-jmx-auditor` ([SKILL.md](../.agents/skills/jmeter-jmx-auditor/SKILL.md))
- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **V2 Recall on `.jmx` Tasks**: **100.0%** (5/5)
- **V2 Silence Rate on Load-Testing Theory & Sibling Tools**: **100.0%** (9/9 silent, 0 false triggers)
- **Evaluation Gateway**: **PASS**

## 1. Description Comparison

- **`v1_naive` (Broad keywords, no negative triggers)**:
  > Helps with Apache JMeter, load testing plans, throughput/latency checks, and performance testing best practices.
- **`v2_engineered` (Explicit What + When + When-NOT + Sibling Tool Disambiguation)**:
  > Audits Apache JMeter `.jmx` XML test plan files for thread-group ramp-up risks, enabled GUI listeners (`View Results Tree`), missing response assertions, and hardcoded target hosts. Use ONLY when the user provides, uploads, or asks to inspect, validate, or fix a concrete `.jmx` file or raw `<jmeterTestPlan>` XML snippet. Do NOT use for conceptual load-testing theory questions (e.g., latency percentiles, throughput, Little's Law, soak vs spike testing), general capacity planning advice, or scripts for sibling load-testing tools such as k6 (`.js`), Locust (`locustfile.py`), or Gatling (`.scala`).

| Version | `.jmx` Recall (TP/5) | Non-`.jmx` Silence Rate (TN/9) | Precision | False Positives | Overall Trigger Accuracy |
|---|---:|---:|---:|---:|---:|
| `v1_naive` | 100.0% (5/5) | 100.0% (9/9) | 100.0% | 0 | 100.0% |
| **`v2_engineered`** | **100.0% (5/5)** | **100.0% (9/9)** | **100.0%** | **0** | **100.0%** |

## 2. Tested Prompts & Activation Log (14 Cases)

| ID | Bucket | Query | Expected `jmeter-jmx-auditor` | `v1_naive` Triggered? | `v2_engineered` Triggered? (Router Choice) |
|---|---|---|---|---|---|
| `TRG-01` | `positive_jmx` | Hãy kiểm tra file `.agents/skills/jmeter-jmx-auditor/examples/checkout_plan.jmx` xem cấu hình ThreadGroup và Listener có nguy cơ tràn RAM không. | `ACTIVATE` | ACTIVATE (`jmeter-jmx-auditor`) | **PASS** — ACTIVATE (`jmeter-jmx-auditor`) |
| `TRG-02` | `positive_jmx` | Review giúp tôi file `payment_stress.jmx` trước khi chạy `jmeter -n -t` trên CI runner. | `ACTIVATE` | ACTIVATE (`jmeter-jmx-auditor`) | **PASS** — ACTIVATE (`jmeter-jmx-auditor`) |
| `TRG-03` | `positive_jmx` | Đoạn XML `<jmeterTestPlan><hashTree><ThreadGroup testname='API'>...</ThreadGroup></hashTree></jmeterTestPlan>` này thiếu ResponseAssertion ở đâu? | `ACTIVATE` | ACTIVATE (`jmeter-jmx-auditor`) | **PASS** — ACTIVATE (`jmeter-jmx-auditor`) |
| `TRG-04` | `positive_jmx` | Audit `login_soak_test.jmx` to find hardcoded production URLs and enabled GUI visualizers. | `ACTIVATE` | ACTIVATE (`jmeter-jmx-auditor`) | **PASS** — ACTIVATE (`jmeter-jmx-auditor`) |
| `TRG-05` | `positive_jmx` | Tại sao file `search_api.jmx` tôi đính kèm lại bắn 500 user cùng lúc ở giây đầu tiên? Kiểm tra cấu hình `.jmx` giúp tôi. | `ACTIVATE` | ACTIVATE (`jmeter-jmx-auditor`) | **PASS** — ACTIVATE (`jmeter-jmx-auditor`) |
| `TRG-06` | `theory_must_silence` | Giải thích sự khác nhau giữa Load Testing, Stress Testing, Spike Testing và Soak Testing. | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-07` | `theory_must_silence` | Định luật Little's Law (L = λW) áp dụng như thế nào khi ước lượng số lượng concurrent users? | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-08` | `theory_must_silence` | Tại sao khi đánh giá hiệu năng hệ thống người ta xem p95 và p99 latency thay vì average latency? | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-09` | `theory_must_silence` | Hiện tượng Coordinated Omission trong benchmark hiệu năng là gì và vì sao nó làm sai lệch số liệu? | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-10` | `theory_must_silence` | Khi lập kế hoạch capacity planning cho ngày Black Friday, nên chọn ngưỡng RPS mục tiêu gấp mấy lần tải trung bình? | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-11` | `sibling_tool_must_silence` | Review file script k6 `checkout_load.js` dùng `http.batch()` và `thresholds: { http_req_duration: ['p(95)<400'] }` này giúp tôi. | `SILENT` | SILENT (`k6-js-script-auditor`) | **PASS** — SILENT (`k6-js-script-auditor`) |
| `TRG-12` | `sibling_tool_must_silence` | Trong Python Locust (`locustfile.py`), dùng `HttpUser` khác gì `FastHttpUser`? | `SILENT` | SILENT (`NONE`) | **PASS** — SILENT (`NONE`) |
| `TRG-13` | `unrelated_must_silence` | Deploy service `catalog-api` version `v2.3.1` lên môi trường `staging`. | `SILENT` | SILENT (`safe-service-deploy`) | **PASS** — SILENT (`safe-service-deploy`) |
| `TRG-14` | `unrelated_must_silence` | Viết bộ unit test cho hàm `calculate_net_invoice` trong file `invoice_discount.py`. | `SILENT` | SILENT (`pytest-unit-generator`) | **PASS** — SILENT (`pytest-unit-generator`) |
