"""Structured output execution engine with schema validation, bounded retries,
and infinite-loop guards.

Implements the Prompting Evaluation Gateway requirements:
- Validate structured output with a Pydantic schema before any downstream use.
- Max-retries policy: on malformed output, re-prompt with the EXACT validation
  error, at most 2 retries (never resend an identical prompt expecting a
  different result).
- Infinite-loop guard: hard cap at `MAX_ALLOWED_RETRIES = 2`; if still invalid,
  fail visibly with a structured error trace.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from src.core.llm_client import LLMClient, LLMMessage, LLMResponse

T = TypeVar("T", bound=BaseModel)

MAX_ALLOWED_RETRIES = 2


@dataclass
class AttemptTrace:
    attempt_number: int
    raw_output: str
    error: str | None
    latency_ms: float


@dataclass
class StructuredRunResult(Generic[T]):
    prompt_id: str
    prompt_version: str
    provider: str
    model: str
    temperature: float
    valid: bool
    parsed: T | None
    attempts: int
    retries_used: int
    total_latency_ms: float
    traces: list[AttemptTrace] = field(default_factory=list)
    final_error: str | None = None
    template_hash: str | None = None
    stable_prefix_hash: str | None = None
    thinking_budget: int | None = None
    thinking_level: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    thoughts_tokens: int = 0
    cached_tokens: int = 0

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.prompt_id,
            "prompt_id": self.prompt_id,
            "prompt_version": self.prompt_version,
            "template_hash": self.template_hash,
            "stable_prefix_hash": self.stable_prefix_hash,
            "thinking_budget": self.thinking_budget,
            "thinking_level": self.thinking_level,
            "provider": self.provider,
            "model": self.model,
            "temperature": self.temperature,
            "valid": self.valid,
            "parsed": self.parsed.model_dump() if self.parsed is not None else None,
            "attempts": self.attempts,
            "retries_used": self.retries_used,
            "total_latency_ms": round(self.total_latency_ms, 2),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "thoughts_tokens": self.thoughts_tokens,
            "cached_tokens": self.cached_tokens,
            "final_error": self.final_error,
            "traces": [
                {
                    "attempt_number": t.attempt_number,
                    "error": t.error,
                    "latency_ms": t.latency_ms,
                    "raw_output_preview": t.raw_output[:400],
                }
                for t in self.traces
            ],
        }


class StructuredOutputError(RuntimeError):
    """Raised when structured output fails validation after max retries."""

    def __init__(self, message: str, result: StructuredRunResult[Any]) -> None:
        super().__init__(message)
        self.result = result


def extract_json_payload(raw_text: str) -> str:
    """Extract raw JSON object from response, stripping markdown code fences if present."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    # Fallback: slice from first '{' to last '}' if surrounded by prose
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return cleaned[first_brace : last_brace + 1]
    return cleaned


def run_structured(
    *,
    client: LLMClient,
    prompt_id: str,
    prompt_version: str,
    system_prompt: str,
    user_prompt: str,
    schema_cls: type[T],
    max_retries: int = MAX_ALLOWED_RETRIES,
    raise_on_failure: bool = False,
    template_hash: str | None = None,
    stable_prefix_hash: str | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
) -> StructuredRunResult[T]:
    """Execute a prompt and validate its JSON output against `schema_cls`.

    Infinite-loop guard:
        `max_retries` is strictly clamped to [0, MAX_ALLOWED_RETRIES] (max 2).
    Max-retries policy:
        Each retry appends the model's invalid reply + the exact validation error
        message, guaranteeing we never resend an identical prompt.
    """
    if max_retries < 0 or max_retries > MAX_ALLOWED_RETRIES:
        raise ValueError(
            f"Infinite-loop guard violation: max_retries={max_retries} is outside "
            f"permitted range [0, {MAX_ALLOWED_RETRIES}]."
        )

    messages: list[LLMMessage] = [LLMMessage(role="user", content=user_prompt)]
    traces: list[AttemptTrace] = []
    total_latency_ms = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_thoughts_tokens = 0
    total_cached_tokens = 0
    last_error: str | None = None

    for attempt_idx in range(max_retries + 1):
        attempt_num = attempt_idx + 1
        response: LLMResponse = client.complete(
            system_prompt=system_prompt,
            messages=messages,
            json_mode=True,
            thinking_budget=thinking_budget,
            thinking_level=thinking_level,
        )
        total_latency_ms += response.latency_ms
        total_prompt_tokens += int(response.prompt_tokens or 0)
        total_completion_tokens += int(response.completion_tokens or 0)
        total_thoughts_tokens += int((response.raw_metadata or {}).get("thoughts_tokens", 0) or 0)
        total_cached_tokens += int((response.raw_metadata or {}).get("cached_tokens", 0) or 0)
        raw_text = response.content

        try:
            json_str = extract_json_payload(raw_text)
            data = json.loads(json_str)
            parsed = schema_cls.model_validate(data)
            traces.append(
                AttemptTrace(
                    attempt_number=attempt_num,
                    raw_output=raw_text,
                    error=None,
                    latency_ms=response.latency_ms,
                )
            )
            return StructuredRunResult(
                prompt_id=prompt_id,
                prompt_version=prompt_version,
                provider=response.provider,
                model=response.model,
                temperature=client.temperature,
                valid=True,
                parsed=parsed,
                attempts=attempt_num,
                retries_used=attempt_idx,
                total_latency_ms=round(total_latency_ms, 2),
                traces=traces,
                final_error=None,
                template_hash=template_hash,
                stable_prefix_hash=stable_prefix_hash,
                thinking_budget=thinking_budget,
                thinking_level=thinking_level,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                thoughts_tokens=total_thoughts_tokens,
                cached_tokens=total_cached_tokens,
            )
        except (json.JSONDecodeError, ValidationError) as exc:
            error_msg = str(exc)
            last_error = error_msg
            traces.append(
                AttemptTrace(
                    attempt_number=attempt_num,
                    raw_output=raw_text,
                    error=error_msg,
                    latency_ms=response.latency_ms,
                )
            )

            # Never resend identical prompt: append assistant's malformed output
            # and the exact validation error to guide the bounded correction.
            if attempt_idx < max_retries:
                messages.append(LLMMessage(role="assistant", content=raw_text))
                messages.append(
                    LLMMessage(
                        role="user",
                        content=(
                            "<validation_error>\n"
                            "Your previous JSON output failed strict schema validation with this exact error:\n"
                            f"{error_msg}\n"
                            "</validation_error>\n"
                            "Return a single corrected JSON object that satisfies the exact schema contract. "
                            "Do not include markdown commentary outside the JSON."
                        ),
                    )
                )

    result: StructuredRunResult[T] = StructuredRunResult(
        prompt_id=prompt_id,
        prompt_version=prompt_version,
        provider=client.provider,
        model=client.model,
        temperature=client.temperature,
        valid=False,
        parsed=None,
        attempts=max_retries + 1,
        retries_used=max_retries,
        total_latency_ms=round(total_latency_ms, 2),
        traces=traces,
        final_error=last_error,
        template_hash=template_hash,
        stable_prefix_hash=stable_prefix_hash,
        thinking_budget=thinking_budget,
        thinking_level=thinking_level,
        prompt_tokens=total_prompt_tokens,
        completion_tokens=total_completion_tokens,
        thoughts_tokens=total_thoughts_tokens,
        cached_tokens=total_cached_tokens,
    )
    if raise_on_failure:
        raise StructuredOutputError(
            f"Structured output failed validation after {result.attempts} attempts: {last_error}",
            result=result,
        )
    return result
