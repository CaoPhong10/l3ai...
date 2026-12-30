# T04 · Production Tool Engineering — Evidence Report (Items 4, 5, 6, 7)


- **Source Code**: [tool_protocol.py](../src/t04_tool_engineering/tool_protocol.py) · [shaped_tools.py](../src/t04_tool_engineering/shaped_tools.py) · [run_t04.py](../src/t04_tool_engineering/run_t04.py)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite` (`temperature=0.0`)
- **Overall Evaluation Gateway**: **PASS**

| Rubric Item | Check | Metric / Result | Verdict |
|---|---|---|---|
| **Mục 4** | Tool-selection accuracy on labelled set (`tool-select-v1.0.0`) | **16/16 (100.0%)** | **PASS** |
| **Mục 5 (`AG 03`)** | Parallel `tool_result`s batched in next message with matching `id` + actionable `is_error` | Max parallel in 1 turn: `3` · IDs matched: `True` · `is_error`: `True` | **PASS** |
| **Mục 6 (`AG 04`, `PE 11`)** | Tool shaping (intent, pagination, truncation, idempotency, task scoping) | Pagination: `True` · Truncation: `True` · Idempotency: `True` · Task scoping: `True` | **PASS** |
| **Mục 7 (`PE 11`, Claude docs)** | `tool_choice` `auto`/`none` with strict tool use & forced-choice guard | `5/5` checks passed | **PASS** |

---

## Mục 4 — Labelled Tool-Selection Accuracy (`tool-select-v1.0.0`)

- **Exposed Tools (task profile `issue_collaboration`)**: `['get_issue_status', 'search_issues', 'add_issue_comment']` (`toolConfig={"functionCallingConfig": {"mode": "AUTO"}}`)
- **Accuracy**: **16/16 (100.0%)** (Gate: >= 90%)

| Label (`expected_tool`) | Correct / Total | Class Accuracy |
|---|---:|---:|
| `NO_TOOL` | 4/4 | 100.0% |
| `add_issue_comment` | 4/4 | 100.0% |
| `get_issue_status` | 4/4 | 100.0% |
| `search_issues` | 4/4 | 100.0% |

| ID | Prompt | Expected Tool | Actual Tool | Verdict |
|---|---|---|---|---|
| `TS-01` | Kiểm tra trạng thái hiện tại của issue `L3AI-101` giúp tôi. | `get_issue_status` | `get_issue_status` | **PASS** |
| `TS-02` | Ai đang phụ trách ticket `L3AI-102` và lý do bị chặn là gì? | `get_issue_status` | `get_issue_status` | **PASS** |
| `TS-03` | Cho tôi xem chi tiết và bình luận gần nhất của `L3AI-104`. | `get_issue_status` | `get_issue_status` | **PASS** |
| `TS-04` | What is the priority and sprint of issue `L3AI-105`? | `get_issue_status` | `get_issue_status` | **PASS** |
| `TS-05` | Tìm tất cả issue có nhắc đến từ khóa `redis`. | `search_issues` | `search_issues` | **PASS** |
| `TS-06` | Liệt kê các issue đang ở trạng thái `BLOCKED`. | `search_issues` | `search_issues` | **PASS** |
| `TS-07` | Những ticket nào đang được giao cho `phong.cao`? | `search_issues` | `search_issues` | **PASS** |
| `TS-08` | Find all P0 priority issues across the tracker. | `search_issues` | `search_issues` | **PASS** |
| `TS-09` | Thêm bình luận 'Đã pass review bảo mật vòng 1.' vào issue `L3AI-104` (idempotency_key: `idem-ts09-001`). | `add_issue_comment` | `add_issue_comment` | **PASS** |
| `TS-10` | Ghi chú giúp tôi vào ticket `L3AI-105`: 'Đã lên lịch chạy load test sáng thứ 2' (dùng idempotency_key `idem-ts10-001`). | `add_issue_comment` | `add_issue_comment` | **PASS** |
| `TS-11` | Post a comment 'Waiting on firewall rule approval from Infra' on issue `L3AI-102` with idempotency_key `idem-ts11-001`. | `add_issue_comment` | `add_issue_comment` | **PASS** |
| `TS-12` | Bổ sung comment 'Đã cập nhật tài liệu triển khai.' cho issue `L3AI-101` (idempotency_key `idem-ts12-001`). | `add_issue_comment` | `add_issue_comment` | **PASS** |
| `TS-13` | Giải thích ngắn gọn sự khác nhau giữa stdio và Streamable HTTP trong giao thức MCP. | `NO_TOOL` | `NO_TOOL` | **PASS** |
| `TS-14` | Idempotency key là gì và vì sao mọi API ghi dữ liệu nên bắt buộc truyền trường này? | `NO_TOOL` | `NO_TOOL` | **PASS** |
| `TS-15` | Mã lỗi HTTP 429 Too Many Requests nghĩa là gì và client nên xử lý thế nào? | `NO_TOOL` | `NO_TOOL` | **PASS** |
| `TS-16` | So sánh nhanh ưu điểm của JSON Schema với Pydantic khi validate dữ liệu đầu vào. | `NO_TOOL` | `NO_TOOL` | **PASS** |

---

## Mục 5 (`AG 03`) — Parallel Tool Calls, Matching `id` & Actionable `is_error`

- **Prompt**: Hãy kiểm tra song song trạng thái của cả 3 issue `L3AI-102`, `L3AI-104` và `L3AI-9999` (gọi đồng thời 3 lời gọi tool `get_issue_status` trong cùng một lượt), sau đó so sánh mức ưu tiên của các issue tồn tại và nêu rõ issue nào không tồn tại.
- **Max Parallel Calls in Single Turn**: `3`
- **All IDs Matched 1-to-1**: `True`
- **All Parallel Results Returned Together in Next Message**: `True`
- **Actionable `is_error` Present**: `True`

### Canonical AG-03 Wire Trace
```json
[
  {
    "round": 1,
    "num_parallel_calls": 3,
    "calls": [
      {
        "call_id": "call_15633817703039524567",
        "provider_supplied_id": "call_15633817703039524567",
        "name": "get_issue_status",
        "arguments": {
          "issue_key": "L3AI-102"
        }
      },
      {
        "call_id": "call_15633817703039522220",
        "provider_supplied_id": "call_15633817703039522220",
        "name": "get_issue_status",
        "arguments": {
          "issue_key": "L3AI-104"
        }
      },
      {
        "call_id": "call_15633817703039523969",
        "provider_supplied_id": "call_15633817703039523969",
        "name": "get_issue_status",
        "arguments": {
          "issue_key": "L3AI-9999"
        }
      }
    ],
    "all_ids_matched": true,
    "results_batched_in_single_next_message": true,
    "canonical_ag03_next_message": {
      "role": "user",
      "content": [
        {
          "type": "tool_result",
          "tool_use_id": "call_15633817703039524567",
          "is_error": false,
          "content": {
            "issue_key": "L3AI-102",
            "project_key": "L3AI",
            "title": "Provision staging Redis cluster for webhook rate limiter",
            "status": "BLOCKED",
            "priority": "P0",
            "assignee": "linh.nguyen",
            "sprint": "Sprint-2026-W52",
            "blocker_reason": "Waiting on VPC peering firewall rule CHG-4910 from Infra Security.",
            "updated_at": "2026-12-28T09:15:00Z",
            "comment_count": 1,
            "truncated": false
          }
        },
        {
          "type": "tool_result",
          "tool_use_id": "call_15633817703039522220",
          "is_error": false,
          "content": {
            "issue_key": "L3AI-104",
            "project_key": "L3AI",
            "title": "Add host-side JSON Schema validation and is_error feedback to MCP tool runner",
            "status": "IN_PROGRESS",
            "priority": "P1",
            "assignee": "phong.cao",
            "sprint": "Sprint-2026-W52",
            "updated_at": "2026-12-29T13:40:00Z",
            "comment_count": 2,
            "truncated": false
          }
        },
        {
          "type": "tool_result",
          "tool_use_id": "call_15633817703039523969",
          "is_error": true,
          "content": {
            "error_code": "ISSUE_NOT_FOUND",
            "message": "Issue 'L3AI-9999' does not exist.",
            "how_to_fix": "Verify the issue key or call 'search_issues' to list valid issue identifiers."
          }
        }
      ]
    }
  }
]
```
- **Final Assistant Answer**: Dưới đây là kết quả kiểm tra trạng thái cho các issue:

1. **`L3AI-102`**:
   - **Tiêu đề**: Provision staging Redis cluster for webhook rate limiter
   - **Trạng thái**: BLOCKED
   - **Mức ưu tiên**: **P0**
   - **Người phụ trách**: linh.nguyen

2. **`L3AI-104`**:
   - **Tiêu đề**: Add host-side JSON Schema validation and is_error feedback to MCP tool runner
   - **Trạng thái**: IN_PROGRESS
   - **Mức ưu tiên**: **P1**
   - **Người phụ trách**: phong.cao

3. **`L3AI-9999`**:
   - **Trạng thái**: **Không tồn tại** (Issue không tìm thấy trong hệ thống).

---

### **So sánh mức ưu tiên:**
* Issue **`L3AI-102`** có mức ưu tiên cao hơn (**P0**) so với issue **`L3AI-104`** (**P1**).

---

## Mục 6 (`AG 04`, `PE 11`) — Tool Shaping Verification

### Task-Scoped Tool Profiles
```json
{
  "read_only_triage": [
    "get_issue_status",
    "search_issues"
  ],
  "issue_collaboration": [
    "get_issue_status",
    "search_issues",
    "add_issue_comment"
  ],
  "admin_maintenance": [
    "get_issue_status",
    "search_issues",
    "add_issue_comment",
    "delete_issue"
  ]
}
```

### Cursor Pagination Across 6 Issues (`page_size=2`, 3 pages, 0 duplicates)
```json
[
  {
    "total_matches": 6,
    "returned_count": 2,
    "page_size": 2,
    "cursor": "0",
    "next_cursor": "2",
    "has_more": true,
    "truncated": true,
    "issues": [
      {
        "issue_key": "L3AI-101",
        "title": "Standardize XML prompt boundaries across extraction pipelines",
        "status": "DONE",
        "priority": "P1",
        "assignee": "minh.tran"
      },
      {
        "issue_key": "L3AI-102",
        "title": "Provision staging Redis cluster for webhook rate limiter",
        "status": "BLOCKED",
        "priority": "P0",
        "assignee": "linh.nguyen"
      }
    ]
  },
  {
    "total_matches": 6,
    "returned_count": 2,
    "page_size": 2,
    "cursor": "2",
    "next_cursor": "4",
    "has_more": true,
    "truncated": true,
    "issues": [
      {
        "issue_key": "L3AI-104",
        "title": "Add host-side JSON Schema validation and is_error feedback to MCP tool runner",
        "status": "IN_PROGRESS",
        "priority": "P1",
        "assignee": "phong.cao"
      },
      {
        "issue_key": "L3AI-105",
        "title": "Audit JMeter checkout_plan.jmx ramp-up settings before Q1 load test",
        "status": "OPEN",
        "priority": "P2",
        "assignee": "anh.vo"
      }
    ]
  },
  {
    "total_matches": 6,
    "returned_count": 2,
    "page_size": 2,
    "cursor": "4",
    "next_cursor": null,
    "has_more": false,
    "truncated": false,
    "issues": [
      {
        "issue_key": "L3AI-106",
        "title": "Tune webhook dispatcher connection pool and retry jitter",
        "status": "IN_PROGRESS",
        "priority": "P1",
        "assignee": "phong.cao"
      },
      {
        "issue_key": "L3AI-107",
        "title": "Add cursor pagination telemetry to issue search API",
        "status": "OPEN",
        "priority": "P0",
        "assignee": "linh.nguyen"
      }
    ]
  }
]
```

### Output Truncation Sample (`L3AI-106`, `max_comment_chars=80`)
```json
{
  "issue_key": "L3AI-106",
  "max_comment_chars": 80,
  "truncated": true,
  "original_length": 406,
  "returned_text": "Completed thorough load-test profiling on the webhook dispatcher under 500 RPS s..."
}
```

### Idempotent Write Receipts (`add_issue_comment` & `delete_issue`)
```json
{
  "add_issue_comment": {
    "first_call": {
      "issue_key": "L3AI-104",
      "comment_count": 3,
      "idempotency_key": "idem-c-001",
      "idempotent_replay": false
    },
    "retry_same_key": {
      "issue_key": "L3AI-104",
      "comment_count": 3,
      "idempotency_key": "idem-c-001",
      "idempotent_replay": true
    },
    "conflict_same_key_diff_args": {
      "error_code": "IDEMPOTENCY_KEY_CONFLICT",
      "message": "idempotency_key 'idem-c-001' was already used with different arguments.",
      "how_to_fix": "Generate a brand-new unique idempotency_key for distinct comment payloads."
    }
  },
  "delete_issue": {
    "first_delete": {
      "issue_key": "L3AI-107",
      "deleted": true,
      "reason": "Test cleanup",
      "idempotency_key": "idem-d-001",
      "idempotent_replay": false
    },
    "retry_same_key": {
      "issue_key": "L3AI-107",
      "deleted": true,
      "reason": "Test cleanup",
      "idempotency_key": "idem-d-001",
      "idempotent_replay": true
    }
  }
}
```

---

## Mục 7 (`PE 11`, Claude docs) — Strict `tool_choice` (`auto` / `none`) Guard

| Check | Expected | Actual | Verdict |
|---|---|---|---|
| `claude-opus-5-5 + strict + tool_choice='auto'` | ACCEPTED | ACCEPTED | **PASS** |
| `claude-sonnet-5-5 + strict + tool_choice='none'` | ACCEPTED | ACCEPTED | **PASS** |
| `claude-opus-5-5 + strict + forced tool_choice='any'` | REJECTED (UnsupportedToolChoiceError) | REJECTED | **PASS** |
| `claude-sonnet-5-5 + strict + forced tool_choice='specific_tool'` | REJECTED (UnsupportedToolChoiceError) | REJECTED | **PASS** |
| `live gemini/gemini-3.5-flash-lite + tool_choice='none' (mode=NONE)` | 0 tool calls emitted | 0 tool calls emitted | **PASS** |

### Sample Compliant Anthropic Payload (`claude-opus-5-5` + `strict: true` + `tool_choice: auto`)
```json
{
  "model": "claude-opus-5-5",
  "max_tokens": 2048,
  "system": "sys",
  "messages": [
    {
      "role": "user",
      "content": "Check L3AI-104"
    }
  ],
  "tools": [
    {
      "name": "get_issue_status",
      "description": "Look up the status, priority, assignee, sprint, and optional truncated comments for ONE specific issue identified by exact key (e.g., 'L3AI-104'). Read-only. Use ONLY when the user names a specific issue key like 'L3AI-104'. Do NOT use to list/filter/search multiple issues (use 'search_issues'). Do NOT use for conceptual questions.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "issue_key": {
            "description": "Exact issue key in UPPERCASE 'PROJECT-NUMBER' format (e.g., 'L3AI-104').",
            "pattern": "^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$",
            "title": "Issue Key",
            "type": "string"
          },
          "include_comments": {
            "default": false,
            "description": "Set true to include comments on the issue; false by default.",
            "title": "Include Comments",
            "type": "boolean"
          },
          "max_comment_chars": {
            "default": 160,
            "description": "Maximum characters returned per comment before truncation (40..1000).",
            "maximum": 1000,
            "minimum": 40,
            "title": "Max Comment Chars",
            "type": "integer"
          }
        },
        "required": [
          "issue_key"
        ],
        "title": "ShapedGetIssueInput",
        "type": "object"
      },
      "strict": true
    },
    {
      "name": "search_issues",
      "description": "Search, filter, or list issues by keyword (`query`), `status`, `priority`, or `assignee`, returning paginated results (`cursor`, `page_size`, `has_more`, `next_cursor`). Read-only. Use when the user asks to find or list issues matching criteria without naming a single exact key. Do NOT use to inspect one named issue key (use 'get_issue_status') or for conceptual questions.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "query": {
            "anyOf": [
              {
                "maxLength": 120,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "Optional case-insensitive keyword matched against title, blocker reason, or comments.",
            "title": "Query"
          },
          "status": {
            "anyOf": [
              {
                "enum": [
                  "OPEN",
                  "IN_PROGRESS",
                  "BLOCKED",
                  "DONE"
                ],
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "Optional status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
            "title": "Status"
          },
          "priority": {
            "anyOf": [
              {
                "enum": [
                  "P0",
                  "P1",
                  "P2",
                  "P3"
                ],
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "Optional priority filter: 'P0', 'P1', 'P2', or 'P3'.",
            "title": "Priority"
          },
          "assignee": {
            "anyOf": [
              {
                "maxLength": 60,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "Optional assignee username filter (e.g., 'phong.cao').",
            "title": "Assignee"
          },
          "page_size": {
            "default": 2,
            "description": "Number of issues per page (integer 1..10, default 2).",
            "maximum": 10,
            "minimum": 1,
            "title": "Page Size",
            "type": "integer"
          },
          "cursor": {
            "anyOf": [
              {
                "pattern": "^\\d+$",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "Opaque numeric pagination cursor from a previous `next_cursor` response (default start='0').",
            "title": "Cursor"
          }
        },
        "title": "ShapedSearchIssuesInput",
        "type": "object"
      },
      "strict": true
    }
  ],
  "tool_choice": {
    "type": "auto"
  }
}
```
