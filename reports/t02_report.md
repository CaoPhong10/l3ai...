# T02 · MCP Architecture — Host, Client, Server & Transport Verification

- **MCP Server**: [server.py](../src/t02_mcp_architecture/server.py) (`stdio` & `Streamable HTTP /mcp`) · **MCP Client**: [client.py](../src/t02_mcp_architecture/client.py) · **MCP Host**: [host_app.py](../src/t02_mcp_architecture/host_app.py)
- **Antigravity Plugin Bundle**: [.agents/plugins/issue-search-mcp/mcp_config.json](../.agents/plugins/issue-search-mcp/mcp_config.json)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **Scenarios Passed**: **4/4 (100.0%)**
- **Evaluation Gateway**: **PASS**

## 1. MCP Primitives Comparison (`Tools` vs `Resources` vs `Prompts`)

| Primitive | Controlled By | Side Effects | Implemented in `l3ai-issue-search-mcp` |
|---|---|---|---|
| **`Tools`** | **Model (LLM)** decides when & with what args to call | May compute, search, or mutate external state | `search_issues(query, status, priority, assignee, limit)`, `get_issue_status(issue_key, include_comments)` |
| **`Resources`** | **Application / Host** attaches URI data into context | Read-only data fetch (like HTTP `GET`) | `issue://projects/L3AI/summary` (JSON), `issue://guides/triage-sla` (Markdown) |
| **`Prompts`** | **User** explicitly triggers (e.g., `/slash-command`) | Pure template rendering | `blocker_standup_digest(project_key)` |

## 2. Transport Comparison (`stdio` vs `Streamable HTTP`)

| Dimension | `stdio` (`stdin`/`stdout` child process) | `Streamable HTTP` (`POST /mcp` + `Mcp-Session-Id`) |
|---|---|---|
| **When to use** | Local IDE/desktop tools (Antigravity, Claude Desktop, local git/DB/filesystem helpers) | Shared team/cloud services, multi-user enterprise APIs, remote microservices |
| **Process lifecycle** | 1 Client spawns 1 dedicated local child process | 1 central server handles many concurrent remote Clients |
| **Network & Auth** | Zero open network ports; inherits local OS user permissions | Standard HTTPS, OAuth2 / Bearer tokens, API gateways, `Mcp-Session-Id` |
| **Client dependency** | Host machine must have server runtime (`python`/`node`/binary) installed | Zero server runtime needed on client machine — only HTTP |

## 3. End-to-End Verification Scenarios

| ID | Transport | Scenario | Verdict |
|---|---|---|---|
| `T02-S1` | `stdio` | Stdio Handshake & All 3 Primitives (`tools`, `resources`, `prompts` + `isError`) | **PASS** |
| `T02-S2` | `stdio` | Gemini Host -> StdioMCPClient -> MCPServer (`search_issues` keyword='redis') | **PASS** |
| `T02-S3` | `stdio` | Combined Primitives — MCP Prompt + Attached SLA Resource + `search_issues(status='BLOCKED')` | **PASS** |
| `T02-S4` | `streamable-http` | Streamable HTTP Transport Parity (`POST /mcp`, session_id issued) + Gemini Search | **PASS** |

## 4. Captured JSON-RPC 2.0 Wire Logs & Host Responses

### T02-S1 (`stdio`) — Stdio Handshake & All 3 Primitives (`tools`, `resources`, `prompts` + `isError`)
- **JSON-RPC Wire Sample (`-->` Client to Server, `<--` Server to Client)**:
```json
[
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 1,
      "method": "initialize",
      "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {
          "name": "l3ai-mcp-client",
          "version": "1.0.0"
        }
      }
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 1,
      "result": {
        "protocolVersion": "2025-03-26",
        "capabilities": {
          "tools": {
            "listChanged": false
          },
          "resources": {
            "subscribe": false,
            "listChanged": false
          },
          "prompts": {
            "listChanged": false
          }
        },
        "serverInfo": {
          "name": "l3ai-issue-search-mcp",
          "version": "1.0.0"
        }
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "method": "notifications/initialized"
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 2,
      "method": "tools/list",
      "params": {}
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 2,
      "result": {
        "tools": [
          {
            "name": "search_issues",
            "description": "Search issues in the L3AI tracker by keyword query (`query`) and/or filter by `status` ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'), `priority` ('P0'..'P3'), or `assignee`. Read-only tool.",
            "annotations": {
              "readOnlyHint": true
            },
            "inputSchema": {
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
                  "description": "Optional case-insensitive keyword matched against issue key, title, blocker reason, or comments (e.g., 'redis', 'schema', 'jmx').",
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
                  "description": "Optional workflow status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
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
                  "description": "Optional exact or partial assignee username (e.g., 'phong.cao', 'linh.nguyen').",
                  "title": "Assignee"
                },
                "limit": {
                  "default": 10,
                  "description": "Maximum number of matching issues to return (1..20).",
                  "maximum": 20,
                  "minimum": 1,
                  "title": "Limit",
                  "type": "integer"
                }
              },
              "title": "SearchIssuesInput",
              "type": "object"
            }
          },
          {
            "name": "get_issue_status",
            "description": "Fetch full details (status, priority, assignee, sprint, blocker_reason, comments) for a single exact issue key matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (e.g., 'L3AI-104'). Read-only tool.",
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
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 3,
      "method": "resources/list",
      "params": {}
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 3,
      "result": {
        "resources": [
          {
            "uri": "issue://projects/L3AI/summary",
            "name": "L3AI Project Status Summary",
            "description": "Read-only JSON snapshot of issue counts by status and priority.",
            "mimeType": "application/json"
          },
          {
            "uri": "issue://guides/triage-sla",
            "name": "Issue Triage & SLA Policy",
            "description": "Team response-time and resolution SLA guidelines for P0..P3 issues.",
            "mimeType": "text/markdown"
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 4,
      "method": "resources/read",
      "params": {
        "uri": "issue://projects/L3AI/summary"
      }
    }
  }
]
```

### T02-S2 (`stdio`) — Gemini Host -> StdioMCPClient -> MCPServer (`search_issues` keyword='redis')
- **Host Final Answer**: Dưới đây là thông tin về các issue liên quan đến `redis` trong hệ thống:

* **Mã issue:** L3AI-102
* **Tiêu đề:** Provision staging Redis cluster for webhook rate limiter
* **Trạng thái:** BLOCKED (Bị chặn)
* **Người phụ trách (Assignee):** linh.nguyen
* **Độ ưu tiên:** P0
* **Lý do bị chặn (Blocker reason):** Waiting on VPC peering firewall rule CHG-4910 from Infra Security.
- **JSON-RPC Wire Sample (`-->` Client to Server, `<--` Server to Client)**:
```json
[
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 8,
      "method": "tools/list",
      "params": {}
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 8,
      "result": {
        "tools": [
          {
            "name": "search_issues",
            "description": "Search issues in the L3AI tracker by keyword query (`query`) and/or filter by `status` ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'), `priority` ('P0'..'P3'), or `assignee`. Read-only tool.",
            "annotations": {
              "readOnlyHint": true
            },
            "inputSchema": {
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
                  "description": "Optional case-insensitive keyword matched against issue key, title, blocker reason, or comments (e.g., 'redis', 'schema', 'jmx').",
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
                  "description": "Optional workflow status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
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
                  "description": "Optional exact or partial assignee username (e.g., 'phong.cao', 'linh.nguyen').",
                  "title": "Assignee"
                },
                "limit": {
                  "default": 10,
                  "description": "Maximum number of matching issues to return (1..20).",
                  "maximum": 20,
                  "minimum": 1,
                  "title": "Limit",
                  "type": "integer"
                }
              },
              "title": "SearchIssuesInput",
              "type": "object"
            }
          },
          {
            "name": "get_issue_status",
            "description": "Fetch full details (status, priority, assignee, sprint, blocker_reason, comments) for a single exact issue key matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (e.g., 'L3AI-104'). Read-only tool.",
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
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 9,
      "method": "tools/call",
      "params": {
        "name": "search_issues",
        "arguments": {
          "query": "redis"
        }
      }
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 9,
      "result": {
        "content": [
          {
            "type": "text",
            "text": "{\"total_matches\": 1, \"returned_count\": 1, \"applied_filters\": {\"query\": \"redis\", \"status\": null, \"priority\": null, \"assignee\": null}, \"issues\": [{\"issue_key\": \"L3AI-102\", \"title\": \"Provision staging Redis cluster for webhook rate limiter\", \"status\": \"BLOCKED\", \"priority\": \"P0\", \"assignee\": \"linh.nguyen\", \"sprint\": \"Sprint-2026-W52\", \"blocker_reason\": \"Waiting on VPC peering firewall rule CHG-4910 from Infra Security.\"}]}"
          }
        ],
        "isError": false
      }
    }
  }
]
```

### T02-S3 (`stdio`) — Combined Primitives — MCP Prompt + Attached SLA Resource + `search_issues(status='BLOCKED')`
- **Host Final Answer**: Dưới đây là tóm tắt các issue đang ở trạng thái **BLOCKED** trong dự án L3AI chuẩn bị cho buổi họp standup, đối chiếu theo chính sách SLA:

1. **L3AI-102**
   - **Tiêu đề:** Provision staging Redis cluster for webhook rate limiter
   - **Độ ưu tiên (Priority):** **P0** (Critical / Blocker)
   - **Người phụ trách (Assignee):** `linh.nguyen`
   - **Sprint:** `Sprint-2026-W52`
   - **Nguyên nhân bị block:** `Waiting on VPC peering firewall rule CHG-4910 from Infra Security.`
   - **Đối chiếu SLA:** Vì đây là issue P0, chính sách yêu cầu phải phản hồi trong vòng 15 phút và cần được unblock/giảm nhẹ trong vòng **4 giờ**. Hiện tại cần đẩy nhanh phía Infra Security phê duyệt rule CHG-4910 để tránh vi phạm SLA.
- **JSON-RPC Wire Sample (`-->` Client to Server, `<--` Server to Client)**:
```json
[
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 10,
      "method": "tools/list",
      "params": {}
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 10,
      "result": {
        "tools": [
          {
            "name": "search_issues",
            "description": "Search issues in the L3AI tracker by keyword query (`query`) and/or filter by `status` ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'), `priority` ('P0'..'P3'), or `assignee`. Read-only tool.",
            "annotations": {
              "readOnlyHint": true
            },
            "inputSchema": {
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
                  "description": "Optional case-insensitive keyword matched against issue key, title, blocker reason, or comments (e.g., 'redis', 'schema', 'jmx').",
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
                  "description": "Optional workflow status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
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
                  "description": "Optional exact or partial assignee username (e.g., 'phong.cao', 'linh.nguyen').",
                  "title": "Assignee"
                },
                "limit": {
                  "default": 10,
                  "description": "Maximum number of matching issues to return (1..20).",
                  "maximum": 20,
                  "minimum": 1,
                  "title": "Limit",
                  "type": "integer"
                }
              },
              "title": "SearchIssuesInput",
              "type": "object"
            }
          },
          {
            "name": "get_issue_status",
            "description": "Fetch full details (status, priority, assignee, sprint, blocker_reason, comments) for a single exact issue key matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (e.g., 'L3AI-104'). Read-only tool.",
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
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 11,
      "method": "resources/read",
      "params": {
        "uri": "issue://guides/triage-sla"
      }
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 11,
      "result": {
        "contents": [
          {
            "uri": "issue://guides/triage-sla",
            "mimeType": "text/markdown",
            "text": "# L3AI Issue Triage & SLA Policy\n- **P0 (Critical / Blocker)**: Acknowledge within 15m; unblock or mitigate within 4h.\n- **P1 (High)**: Assign owner within 2h; target resolution within current sprint.\n- **P2 (Medium)**: Standard backlog priority; target within 2 sprints.\n- **P3 (Low)**: Cosmetic or minor housekeeping.\n"
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 12,
      "method": "tools/call",
      "params": {
        "name": "search_issues",
        "arguments": {
          "status": "BLOCKED"
        }
      }
    }
  },
  {
    "direction": "<--",
    "transport": "stdio",
    "metadata": {},
    "payload": {
      "jsonrpc": "2.0",
      "id": 12,
      "result": {
        "content": [
          {
            "type": "text",
            "text": "{\"total_matches\": 1, \"returned_count\": 1, \"applied_filters\": {\"query\": null, \"status\": \"BLOCKED\", \"priority\": null, \"assignee\": null}, \"issues\": [{\"issue_key\": \"L3AI-102\", \"title\": \"Provision staging Redis cluster for webhook rate limiter\", \"status\": \"BLOCKED\", \"priority\": \"P0\", \"assignee\": \"linh.nguyen\", \"sprint\": \"Sprint-2026-W52\", \"blocker_reason\": \"Waiting on VPC peering firewall rule CHG-4910 from Infra Security.\"}]}"
          }
        ],
        "isError": false
      }
    }
  }
]
```

### T02-S4 (`streamable-http`) — Streamable HTTP Transport Parity (`POST /mcp`, session_id issued) + Gemini Search
- **Host Final Answer**: Dưới đây là các issue liên quan đến từ khóa `schema`:

1. **L3AI-101**
   - **Tiêu đề:** Standardize XML prompt boundaries across extraction pipelines
   - **Trạng thái:** `DONE`

2. **L3AI-104**
   - **Tiêu đề:** Add host-side JSON Schema validation and is_error feedback to MCP tool runner
   - **Trạng thái:** `IN_PROGRESS`
- **JSON-RPC Wire Sample (`-->` Client to Server, `<--` Server to Client)**:
```json
[
  {
    "direction": "-->",
    "transport": "streamable-http",
    "metadata": {
      "session_id": null
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 1,
      "method": "initialize",
      "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {
          "name": "l3ai-mcp-client",
          "version": "1.0.0"
        }
      }
    }
  },
  {
    "direction": "<--",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 1,
      "result": {
        "protocolVersion": "2025-03-26",
        "capabilities": {
          "tools": {
            "listChanged": false
          },
          "resources": {
            "subscribe": false,
            "listChanged": false
          },
          "prompts": {
            "listChanged": false
          }
        },
        "serverInfo": {
          "name": "l3ai-issue-search-mcp",
          "version": "1.0.0"
        }
      }
    }
  },
  {
    "direction": "-->",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "method": "notifications/initialized"
    }
  },
  {
    "direction": "-->",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 2,
      "method": "tools/list",
      "params": {}
    }
  },
  {
    "direction": "<--",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 2,
      "result": {
        "tools": [
          {
            "name": "search_issues",
            "description": "Search issues in the L3AI tracker by keyword query (`query`) and/or filter by `status` ('OPEN', 'IN_PROGRESS', 'BLOCKED', 'DONE'), `priority` ('P0'..'P3'), or `assignee`. Read-only tool.",
            "annotations": {
              "readOnlyHint": true
            },
            "inputSchema": {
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
                  "description": "Optional case-insensitive keyword matched against issue key, title, blocker reason, or comments (e.g., 'redis', 'schema', 'jmx').",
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
                  "description": "Optional workflow status filter: 'OPEN', 'IN_PROGRESS', 'BLOCKED', or 'DONE'.",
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
                  "description": "Optional exact or partial assignee username (e.g., 'phong.cao', 'linh.nguyen').",
                  "title": "Assignee"
                },
                "limit": {
                  "default": 10,
                  "description": "Maximum number of matching issues to return (1..20).",
                  "maximum": 20,
                  "minimum": 1,
                  "title": "Limit",
                  "type": "integer"
                }
              },
              "title": "SearchIssuesInput",
              "type": "object"
            }
          },
          {
            "name": "get_issue_status",
            "description": "Fetch full details (status, priority, assignee, sprint, blocker_reason, comments) for a single exact issue key matching ^[A-Z][A-Z0-9]{1,9}-\\d{1,5}$ (e.g., 'L3AI-104'). Read-only tool.",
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
          }
        ]
      }
    }
  },
  {
    "direction": "-->",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 3,
      "method": "tools/call",
      "params": {
        "name": "search_issues",
        "arguments": {
          "query": "schema"
        }
      }
    }
  },
  {
    "direction": "<--",
    "transport": "streamable-http",
    "metadata": {
      "session_id": "d24a7c7a-6ff7-4f3b-a0a7-c2f004b85600"
    },
    "payload": {
      "jsonrpc": "2.0",
      "id": 3,
      "result": {
        "content": [
          {
            "type": "text",
            "text": "{\"total_matches\": 2, \"returned_count\": 2, \"applied_filters\": {\"query\": \"schema\", \"status\": null, \"priority\": null, \"assignee\": null}, \"issues\": [{\"issue_key\": \"L3AI-101\", \"title\": \"Standardize XML prompt boundaries across extraction pipelines\", \"status\": \"DONE\", \"priority\": \"P1\", \"assignee\": \"minh.tran\", \"sprint\": \"Sprint-2026-W51\"}, {\"issue_key\": \"L3AI-104\", \"title\": \"Add host-side JSON Schema validation and is_error feedback to MCP tool runner\", \"status\": \"IN_PROGRESS\", \"priority\": \"P1\", \"assignee\": \"phong.cao\", \"sprint\": \"Sprint-2026-W52\"}]}"
          }
        ],
        "isError": false
      }
    }
  }
]
```
