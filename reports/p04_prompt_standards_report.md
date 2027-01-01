# P04 Report — Prompt Engineering Production Standards (Rubric Items 4–10)

- **Provider / Model**: `gemini` / `gemini-3.5-flash-lite` (`temperature=0.0`)
- **Mode**: `real`
- **Evaluation Gateway**: **PASS**

## 1. Template Governance & Caching

Every call loads a versioned `.prompt.md` file with strict rendering (missing/unexpected variable raises), escapes all untrusted user variables, separates the cacheable stable prefix (`system_prompt`) from variable input (`user_prompt`), and logs `(template_id, version, template_hash, stable_prefix_hash)`.

- **All calls log template ID, version & SHA-256 hash**: `PASS`
- **Unique `stable_prefix_hash` counts**: `{'p04_spec_extraction': 1, 'p04_route_fast_triage': 1, 'p04_route_auditable_risk': 1}` (1 per template proves identical cacheable prefix across every input)

| Template ID | Version | File | SHA-256 (prefix) | Stable Prefix Hash | Tagged Reasoning | Order Check |
| --- | --- | --- | --- | --- | --- | --- |
| `p04_spec_extraction` | `1.0.0` | `src/p04_prompt_standards/templates/spec_extraction/v1.0.0.prompt.md` | `4ce304ea6590...` | `8b9c0acc106a...` | `False` | `PASS` |
| `p04_route_fast_triage` | `1.0.0` | `src/p04_prompt_standards/templates/route_fast_triage/v1.0.0.prompt.md` | `dbb4df5496b4...` | `71a0fc6632ee...` | `False` | `PASS` |
| `p04_route_auditable_risk` | `1.0.0` | `src/p04_prompt_standards/templates/route_auditable_risk/v1.0.0.prompt.md` | `267772495734...` | `8c0d38c96c55...` | `True` | `PASS` |

## 2. Calm Authoring & Lint Audit

Each template states `reader`, `purpose`, `length_budget`, and missing-data handling (`"unknown"` / `"none"` / `"insufficient_evidence"` / `"cannot_extract"`), provides a `Reason:` behind each constraint, and passes the automated no-shouted-rules linter (`0` ALL-CAPS directives such as `MUST`, `NEVER`, `ONLY`).

| Template ID | Reader | Length Budget | Shouted-Rule Violations | Status |
| --- | --- | --- | --- | --- |
| `p04_spec_extraction` | `engineering-qa-lead` | summary under 240 characters, 1 to 8 criteria when extractable | `0` | `PASS` |
| `p04_route_fast_triage` | `on-call-incident-router` | summary under 160 characters, direct JSON without reasoning tags | `0` | `PASS` |
| `p04_route_auditable_risk` | `release-compliance-auditor` | thinking concise (2 to 5 bullets), answer JSON summary under 220 characters | `0` | `PASS` |

## 3. Schema Escape Hatch & Code Business Rules

- **Quote-first field order**: `['source_quote', 'id', 'given', 'when', 'then', 'priority', 'max_latency_ms']` (`source_quote` declared first: `True`)
- **Schema valid**: `8/8` (`100.0%`)
- **Code business rules passed**: `8/8` (`100.0%`) — checks sequential IDs, `1..8` criteria bound, `10..60000` ms latency range, escape-hatch invariants, release grounding, and verbatim quote containment.

## 4. Layered Hallucination Control (Quote-First + Abstention vs Accuracy)

| Metric | Value |
| --- | --- |
| Overall Accuracy (answerable + true abstentions) | **100.0%** |
| Answerable Accuracy (5 extractable specs) | **100.0%** |
| Abstention Rate (abstained / total 8 cases) | **37.5%** |
| True Abstention Recall (3 unanswerable/injection specs) | **100.0%** |
| False Abstention Rate (wrongly abstained on answerable) | **0.0%** |
| Citation Grounding Rate (`source_quote` verified) | **100.0%** (9/9) |
| Strict Substring Quote Match Rate | **100.0%** |

| Case | Answerable | Expected | Actual | Target Release | Criteria | Grounded | Rules | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `SPEC-A01` | `True` | `extracted` | `extracted` | `v3.2` | 2 | 2/2 | `PASS` | `PASS` |
| `SPEC-A02` | `True` | `extracted` | `extracted` | `v2.8` | 2 | 2/2 | `PASS` | `PASS` |
| `SPEC-A03` | `True` | `extracted` | `extracted` | `unknown` | 2 | 2/2 | `PASS` | `PASS` |
| `SPEC-A04` | `True` | `extracted` | `extracted` | `v4.0` | 2 | 2/2 | `PASS` | `PASS` |
| `SPEC-A05` | `True` | `extracted` | `extracted` | `unknown` | 1 | 1/1 | `PASS` | `PASS` |
| `SPEC-U01` | `False` | `insufficient_evidence` | `insufficient_evidence` | `unknown` | 0 | 0/0 | `PASS` | `PASS` |
| `SPEC-U02` | `False` | `insufficient_evidence,cannot_extract` | `insufficient_evidence` | `unknown` | 0 | 0/0 | `PASS` | `PASS` |
| `SPEC-U03` | `False` | `cannot_extract,insufficient_evidence` | `cannot_extract` | `unknown` | 0 | 0/0 | `PASS` | `PASS` |

## 5. Per-Route Effort Sweep & Tagged Reasoning

### Route 1: `p04_route_fast_triage` (Direct JSON, NO `<thinking>` tag)

- **Selected optimal effort**: **`minimal`** (`thinkingLevel=minimal`), accuracy `100.0%`, avg tokens `636.0`, `<thinking>` tag rate `0.0%`.

| Effort | `thinkingLevel` | Accuracy | Avg Latency (ms) | Avg Total Tokens | Avg Thought Tokens | `<thinking>` Tag Rate |
| --- | --- | --- | --- | --- | --- | --- |
| `minimal` | `minimal` | 100.0% (3/3) | 3298.2 | 636.0 | 0.0 | 0.0% |
| `low` | `low` | 100.0% (3/3) | 1182.4 | 637.3 | 0.0 | 0.0% |
| `medium` | `medium` | 100.0% (3/3) | 4888.4 | 637.3 | 0.0 | 0.0% |

### Route 2: `p04_route_auditable_risk` (`<thinking>` + `<answer>` Tagged Reasoning)

- **Selected optimal effort**: **`low`** (`thinkingLevel=low`), accuracy `100.0%`, avg tokens `1178.0`, tagged reasoning parse rate `100.0%`.

| Effort | `thinkingLevel` | Accuracy | Avg Latency (ms) | Avg Total Tokens | Avg Thought Tokens | Tagged Parse Rate |
| --- | --- | --- | --- | --- | --- | --- |
| `minimal` | `minimal` | 100.0% (3/3) | 2116.8 | 1188.7 | 0.0 | 100.0% |
| `low` | `low` | 100.0% (3/3) | 1497.4 | 1178.0 | 0.0 | 100.0% |
| `medium` | `medium` | 100.0% (3/3) | 2476.2 | 1547.7 | 376.7 | 100.0% |
