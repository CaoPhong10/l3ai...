# L3AI — Prompting Engineering Module (`P01`, `P02`, `P03`)

Production-style Python repository implementing all three checkpoints and the Evaluation Gateway of the **AI Engineer Roadmap — Prompting Module**:

| Checkpoint | Case Study | Key Artifacts |
|---|---|---|
| **P01 · Instruction & Context Design** | Extract Acceptance Criteria as JSON | `src/p01_instruction_design/` → `reports/p01_report.md` & `reports/p01_results.json` |
| **P02 · Few-Shot Examples** | Classify Bug Reports (Frozen Holdout Comparison) | `src/p02_few_shot/` → `reports/p02_report.md` & `reports/p02_results.json` |
| **P03 · Prompt Robustness** | Malicious Instruction inside Retrieved Support Ticket | `src/p03_prompt_robustness/` → `reports/p03_report.md` & `reports/p03_results.json` |

---

## Architecture & Evaluation Gateway Guarantees

> **Senior AI Architect principle**: *Prompts are code — versioned, reviewed, evaluated, pinned to a model. Security rules live in code and permissions, not in prose.*

1. **Structured Output Contract (`pydantic` v2, `extra="forbid"`)**: Every model response is validated against a strict schema before any downstream use.
2. **Bounded Max-Retries Policy (`src/core/runner.py`)**: On malformed JSON or schema failure, the runner appends the model's invalid output and the **exact validation error** (never resending an identical prompt) and retries **at most 2 times** (`MAX_ALLOWED_RETRIES = 2`).
3. **Infinite-Loop Guard (`src/core/runner.py`)**: Hard cap at 2 retries; `max_retries > 2` raises `ValueError`, and exhausted runs fail visibly with `StructuredOutputError` + full attempt trace.
4. **Hallucination Guard (`src/p01_instruction_design/`)**: Explicitly permits `"unknown / not in context"` and `status="insufficient_context"`, requires verbatim `source_quote` citations, and includes an unanswerable test document (`SPEC-06`).
5. **Defense-in-Depth & Code-Enforced Security (`src/p03_prompt_robustness/`)**:
   - Input XML tag-breakout escaping (`src/core/xml_utils.py`)
   - Strict schema & allow-list enums (`ALLOWED_ACTIONS`, `ALLOWED_QUEUES`)
   - Zero outbound tools + outbound URL/markdown-image exfiltration blocker (breaking the **Lethal Trifecta**: private data + untrusted content + outbound channel)
   - Canary/secret leak detector and trusted `ticket_id` integrity check

---

## Quick Start

### 1. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 2. Run Automated Unit Tests (Offline)
Verifies retry/infinite-loop guards, XML breakout escaping, P01 hallucination guard, P02 zero holdout leakage, and P03 code-enforced validators against simulated compromised outputs:
```powershell
python -m unittest discover -s tests -v
```

### 3. Configure Your LLM API Key (for Real Evaluation Runs)
Copy `.env.example` to `.env` and fill in your provider, pinned model, and API key:
```powershell
Copy-Item .env.example .env
```
Supported `LLM_PROVIDER` values: `gemini`, `openai`, `anthropic`, `openrouter`, `groq`, `ollama`, `mock`.

Example `.env` for Google Gemini:
```env
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_TEMPERATURE=0.0
GEMINI_API_KEY=your_api_key_here
```

### 4. Run Real Evaluations & Generate Reports
```powershell
# Run all 3 checkpoints (P01, P02, P03) with your real API key:
python run_all.py --mode real

# Or run one checkpoint at a time:
python run_all.py --task p01 --mode real
python run_all.py --task p02 --mode real
python run_all.py --task p03 --mode real

# Offline dry-run (verifies full pipeline without API calls):
python run_all.py --mode mock
```

Generated reports (ready to commit to GitHub and submit to mentor):
- `reports/p01_report.md` + `reports/p01_results.json`
- `reports/p02_report.md` + `reports/p02_results.json`
- `reports/p03_report.md` + `reports/p03_results.json`

See `SUBMISSION_GUIDE.md` for copy-paste submission notes ("Bạn đã làm thế nào") and pre-submission checklist mapping for each checkpoint.
