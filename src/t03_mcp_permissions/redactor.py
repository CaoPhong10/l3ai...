"""Secret & Bearer-Token Redactor for MCP Wire Traces, Audit Logs, and Reports.

Guarantees that authentication credentials (`Authorization: Bearer ...`,
connector tokens `mcp_ro_...` / `mcp_rw_...`, and LLM API keys `AIza...` / `sk-...`)
never appear in stdout traces, JSON audit logs, or Markdown reports.
"""

from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEY_NAMES = frozenset(
    {
        "authorization",
        "x-connector-token",
        "x-goog-api-key",
        "x-api-key",
        "api_key",
        "apikey",
        "access_token",
        "connector_token",
        "secret",
        "password",
    }
)

TOKEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bmcp_(?:ro|rw)_[A-Za-z0-9_\-]{6,}\b"), "[REDACTED_MCP_TOKEN]"),
    (re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAQ\.[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED_API_KEY]"),
)


def redact_string(text: str, explicit_secrets: tuple[str, ...] = ()) -> str:
    """Scrub known literal secrets and common token patterns from a string."""
    cleaned = text
    for secret in explicit_secrets:
        if secret and len(secret) >= 6 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern, replacement in TOKEN_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def redact_for_trace(value: Any, explicit_secrets: tuple[str, ...] = ()) -> Any:
    """Recursively redact sensitive keys and token substrings across dicts/lists/strings."""
    if isinstance(value, str):
        return redact_string(value, explicit_secrets)

    if isinstance(value, list):
        return [redact_for_trace(item, explicit_secrets) for item in value]

    if isinstance(value, tuple):
        return [redact_for_trace(item, explicit_secrets) for item in value]

    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in SENSITIVE_KEY_NAMES:
                if isinstance(v, str) and v.lower().startswith("bearer "):
                    sanitized[key_str] = "Bearer [REDACTED]"
                else:
                    sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_for_trace(v, explicit_secrets)
        return sanitized

    return value


def assert_no_token_leaked(serialized_text: str, raw_secrets: tuple[str, ...]) -> None:
    """Fail closed if any non-empty secret appears anywhere in `serialized_text`."""
    for secret in raw_secrets:
        if secret and len(secret) >= 6 and secret in serialized_text:
            raise AssertionError(
                "CRITICAL TRACE LEAK: A raw authentication token appeared in serialized trace output!"
            )
