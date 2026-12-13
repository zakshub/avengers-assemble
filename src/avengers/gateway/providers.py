"""Fail-closed stdlib HTTP provider adapters for GPT, Claude, Gemini, and OpenRouter Free.

All adapters enforce ADR-0004:
- Zero third-party SDK dependencies (uses Python stdlib urllib.request).
- Never silently substitutes mock outputs when credentials are missing.
- Computes exact integer micro-USD cost (ceiling division so cost is never underestimated).
- OpenRouterFreeAdapter rejects any non-`:free` model or non-zero cost before and after call.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from avengers.errors import SpendViolationError, ValidationError
from avengers.gateway.router import ModelRequest
from avengers.models import ExecutionMode, require_strict_int

HttpTransport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


@dataclass(frozen=True)
class TokenPriceMicrosPerMillion:
    """Exact integer micro-USD price per 1,000,000 input/output tokens."""

    input_micros_per_m: int
    output_micros_per_m: int

    def compute_cost_micros(self, input_tokens: int, output_tokens: int) -> int:
        require_strict_int(input_tokens, "input_tokens")
        require_strict_int(output_tokens, "output_tokens")
        if input_tokens < 0 or output_tokens < 0:
            raise ValidationError("Token counts must be non-negative integers")
        # Ceiling integer division so fractional micro-USD is never rounded down to 0
        raw = input_tokens * self.input_micros_per_m + output_tokens * self.output_micros_per_m
        return (raw + 999_999) // 1_000_000 if raw > 0 else 0


def _default_json_post(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        parsed = json.loads(resp.read().decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValidationError("Provider HTTP response must be a JSON object")
    return parsed


def _extract_json_output(text: str) -> dict[str, Any]:
    """Parse structured JSON output returned by an LLM; fail closed if non-JSON."""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            stripped = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Provider output is not valid structured JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValidationError("Provider structured JSON output must be an object")
    return parsed


class _BaseHttpProviderAdapter:
    provider_name: str
    env_var: str
    execution_mode: ExecutionMode = ExecutionMode.LIVE_PROVIDER

    def __init__(
        self,
        *,
        pricing_by_model: dict[str, TokenPriceMicrosPerMillion] | None = None,
        timeout_seconds: float = 30.0,
        http_transport: HttpTransport | None = None,
    ) -> None:
        self.pricing_by_model = dict(pricing_by_model or {})
        self.timeout_seconds = float(timeout_seconds)
        self._transport = http_transport or _default_json_post

    def _require_api_key(self) -> str:
        val = os.environ.get(self.env_var, "").strip()
        if not val:
            raise ValidationError(
                f"Provider '{self.provider_name}' credential env var '{self.env_var}' "
                "is not configured; refusing silent mock substitution"
            )
        return val

    def _compute_verified_cost(
        self, model: str, input_tokens: int, output_tokens: int
    ) -> tuple[int, bool]:
        price = self.pricing_by_model.get(model)
        if price is None:
            return 0, False
        return price.compute_cost_micros(input_tokens, output_tokens), True


class OpenAIProviderAdapter(_BaseHttpProviderAdapter):
    """Provider-neutral OpenAI Chat Completions adapter (stdlib HTTP, fail closed)."""

    provider_name = "openai"
    env_var = "OPENAI_API_KEY"
    endpoint = "https://api.openai.com/v1/chat/completions"

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        api_key = self._require_api_key()
        body = {
            "model": request.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"You are executing role '{request.role_id}' operation "
                        f"'{request.operation}'. Return strict JSON only."
                    ),
                },
                {"role": "user", "content": json.dumps(request.payload, sort_keys=True)},
            ],
        }
        raw = self._transport(
            self.endpoint,
            {"Authorization": f"Bearer {api_key}"},
            body,
            self.timeout_seconds,
        )
        content = str(raw["choices"][0]["message"]["content"])
        usage = raw.get("usage", {})
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        cost_micros, verified = self._compute_verified_cost(request.model, in_tok, out_tok)
        return {
            "output": _extract_json_output(content),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "actual_cost_micros": cost_micros,
            "pricing_verified": verified,
        }


class AnthropicProviderAdapter(_BaseHttpProviderAdapter):
    """Provider-neutral Anthropic Messages API adapter (stdlib HTTP, fail closed)."""

    provider_name = "anthropic"
    env_var = "ANTHROPIC_API_KEY"
    endpoint = "https://api.anthropic.com/v1/messages"

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        api_key = self._require_api_key()
        body = {
            "model": request.model,
            "max_tokens": 1024,
            "system": (
                f"You are executing role '{request.role_id}' operation '{request.operation}'. "
                "Return strict JSON only."
            ),
            "messages": [{"role": "user", "content": json.dumps(request.payload, sort_keys=True)}],
        }
        raw = self._transport(
            self.endpoint,
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            body,
            self.timeout_seconds,
        )
        content = str(raw["content"][0]["text"])
        usage = raw.get("usage", {})
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        cost_micros, verified = self._compute_verified_cost(request.model, in_tok, out_tok)
        return {
            "output": _extract_json_output(content),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "actual_cost_micros": cost_micros,
            "pricing_verified": verified,
        }


class GeminiProviderAdapter(_BaseHttpProviderAdapter):
    """Provider-neutral Google Gemini GenerateContent adapter (stdlib HTTP, fail closed)."""

    provider_name = "gemini"
    env_var = "GEMINI_API_KEY"
    base_url = "https://generativelanguage.googleapis.com/v1beta/models"

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        api_key = self._require_api_key()
        url = f"{self.base_url}/{request.model}:generateContent"
        body = {
            "generationConfig": {"responseMimeType": "application/json"},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "role": request.role_id,
                                    "operation": request.operation,
                                    "payload": request.payload,
                                },
                                sort_keys=True,
                            )
                        }
                    ],
                }
            ],
        }
        raw = self._transport(
            url,
            {"x-goog-api-key": api_key},
            body,
            self.timeout_seconds,
        )
        content = str(raw["candidates"][0]["content"]["parts"][0]["text"])
        usage = raw.get("usageMetadata", {})
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        cost_micros, verified = self._compute_verified_cost(request.model, in_tok, out_tok)
        return {
            "output": _extract_json_output(content),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "actual_cost_micros": cost_micros,
            "pricing_verified": verified,
        }


class OpenRouterFreeAdapter(_BaseHttpProviderAdapter):
    """Strict $0.00 OpenRouter free-only adapter (refuses any non-`:free` model)."""

    provider_name = "openrouter_free"
    env_var = "OPENROUTER_API_KEY"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        if not request.model.endswith(":free"):
            raise SpendViolationError(
                f"OpenRouterFreeAdapter strictly requires ':free' suffix (got '{request.model}')"
            )
        api_key = self._require_api_key()
        body = {
            "model": request.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"You are executing role '{request.role_id}' operation "
                        f"'{request.operation}'. Return strict JSON only."
                    ),
                },
                {"role": "user", "content": json.dumps(request.payload, sort_keys=True)},
            ],
        }
        raw = self._transport(
            self.endpoint,
            {"Authorization": f"Bearer {api_key}"},
            body,
            self.timeout_seconds,
        )
        reported_cost = raw.get("usage", {}).get("cost", 0)
        if reported_cost not in (0, 0.0, None):
            raise SpendViolationError(
                f"OpenRouter free route reported non-zero cost ({reported_cost}); failing closed"
            )
        content = str(raw["choices"][0]["message"]["content"])
        usage = raw.get("usage", {})
        return {
            "output": _extract_json_output(content),
            "input_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("completion_tokens", 0)),
            "actual_cost_micros": 0,
            "pricing_verified": True,
        }
