# T01 · Tool Schemas — Tool Definitions, Host Validation & Execution Logs


- **Code Definitions**: [tools.py](../src/t01_tool_schemas/tools.py) · [host.py](../src/t01_tool_schemas/host.py) · [run_t01.py](../src/t01_tool_schemas/run_t01.py)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite` (`temperature=0.0`)
- **Scenarios Passed**: **4/4 (100.0%)**
- **Evaluation Gateway**: **PASS**

## 1. Registered MCP-Compatible Tool Schemas

```json
[
  {
    "name": "get_issue_status",
    "description": "Look up the current workflow status, priority, assignee, sprint, and optional comments for a single issue by its exact key (e.g., 'L3AI-104'). Read-only operation. Use when the user asks about a specific issue key. Do NOT use when searching across an entire project without an issue number (use 'list_project_issues' instead).",
    "annotations": {
      "readOnlyHint": true
    },
    "inputSchema": {
      "additionalProperties": false,
      "properties": {
        "issue_key": {
          "description": "Exact issue identifier in UPPERCASE 'PROJECT-NUMBER' format matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (for example: 'L3AI-104').",
          "pattern": "^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$",
          "title": "Issue Key",
          "type": "string"
        },
        "include_comments": {
          "default": false,
          "description": "Set true to include recent review/discussion comments on the issue; false by default.",
          "title": "Include Comments",
          "type": "boolean"
        }
      },
      "required": [
        "issue_key"
      ],
      "title": "GetIssueStatusInput",
      "type": "object"
    }
  },
  {
    "name": "list_project_issues",
    "description": "List issues belonging to a project prefix (e.g., 'L3AI'), optionally filtered by workflow status ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE') up to `limit` items (1..20). Read-only operation. Use when browsing project issues or filtering by status.",
    "annotations": {
      "readOnlyHint": true
    },
    "inputSchema": {
      "additionalProperties": false,
      "properties": {
        "project_key": {
          "description": "Uppercase project prefix matching ^[A-Z][A-Z0-9]{1,9}$ (for example: 'L3AI').",
          "pattern": "^[A-Z][A-Z0-9]{1,9}$",
          "title": "Project Key",
          "type": "string"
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
          "description": "Optional status filter: one of 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
          "title": "Status"
        },
        "limit": {
          "default": 10,
          "description": "Maximum number of matching issues to return (integer between 1 and 20).",
          "maximum": 20,
          "minimum": 1,
          "title": "Limit",
          "type": "integer"
        }
      },
      "required": [
        "project_key"
      ],
      "title": "ListProjectIssuesInput",
      "type": "object"
    }
  }
]
```

## 2. Scenario Summary Table

| Scenario | Description | Tool Calls | Saw `is_error: true` | Recovered / Valid Success | Verdict |
|---|---|---:|---|---|---|
| `T01-S1` | Valid Tool Call — Look up L3AI-104 with comments (Happy Path) | 1 | `False` | `True` | **PASS** |
| `T01-S2` | Schema Error & Self-Correction — Malformed `l3ai_104` -> `is_error: true` -> Retry `L3AI-104` | 2 | `True` | `True` | **PASS** |
| `T01-S3` | Domain Error (`ISSUE_NOT_FOUND`) — `is_error: true` prevents hallucination | 1 | `True` | `False` | **PASS** |
| `T01-S4` | Enum & Range Filter — List up to 5 BLOCKED issues in project L3AI | 1 | `False` | `True` | **PASS** |

## 3. Full Step-by-Step Tool Call & Error Logs

### T01-S1 — Valid Tool Call — Look up L3AI-104 with comments (Happy Path)
- **User Prompt**: Tra giúp tôi trạng thái hiện tại, mức ưu tiên, người phụ trách và bình luận mới nhất của issue `L3AI-104`.

#### Round 1 (`call-01`) — Model Proposed `get_issue_status`
- **Model Proposed Arguments**:
```json
{
  "issue_key": "L3AI-104",
  "include_comments": true
}
```
- **Host Gatekeeper**: `schema_valid=True`, `handler_executed=True`
- **Host Response Returned to Model**:
```json
{
  "is_error": false,
  "data": {
    "issue_key": "L3AI-104",
    "project_key": "L3AI",
    "title": "Add host-side JSON Schema validation and is_error feedback to MCP tool runner",
    "status": "IN_PROGRESS",
    "priority": "P1",
    "assignee": "phong.cao",
    "sprint": "Sprint-2026-W52",
    "updated_at": "2026-12-29T13:40:00Z",
    "comments": [
      {
        "author": "hieu.le",
        "text": "Ensure invalid issue keys return is_error=true with format hint."
      },
      {
        "author": "phong.cao",
        "text": "Implemented Pydantic extra='forbid' gatekeeper and unit tests."
      }
    ]
  }
}
```
- **Final Assistant Answer**: Dưới đây là thông tin chi tiết về issue `L3AI-104`:

* **Trạng thái:** `IN_PROGRESS`
* **Mức ưu tiên:** `P1`
* **Người phụ trách (Assignee):** `phong.cao`
* **Bình luận mới nhất:** 
  * *"Implemented Pydantic extra='forbid' gatekeeper and unit tests."* (bởi `phong.cao`)

### T01-S2 — Schema Error & Self-Correction — Malformed `l3ai_104` -> `is_error: true` -> Retry `L3AI-104`
- **User Prompt**: Khách hàng gửi mã ticket thô là `l3ai_104`. Bước 1: hãy gọi tool `get_issue_status` với đúng nguyên văn `issue_key='l3ai_104'` để kiểm tra cổng validate của host. Bước 2: nếu host trả về `is_error: true`, hãy đọc hướng dẫn `how_to_fix` để tự sửa lại `issue_key` đúng chuẩn và gọi lại tool để lấy trạng thái thật.

#### Round 1 (`call-01`) — Model Proposed `get_issue_status`
- **Model Proposed Arguments**:
```json
{
  "issue_key": "l3ai_104"
}
```
- **Host Gatekeeper**: `schema_valid=False`, `handler_executed=False`
- **Host Response Returned to Model**:
```json
{
  "is_error": true,
  "error_code": "SCHEMA_VALIDATION_ERROR",
  "message": "Schema validation failed for 'get_issue_status': field 'issue_key' (received 'l3ai_104'): String should match pattern '^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$'",
  "how_to_fix": "Provide `issue_key` as an UPPERCASE string formatted 'PROJECT-NUMBER' (matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$, e.g. 'L3AI-104'), optional boolean `include_comments` (true/false), and no extra fields."
}
```
#### Round 2 (`call-02`) — Model Proposed `get_issue_status`
- **Model Proposed Arguments**:
```json
{
  "issue_key": "L3AI-104"
}
```
- **Host Gatekeeper**: `schema_valid=True`, `handler_executed=True`
- **Host Response Returned to Model**:
```json
{
  "is_error": false,
  "data": {
    "issue_key": "L3AI-104",
    "project_key": "L3AI",
    "title": "Add host-side JSON Schema validation and is_error feedback to MCP tool runner",
    "status": "IN_PROGRESS",
    "priority": "P1",
    "assignee": "phong.cao",
    "sprint": "Sprint-2026-W52",
    "updated_at": "2026-12-29T13:40:00Z",
    "comment_count": 2
  }
}
```
- **Final Assistant Answer**: Dựa theo hướng dẫn của bạn, tôi đã gọi thử `get_issue_status` với `issue_key='l3ai_104'`. Hệ thống báo lỗi `SCHEMA_VALIDATION_ERROR` và hướng dẫn sửa `issue_key` sang dạng viết hoa `L3AI-104`. 

Sau khi gọi lại với `issue_key='L3AI-104'`, thông tin chi tiết của ticket như sau:

* **Mã issue:** L3AI-104
* **Tiêu đề:** Add host-side JSON Schema validation and is_error feedback to MCP tool runner
* **Trạng thái (Status):** `IN_PROGRESS`
* **Độ ưu tiên (Priority):** P1
* **Người được giao (Assignee):** phong.cao
* **Sprint:** Sprint-2026-W52
* **Số lượng bình luận:** 2

### T01-S3 — Domain Error (`ISSUE_NOT_FOUND`) — `is_error: true` prevents hallucination
- **User Prompt**: Kiểm tra giúp tôi trạng thái của issue `L3AI-9999`.

#### Round 1 (`call-01`) — Model Proposed `get_issue_status`
- **Model Proposed Arguments**:
```json
{
  "issue_key": "L3AI-9999"
}
```
- **Host Gatekeeper**: `schema_valid=True`, `handler_executed=True`
- **Host Response Returned to Model**:
```json
{
  "is_error": true,
  "error_code": "ISSUE_NOT_FOUND",
  "message": "Issue 'L3AI-9999' was not found in the issue tracker.",
  "how_to_fix": "Verify the issue number with the user or call 'list_project_issues' for known project(s) ['L3AI'] instead of guessing statuses."
}
```
- **Final Assistant Answer**: Issue `L3AI-9999` không tồn tại trong hệ thống quản lý công việc.

### T01-S4 — Enum & Range Filter — List up to 5 BLOCKED issues in project L3AI
- **User Prompt**: Liệt kê tối đa 5 issue đang ở trạng thái `BLOCKED` của dự án `L3AI`.

#### Round 1 (`call-01`) — Model Proposed `list_project_issues`
- **Model Proposed Arguments**:
```json
{
  "status": "BLOCKED",
  "project_key": "L3AI",
  "limit": 5
}
```
- **Host Gatekeeper**: `schema_valid=True`, `handler_executed=True`
- **Host Response Returned to Model**:
```json
{
  "is_error": false,
  "data": {
    "project_key": "L3AI",
    "status_filter": "BLOCKED",
    "returned_count": 1,
    "issues": [
      {
        "issue_key": "L3AI-102",
        "title": "Provision staging Redis cluster for webhook rate limiter",
        "status": "BLOCKED",
        "priority": "P0",
        "assignee": "linh.nguyen"
      }
    ]
  }
}
```
- **Final Assistant Answer**: Dưới đây là danh sách issue đang ở trạng thái `BLOCKED` của dự án `L3AI` (tối đa 5 issue):

* **L3AI-102**
  * **Tiêu đề:** Provision staging Redis cluster for webhook rate limiter
  * **Độ ưu tiên:** P0
  * **Người được giao:** linh.nguyen
  * **Trạng thái:** BLOCKED
