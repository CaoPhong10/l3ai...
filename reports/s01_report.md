# S01 · Agent Skill Anatomy — Verification & Invocation Trace

- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **Workspace Skills Audited**: **5** (`all_anatomy_valid=True`)
- **Tier-1 Router Triggered Correct Skill**: **`python-code-review`** (`PASS=True`)
- **Evaluation Gateway**: **PASS**

## 1. Workspace Skill Anatomy Audit (`.agents/skills/`)

| Skill Directory & `name` | Folder == Name | `scripts/` | `references/` | `examples/` | Status |
|---|---|---|---|---|---|
| `jmeter-jmx-auditor` | YES | YES | - | YES | **VALID** |
| `pytest-unit-generator` | YES | YES | - | YES | **VALID** |
| `python-code-review` | YES | YES | YES | YES | **VALID** |
| `safe-service-deploy` | YES | YES | YES | - | **VALID** |
| `sqlite-schema-migrator` | YES | YES | YES | - | **VALID** |

## 2. Progressive Disclosure Invocation Trace (`python-code-review`)

- **User Prompt**: `Hãy review kỹ file Python `.agents/skills/python-code-review/examples/sample_buggy_pr.py` về bảo mật, lỗi logic và độ tin cậy trước khi merge PR.`
- **Tier-1 Selection**: `python-code-review` — *The user explicitly asks to review a Python source file for security, logic errors, and reliability before merging a PR.*
- **Tier-2 Activated Resources**:
  1. `.agents/skills/python-code-review/SKILL.md`
  2. `.agents/skills/python-code-review/scripts/static_scan.py`
  3. `.agents/skills/python-code-review/references/review-checklist.md`

### Deterministic Pre-Scan Output (`static_scan.py`)
```json
{
  "file": "D:\\Projects\\L3AI\\.agents\\skills\\python-code-review\\examples\\sample_buggy_pr.py",
  "syntax_valid": true,
  "finding_count": 4,
  "findings": [
    {
      "line": 6,
      "severity": "BLOCKER",
      "rule": "hardcoded-secret",
      "message": "Potential hardcoded credential/secret assigned in source code."
    },
    {
      "line": 9,
      "severity": "MAJOR",
      "rule": "mutable-default-arg",
      "message": "Function 'fetch_and_cache_user_orders' uses a mutable default argument."
    },
    {
      "line": 17,
      "severity": "MAJOR",
      "rule": "missing-http-timeout",
      "message": "`requests.post()` called without `timeout=`; can hang worker indefinitely."
    },
    {
      "line": 23,
      "severity": "MAJOR",
      "rule": "bare-except",
      "message": "Bare `except:` catches SystemExit/KeyboardInterrupt and hides root causes."
    }
  ]
}
```

### Final Structured Code Review Output
- **Merge Verdict**: **`REQUEST_CHANGES`**

1. **[BLOCKER]** `L6` — **Hardcoded Secret**
   - **Impact**: Exposes sensitive credentials directly in source code, risking credential leakage and unauthorized API access.
   - **Suggested Fix**: `import os

API_KEY = os.environ.get("LEDGER_API_KEY")`
2. **[BLOCKER]** `L13` — **SQL Injection Vulnerability**
   - **Impact**: String interpolation in SQL queries allows untrusted input to execute arbitrary SQL commands, leading to data breaches or corruption.
   - **Suggested Fix**: `query = "SELECT id, total FROM orders WHERE user_id = ?"
rows = cursor.execute(query, (user_id,)).fetchall()`
3. **[MAJOR]** `L9` — **Mutable Default Argument**
   - **Impact**: Using a list as a default argument causes state retention across function calls, resulting in unexpected data contamination between requests.
   - **Suggested Fix**: `def fetch_and_cache_user_orders(user_id, audit_tags=None):
    if audit_tags is None:
        audit_tags = []`
4. **[MAJOR]** `L17` — **Missing HTTP Timeout**
   - **Impact**: Outbound requests without an explicit timeout can hang worker processes indefinitely if the remote server fails to respond.
   - **Suggested Fix**: `resp = requests.post(
    "https://internal-ledger.example/sync",
    headers={"Authorization": f"Bearer {API_KEY}"},
    json={"user_id": user_id, "count": len(rows), "tags": audit_tags},
    timeout=10,
)`
5. **[MAJOR]** `L23` — **Bare Except Clause**
   - **Impact**: Catching all exceptions with a bare except masks critical system errors like KeyboardInterrupt and SystemExit, making debugging extremely difficult.
   - **Suggested Fix**: `    except requests.RequestException as e:
        # Log exception here
        pass`
