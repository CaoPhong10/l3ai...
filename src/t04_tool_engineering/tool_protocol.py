"""Cross-provider Tool-Calling Protocol Layer (AG 03 & PE 11 Compliance).

Implements two critical runtime guarantees:
1. **PE 11 — Safe `tool_choice` with Strict Tool Use**:
   - Models such as Claude Opus 5.5, Claude Sonnet 5.5 (and extended-thinking /
     strict-tool-use configurations) reject forced tool choice (`any` / specific `tool`).
   - `validate_tool_choice()` enforces `auto` or `none` on those models and fails fast
     with `UnsupportedToolChoiceError` if forced tool choice is requested.
   - Builds compliant payloads for BOTH:
     * Anthropic Messages API (`strict: true`, `additionalProperties: false`, `tool_choice: {"type": "auto"|"none"}`)
     * Gemini `generateContent` API (`toolConfig.functionCallingConfig.mode: "AUTO"|"NONE"`)
2. **AG 03 — Parallel `tool_result` Batching & Exact Matching `id`**:
   - Every proposed `tool_call` / `functionCall` is paired 1-to-1 with its `tool_result`
     using the exact matching `id` (`tool_use_id` / `functionResponse.id`).
   - All parallel tool calls emitted in a single assistant turn are executed and returned
     TOGETHER in the single immediately-following user/tool message.
   - Failures are always returned as structured `is_error: true` with an actionable message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from src.core.llm_client import LLMClient, LLMClientError
from src.t01_tool_schemas.tools import _clean_property_for_gemini

ToolChoiceMode = Literal["auto", "none", "any", "specific_tool"]

# Models that reject forced tool choice (`any` / forced specific tool) with strict tool use
# or extended thinking (per Anthropic Claude docs & PE 11).
FORCED_TOOL_CHOICE_UNSUPPORTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)^claude-opus-5[.\-_]5"),
    re.compile(r"(?i)^claude-sonnet-5[.\-_]5"),
    re.compile(r"(?i)^claude-opus-4"),
    re.compile(r"(?i)^claude-sonnet-4"),
    re.compile(r"(?i)^claude-3[.\-_]7-sonnet"),
)


class UnsupportedToolChoiceError(ValueError):
    """Raised when forced tool_choice is requested on a model/mode that only accepts auto/none."""


def model_rejects_forced_tool_choice(model_name: str) -> bool:
    """Return True if `model_name` rejects forced tool_choice with strict tool use / thinking."""
    cleaned = model_name.strip()
    return any(p.search(cleaned) for p in FORCED_TOOL_CHOICE_UNSUPPORTED_PATTERNS)


def validate_tool_choice(
    *,
    model_name: str,
    tool_choice: ToolChoiceMode = "auto",
    strict_tool_use: bool = True,
    extended_thinking: bool = False,
) -> ToolChoiceMode:
    """Enforce `auto` or `none` whenever strict tool use or model constraints reject forced choice."""
    if tool_choice not in ("auto", "none", "any", "specific_tool"):
        raise UnsupportedToolChoiceError(f"Unknown tool_choice mode: '{tool_choice}'")

    must_avoid_forced = (
        model_rejects_forced_tool_choice(model_name)
        or strict_tool_use
        or extended_thinking
    )
    if must_avoid_forced and tool_choice not in ("auto", "none"):
        raise UnsupportedToolChoiceError(
            f"Model '{model_name}' (strict_tool_use={strict_tool_use}, "
            f"extended_thinking={extended_thinking}) rejects forced tool_choice='{tool_choice}'. "
            "Use tool_choice='auto' or tool_choice='none' instead."
        )
    return tool_choice


def _ensure_strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of JSON schema guaranteed to set `additionalProperties: false` on objects."""
    out = dict(schema)
    if out.get("type") == "object":
        out["additionalProperties"] = False
    if "properties" in out and isinstance(out["properties"], dict):
        out["properties"] = {
            k: _ensure_strict_json_schema(v) if isinstance(v, dict) else v
            for k, v in out["properties"].items()
        }
    return out


def build_anthropic_tool_payload(
    *,
    model_name: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    mcp_tools: list[dict[str, Any]],
    tool_choice: ToolChoiceMode = "auto",
    strict_tool_use: bool = True,
    extended_thinking: bool = False,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    """Build an Anthropic Messages API request compliant with PE 11 (`strict: true` + `auto`/`none`)."""
    validated_choice = validate_tool_choice(
        model_name=model_name,
        tool_choice=tool_choice,
        strict_tool_use=strict_tool_use,
        extended_thinking=extended_thinking,
    )
    anthropic_tools = [
        {
            "name": t["name"],
            "description": t.get("description", ""),
            "input_schema": _ensure_strict_json_schema(t.get("inputSchema") or {"type": "object"}),
            "strict": strict_tool_use,
        }
        for t in mcp_tools
    ]
    return {
        "model": model_name,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": messages,
        "tools": anthropic_tools,
        "tool_choice": {"type": validated_choice},
    }


def build_gemini_tool_payload(
    *,
    model_name: str,
    system_prompt: str,
    contents: list[dict[str, Any]],
    mcp_tools: list[dict[str, Any]],
    tool_choice: ToolChoiceMode = "auto",
    strict_tool_use: bool = True,
    temperature: float = 0.0,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    """Build a Gemini `generateContent` request with explicit `toolConfig.functionCallingConfig`."""
    validated_choice = validate_tool_choice(
        model_name=model_name,
        tool_choice=tool_choice,
        strict_tool_use=strict_tool_use,
    )
    declarations = []
    for t in mcp_tools:
        schema = t.get("inputSchema") or {}
        props = {
            k: _clean_property_for_gemini(v)
            for k, v in (schema.get("properties") or {}).items()
        }
        declarations.append(
            {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": {
                    "type": "OBJECT",
                    "properties": props,
                    "required": schema.get("required", []),
                },
            }
        )

    gemini_mode = "NONE" if validated_choice == "none" else "AUTO"
    return {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "tools": [{"functionDeclarations": declarations}],
        "toolConfig": {
            "functionCallingConfig": {
                "mode": gemini_mode,
            }
        },
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }


@dataclass(frozen=True)
class CanonicalToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]
    provider_supplied_id: str | None = None


@dataclass(frozen=True)
class CanonicalToolResult:
    tool_use_id: str
    name: str
    is_error: bool
    content: dict[str, Any]

    def to_anthropic_block(self) -> dict[str, Any]:
        """Standard Anthropic/AG-03 `tool_result` block with matching `tool_use_id` & `is_error`."""
        return {
            "type": "tool_result",
            "tool_use_id": self.tool_use_id,
            "is_error": self.is_error,
            "content": self.content,
        }

    def to_gemini_part(self, *, include_wire_id: bool) -> dict[str, Any]:
        """Gemini `functionResponse` part; echoes exact `id` whenever the model supplied one."""
        fn_resp: dict[str, Any] = {
            "name": self.name,
            "response": {
                "tool_use_id": self.tool_use_id,
                "is_error": self.is_error,
                "content": self.content,
            },
        }
        if include_wire_id:
            fn_resp["id"] = self.tool_use_id
        return {"functionResponse": fn_resp}


def extract_gemini_tool_calls(
    model_content: dict[str, Any],
    *,
    round_idx: int,
) -> list[CanonicalToolCall]:
    """Extract all (possibly parallel) functionCalls from a single model turn."""
    calls: list[CanonicalToolCall] = []
    parts = model_content.get("parts") or []
    seq = 0
    for part in parts:
        if "functionCall" in part:
            seq += 1
            fc = part["functionCall"]
            provider_id = fc.get("id")
            call_id = str(provider_id) if provider_id else f"call_r{round_idx}_{seq:02d}"
            calls.append(
                CanonicalToolCall(
                    call_id=call_id,
                    name=str(fc.get("name", "")),
                    arguments=fc.get("args") or {},
                    provider_supplied_id=str(provider_id) if provider_id else None,
                )
            )
    return calls


def pack_parallel_tool_results_message(
    results: list[CanonicalToolResult],
    calls: list[CanonicalToolCall],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Package ALL parallel tool results together in ONE next message with 1:1 matching IDs.

    Returns:
      - `gemini_user_turn`: wire-ready Gemini `role: "user"` turn containing all `functionResponse` parts
      - `canonical_message`: provider-agnostic AG-03 audit message (`role: "user"`, list of `tool_result` blocks)
    """
    if len(results) != len(calls):
        raise ValueError(
            f"AG 03 violation: expected {len(calls)} tool_results, got {len(results)}."
        )
    for call, res in zip(calls, results):
        if res.tool_use_id != call.call_id:
            raise ValueError(
                f"AG 03 ID mismatch: call_id='{call.call_id}' vs tool_use_id='{res.tool_use_id}'."
            )

    gemini_parts = [
        res.to_gemini_part(include_wire_id=(call.provider_supplied_id is not None))
        for call, res in zip(calls, results)
    ]
    gemini_user_turn = {"role": "user", "parts": gemini_parts}
    canonical_message = {
        "role": "user",
        "content": [res.to_anthropic_block() for res in results],
    }
    return gemini_user_turn, canonical_message


def call_gemini_strict_tools(
    *,
    client: LLMClient,
    system_prompt: str,
    contents: list[dict[str, Any]],
    mcp_tools: list[dict[str, Any]],
    tool_choice: ToolChoiceMode = "auto",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute Gemini `generateContent` with explicit `toolConfig.functionCallingConfig.mode`."""
    payload = build_gemini_tool_payload(
        model_name=client.model,
        system_prompt=system_prompt,
        contents=contents,
        mcp_tools=mcp_tools,
        tool_choice=tool_choice,
        strict_tool_use=True,
        temperature=client.temperature,
    )
    api_key = client._get_api_key()
    url = (
        client.base_url
        or f"https://generativelanguage.googleapis.com/v1beta/models/{client.model}:generateContent"
    )
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    resp = client._post_with_rate_limit_backoff(url=url, headers=headers, payload=payload)
    if resp.status_code >= 400:
        raise LLMClientError(f"Gemini Tool API error ({resp.status_code}): {resp.text[:600]}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMClientError(f"Gemini returned no candidates: {data}")
    return candidates[0].get("content", {"role": "model", "parts": []}), payload["toolConfig"]
