"""Provider-agnostic LLM client supporting Gemini, OpenAI, Anthropic, OpenRouter,
Groq, Ollama, and deterministic Mock mode.

Uses standard `requests` HTTP calls so the project runs with minimal dependencies
while pinning explicit model versions and recording token/latency telemetry.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class LLMMessage:
    role: str  # "user" | "assistant"
    content: str


@dataclass(frozen=True)
class LLMResponse:
    content: str
    provider: str
    model: str
    latency_ms: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class LLMClientError(RuntimeError):
    """Raised when the upstream LLM provider call fails."""


class LLMClient:
    """Unified chat-completion client with explicit model pinning."""

    DEFAULT_MODELS = {
        "gemini": "gemini-3.5-flash-lite",
        "openai": "gpt-4o-mini",
        "anthropic": "claude-3-5-haiku-20241022",
        "openrouter": "openai/gpt-4o-mini",
        "groq": "llama-3.3-70b-versatile",
        "ollama": "llama3.1:8b",
        "mock": "mock-deterministic-v1",
    }

    OPENAI_COMPAT_URLS = {
        "openai": "https://api.openai.com/v1/chat/completions",
        "openrouter": "https://openrouter.ai/api/v1/chat/completions",
        "groq": "https://api.groq.com/api/v1/chat/completions",
        "ollama": "http://localhost:11434/v1/chat/completions",
    }

    API_KEY_ENV_VARS = {
        "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "openai": ("OPENAI_API_KEY",),
        "anthropic": ("ANTHROPIC_API_KEY",),
        "openrouter": ("OPENROUTER_API_KEY",),
        "groq": ("GROQ_API_KEY",),
        "ollama": (),
        "mock": (),
    }

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        timeout_seconds: int = 60,
        mock_handler: Callable[[str, list[LLMMessage]], str] | None = None,
    ) -> None:
        self.provider = (provider or os.getenv("LLM_PROVIDER", "gemini")).strip().lower()
        if self.provider not in self.DEFAULT_MODELS:
            raise ValueError(
                f"Unsupported LLM_PROVIDER '{self.provider}'. "
                f"Choose one of: {', '.join(sorted(self.DEFAULT_MODELS))}"
            )
        self.model = (model or os.getenv("LLM_MODEL") or self.DEFAULT_MODELS[self.provider]).strip()
        self.temperature = (
            float(os.getenv("LLM_TEMPERATURE", "0.0")) if temperature is None else float(temperature)
        )
        self.timeout_seconds = timeout_seconds
        self.base_url = os.getenv("LLM_BASE_URL", "").strip() or None
        self.request_delay_seconds = float(os.getenv("LLM_REQUEST_DELAY_SECONDS", "0.0"))
        self._mock_handler = mock_handler

    def _post_with_rate_limit_backoff(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        max_rate_retries: int = 5,
    ) -> requests.Response:
        """HTTP POST with polite pacing and automatic backoff on 429/503 rate limits."""
        if self.request_delay_seconds > 0:
            time.sleep(self.request_delay_seconds)

        wait_schedule = (5, 12, 22, 35, 60)
        resp: requests.Response | None = None
        for attempt in range(max_rate_retries + 1):
            resp = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.timeout_seconds,
            )
            if resp.status_code not in (429, 503) or attempt == max_rate_retries:
                return resp

            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                sleep_s = min(int(retry_after) + 1, 65)
            else:
                sleep_s = wait_schedule[min(attempt, len(wait_schedule) - 1)]
            print(
                f"[{self.provider}] HTTP {resp.status_code} rate limit/transient error; "
                f"waiting {sleep_s}s before retry {attempt + 1}/{max_rate_retries}...",
                flush=True,
            )
            time.sleep(sleep_s)

        assert resp is not None
        return resp

    def _get_api_key(self) -> str:
        env_names = self.API_KEY_ENV_VARS[self.provider]
        for env_name in env_names:
            val = os.getenv(env_name, "").strip()
            if val:
                return val
        raise LLMClientError(
            f"Missing API key for provider '{self.provider}'. "
            f"Set one of {env_names} in your .env file (copy .env.example to .env)."
        )

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        json_mode: bool = True,
        max_tokens: int = 4096,
        thinking_budget: int | None = None,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        start = time.perf_counter()

        if self.provider == "mock":
            if self._mock_handler is None:
                raise LLMClientError("Mock provider requires a mock_handler.")
            content = self._mock_handler(system_prompt, messages)
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            mock_level_tokens = {"minimal": 0, "low": 64, "medium": 256, "high": 512}
            if thinking_level is not None:
                mock_thoughts = mock_level_tokens.get(thinking_level.lower(), 0)
            elif thinking_budget:
                mock_thoughts = int(thinking_budget // 4)
            else:
                mock_thoughts = 0
            return LLMResponse(
                content=content,
                provider=self.provider,
                model=self.model,
                latency_ms=latency_ms,
                prompt_tokens=0,
                completion_tokens=0,
                raw_metadata={
                    "mode": "mock",
                    "thinking_budget": thinking_budget,
                    "thinking_level": thinking_level,
                    "thoughts_tokens": mock_thoughts,
                    "cached_tokens": 0,
                },
            )

        if self.provider == "gemini":
            return self._call_gemini(
                system_prompt,
                messages,
                json_mode,
                max_tokens,
                start,
                thinking_budget=thinking_budget,
                thinking_level=thinking_level,
            )
        if self.provider == "anthropic":
            return self._call_anthropic(system_prompt, messages, max_tokens, start)
        return self._call_openai_compat(system_prompt, messages, json_mode, max_tokens, start)

    def _call_gemini(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
        json_mode: bool,
        max_tokens: int,
        start: float,
        thinking_budget: int | None = None,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        api_key = self._get_api_key()
        url = (
            self.base_url
            or f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
        ]
        gen_config: dict[str, Any] = {
            "temperature": self.temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            gen_config["responseMimeType"] = "application/json"
        if thinking_level is not None:
            gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}
        elif thinking_budget is not None:
            gen_config["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}

        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_config,
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        resp = self._post_with_rate_limit_backoff(url=url, headers=headers, payload=payload)
        if resp.status_code >= 400:
            raise LLMClientError(f"Gemini API error ({resp.status_code}): {resp.text[:500]}")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMClientError(f"Gemini returned no candidates: {data}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought", False))
        usage = data.get("usageMetadata", {})
        return LLMResponse(
            content=text,
            provider=self.provider,
            model=self.model,
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
            prompt_tokens=usage.get("promptTokenCount"),
            completion_tokens=usage.get("candidatesTokenCount"),
            raw_metadata={
                "thoughts_tokens": usage.get("thoughtsTokenCount", 0) or 0,
                "cached_tokens": usage.get("cachedContentTokenCount", 0) or 0,
                "total_tokens": usage.get("totalTokenCount"),
                "thinking_budget": thinking_budget,
                "thinking_level": thinking_level,
            },
        )

    def _call_anthropic(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
        max_tokens: int,
        start: float,
    ) -> LLMResponse:
        api_key = self._get_api_key()
        url = self.base_url or "https://api.anthropic.com/v1/messages"
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": self.temperature,
            "system": system_prompt,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        resp = self._post_with_rate_limit_backoff(url=url, headers=headers, payload=payload)
        if resp.status_code >= 400:
            raise LLMClientError(f"Anthropic API error ({resp.status_code}): {resp.text[:500]}")
        data = resp.json()
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage", {})
        return LLMResponse(
            content=text,
            provider=self.provider,
            model=self.model,
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
        )

    def _call_openai_compat(
        self,
        system_prompt: str,
        messages: list[LLMMessage],
        json_mode: bool,
        max_tokens: int,
        start: float,
    ) -> LLMResponse:
        url = self.base_url or self.OPENAI_COMPAT_URLS[self.provider]
        headers = {"Content-Type": "application/json"}
        if self.provider != "ollama":
            headers["Authorization"] = f"Bearer {self._get_api_key()}"

        chat_messages = [{"role": "system", "content": system_prompt}] + [
            {"role": m.role, "content": m.content} for m in messages
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "messages": chat_messages,
        }
        if json_mode and self.provider in ("openai", "groq", "openrouter"):
            payload["response_format"] = {"type": "json_object"}

        resp = self._post_with_rate_limit_backoff(url=url, headers=headers, payload=payload)
        if resp.status_code >= 400:
            raise LLMClientError(
                f"{self.provider} API error ({resp.status_code}): {resp.text[:500]}"
            )
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMClientError(f"{self.provider} returned no choices: {data}")
        text = choices[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        return LLMResponse(
            content=text,
            provider=self.provider,
            model=self.model,
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )
