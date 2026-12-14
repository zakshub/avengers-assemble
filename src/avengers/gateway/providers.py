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
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from avengers.audit.logger import redact_secrets
from avengers.errors import (
    ProviderAuthError,
    ProviderError,
    ProviderMalformedResponseError,
    ProviderNetworkError,
    ProviderQuotaExhaustedError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    SpendViolationError,
    ValidationError,
)
from avengers.gateway.gemini import (
    PAID_ONLY_GEMINI_MODELS,
    ROLE_SYSTEM_INSTRUCTIONS,
    validate_gemini_model_for_tier,
)
from avengers.gateway.router import ModelRequest
from avengers.models import ExecutionMode, require_strict_int

HttpTransport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


class _SecretValue:
    """Wrapper whose repr/str is always redacted so tracebacks never expose secrets."""

    __slots__ = ("_raw",)

    def __init__(self, raw: str) -> None:
        self._raw = raw

    def reveal(self) -> str:
        return self._raw

    def __repr__(self) -> str:
        return "'[REDACTED]'"

    def __str__(self) -> str:
        return "[REDACTED]"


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


def _classify_gemini_http_error(exc: urllib.error.HTTPError, model: str) -> ProviderError:
    """Translate a Gemini HTTP error into a typed, secret-redacted ProviderError."""
    status_code = int(exc.code)
    raw_body = ""
    try:
        raw_body = exc.read().decode("utf-8", errors="replace")
    except Exception:
        raw_body = str(exc.reason)

    api_status = ""
    api_message = raw_body[:400].strip()
    try:
        err_json = json.loads(raw_body)
        if isinstance(err_json, list) and err_json and isinstance(err_json[0], dict):
            err_json = err_json[0]
        if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
            err_obj = err_json["error"]
            api_status = str(err_obj.get("status", ""))
            api_message = str(err_obj.get("message", api_message))
    except Exception:
        pass

    safe_msg = str(redact_secrets(api_message))
    lower_msg = safe_msg.lower()

    if (
        status_code in {401, 403}
        or "api key" in lower_msg
        or "api_key_invalid" in lower_msg
        or api_status == "PERMISSION_DENIED"
        or api_status == "UNAUTHENTICATED"
    ):
        return ProviderAuthError(
            f"Gemini API authentication/permission failed (HTTP {status_code}): {safe_msg}",
            provider="gemini",
            http_status=status_code,
        )

    if status_code == 429 or api_status == "RESOURCE_EXHAUSTED":
        quota_markers = (
            "exceeded your current quota",
            "quota exceeded",
            "free_tier",
            "limit: 0",
            "perday",
            "daily",
            "billing",
        )
        if any(marker in lower_msg for marker in quota_markers):
            return ProviderQuotaExhaustedError(
                f"Gemini API free-tier/project quota exhausted for model '{model}' "
                f"(HTTP {status_code}). Execution halted; owner approval is required "
                f"before retrying or enabling billing. Detail: {safe_msg}",
                provider="gemini",
                http_status=status_code,
            )
        return ProviderRateLimitError(
            f"Gemini API rate limit exceeded for model '{model}' (HTTP {status_code}): {safe_msg}",
            provider="gemini",
            http_status=status_code,
        )

    if status_code == 404 or api_status == "NOT_FOUND":
        return ProviderUnavailableError(
            f"Gemini model '{model}' was not found or is unavailable (HTTP 404): {safe_msg}",
            provider="gemini",
            http_status=status_code,
            retryable=False,
        )

    if status_code in {500, 502, 503, 504} or api_status in {"UNAVAILABLE", "DEADLINE_EXCEEDED"}:
        return ProviderUnavailableError(
            f"Gemini API temporarily unavailable for model '{model}' "
            f"(HTTP {status_code}): {safe_msg}",
            provider="gemini",
            http_status=status_code,
            retryable=True,
        )

    return ProviderError(
        f"Gemini API rejected request for model '{model}' (HTTP {status_code}): {safe_msg}",
        provider="gemini",
        failure_class=f"http_{status_code}",
        http_status=status_code,
        retryable=False,
    )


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
    """Official Google Gemini adapter (stdlib HTTP, strict fail-closed, Gemini host only)."""

    provider_name = "gemini"
    env_var = "GEMINI_API_KEY"
    base_url = "https://generativelanguage.googleapis.com/v1beta/models"
    bearer_url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

    def __init__(
        self,
        *,
        pricing_by_model: dict[str, TokenPriceMicrosPerMillion] | None = None,
        timeout_seconds: float = 60.0,
        http_transport: HttpTransport | None = None,
        billing_tier: str = "free_tier",
        thinking_level: str | None = "low",
        max_output_tokens: int = 8192,
        auth_mode: str = "auto",
        max_transient_retries: int | None = None,
        retry_backoff_seconds: float = 1.5,
    ) -> None:
        super().__init__(
            pricing_by_model=pricing_by_model,
            timeout_seconds=timeout_seconds,
            http_transport=http_transport,
        )
        self._custom_transport = http_transport is not None
        self.billing_tier = billing_tier
        self.thinking_level = thinking_level
        self.max_output_tokens = int(max_output_tokens)
        self.auth_mode = auth_mode.strip().lower()
        if self.auth_mode not in {"auto", "api_key", "bearer"}:
            raise ValidationError("Gemini auth_mode must be 'auto', 'api_key', or 'bearer'")
        self._prefer_bearer = self.auth_mode == "bearer"
        self.max_transient_retries = (
            0
            if (max_transient_retries is None and self._custom_transport)
            else int(3 if max_transient_retries is None else max_transient_retries)
        )
        self.retry_backoff_seconds = float(retry_backoff_seconds)

    def _require_gemini_api_key(self) -> _SecretValue:
        val = os.environ.get(self.env_var, "").strip()
        if not val:
            raise ProviderAuthError(
                f"Provider 'gemini' credential env var '{self.env_var}' is not configured; "
                "refusing silent mock substitution.",
                provider="gemini",
                http_status=None,
            )
        return _SecretValue(val)

    def _call_transport_classified(
        self,
        *,
        url: str,
        auth_header_name: str,
        auth_prefix: str,
        secret: _SecretValue,
        body: dict[str, Any],
        model: str,
    ) -> dict[str, Any]:
        attempt = 0
        while True:
            try:
                return self._transport(
                    url,
                    {auth_header_name: f"{auth_prefix}{secret.reveal()}"},
                    body,
                    self.timeout_seconds,
                )
            except ProviderError as exc:
                if (
                    isinstance(exc, ProviderUnavailableError)
                    and exc.retryable
                    and attempt < self.max_transient_retries
                ):
                    time.sleep(self.retry_backoff_seconds * (2**attempt))
                    attempt += 1
                    continue
                raise
            except urllib.error.HTTPError as exc:
                classified = _classify_gemini_http_error(exc, model)
                if (
                    isinstance(classified, ProviderUnavailableError)
                    and classified.retryable
                    and attempt < self.max_transient_retries
                ):
                    time.sleep(self.retry_backoff_seconds * (2**attempt))
                    attempt += 1
                    continue
                raise classified from exc
            except TimeoutError as exc:
                raise ProviderTimeoutError(
                    f"Gemini API request for model '{model}' timed out after "
                    f"{self.timeout_seconds:.1f}s",
                    provider="gemini",
                ) from exc
            except urllib.error.URLError as exc:
                if isinstance(exc.reason, TimeoutError):
                    raise ProviderTimeoutError(
                        f"Gemini API request for model '{model}' timed out after "
                        f"{self.timeout_seconds:.1f}s",
                        provider="gemini",
                    ) from exc
                safe_reason = redact_secrets(str(exc.reason))
                raise ProviderNetworkError(
                    f"Gemini API network failure for model '{model}': {safe_reason}",
                    provider="gemini",
                ) from exc
            except json.JSONDecodeError as exc:
                raise ProviderMalformedResponseError(
                    f"Gemini API returned invalid JSON envelope: {exc}",
                    provider="gemini",
                ) from exc
            except ValidationError as exc:
                raise ProviderMalformedResponseError(
                    f"Gemini API returned unexpected payload structure: {redact_secrets(str(exc))}",
                    provider="gemini",
                ) from exc

    def _finalize_result(
        self,
        *,
        request: ModelRequest,
        parsed_output: dict[str, Any],
        in_tok: int,
        out_tok: int,
        thoughts_tok: int,
        total_tok: int,
        model_version: str,
        response_id: str | None,
    ) -> dict[str, Any]:
        if request.model in self.pricing_by_model:
            # Thinking tokens are billed as output tokens on paid Gemini tiers
            cost_micros, verified = self._compute_verified_cost(
                request.model, in_tok, out_tok + thoughts_tok
            )
            effective_tier = "paid_tier" if cost_micros > 0 else self.billing_tier
        elif self.billing_tier == "free_tier":
            cost_micros, verified = 0, True
            effective_tier = "free_tier"
        else:
            cost_micros, verified = 0, False
            effective_tier = self.billing_tier

        return {
            "output": parsed_output,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "thoughts_tokens": thoughts_tok,
            "total_tokens": total_tok,
            "actual_cost_micros": cost_micros,
            "pricing_verified": verified,
            "model_version": model_version,
            "billing_tier": effective_tier,
            "response_id": response_id,
        }

    def _invoke_native_generate_content(
        self,
        *,
        request: ModelRequest,
        secret: _SecretValue,
        system_text: str,
        user_json_text: str,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{request.model}:generateContent"
        generation_config: dict[str, Any] = {
            "responseMimeType": "application/json",
            "maxOutputTokens": self.max_output_tokens,
        }
        if self.thinking_level:
            generation_config["thinkingConfig"] = {
                "thinkingLevel": self.thinking_level,
                "includeThoughts": False,
            }
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_text}]},
            "generationConfig": generation_config,
            "contents": [{"role": "user", "parts": [{"text": user_json_text}]}],
        }
        raw = self._call_transport_classified(
            url=url,
            auth_header_name="x-goog-api-key",
            auth_prefix="",
            secret=secret,
            body=body,
            model=request.model,
        )
        if not isinstance(raw, dict):
            raise ProviderMalformedResponseError(
                "Gemini API response must be a JSON object", provider="gemini"
            )

        prompt_feedback = raw.get("promptFeedback")
        if isinstance(prompt_feedback, dict) and prompt_feedback.get("blockReason"):
            raise ProviderMalformedResponseError(
                f"Gemini API blocked prompt (blockReason={prompt_feedback['blockReason']})",
                provider="gemini",
            )

        candidates = raw.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ProviderMalformedResponseError(
                "Gemini API returned zero candidates", provider="gemini"
            )
        first_cand = candidates[0]
        if not isinstance(first_cand, dict):
            raise ProviderMalformedResponseError(
                "Gemini API candidate entry is malformed", provider="gemini"
            )
        finish_reason = str(first_cand.get("finishReason", "STOP"))
        if finish_reason not in {"STOP", ""}:
            raise ProviderMalformedResponseError(
                f"Gemini API generation terminated abnormally (finishReason={finish_reason})",
                provider="gemini",
            )

        content_obj = first_cand.get("content")
        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
        if not isinstance(parts, list) or not parts:
            raise ProviderMalformedResponseError(
                "Gemini API candidate returned empty content parts", provider="gemini"
            )
        text_chunks = [
            str(part["text"])
            for part in parts
            if isinstance(part, dict) and "text" in part and not part.get("thought")
        ]
        if not text_chunks:
            raise ProviderMalformedResponseError(
                "Gemini API candidate returned no non-thought text content", provider="gemini"
            )
        try:
            parsed_output = _extract_json_output("\n".join(text_chunks))
        except ValidationError as exc:
            raise ProviderMalformedResponseError(
                f"Gemini model '{request.model}' returned malformed JSON output: {exc}",
                provider="gemini",
            ) from exc

        raw_usage = raw.get("usageMetadata")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        thoughts_tok = int(usage.get("thoughtsTokenCount", 0))
        total_tok = int(usage.get("totalTokenCount", in_tok + out_tok + thoughts_tok))
        model_version = str(raw.get("modelVersion") or request.model)
        response_id = str(raw["responseId"]) if raw.get("responseId") else None
        return self._finalize_result(
            request=request,
            parsed_output=parsed_output,
            in_tok=in_tok,
            out_tok=out_tok,
            thoughts_tok=thoughts_tok,
            total_tok=total_tok,
            model_version=model_version,
            response_id=response_id,
        )

    def _invoke_google_bearer_endpoint(
        self,
        *,
        request: ModelRequest,
        secret: _SecretValue,
        system_text: str,
        user_json_text: str,
    ) -> dict[str, Any]:
        """Call Google's official Bearer endpoint strictly on generativelanguage.googleapis.com."""
        body: dict[str, Any] = {
            "model": request.model,
            "response_format": {"type": "json_object"},
            "max_tokens": self.max_output_tokens,
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_json_text},
            ],
        }
        if self.thinking_level and (
            request.model.startswith("gemini-4-") or "flash-lite" in request.model
        ):
            body["reasoning_effort"] = self.thinking_level
        raw = self._call_transport_classified(
            url=self.bearer_url,
            auth_header_name="Authorization",
            auth_prefix="Bearer ",
            secret=secret,
            body=body,
            model=request.model,
        )
        if not isinstance(raw, dict):
            raise ProviderMalformedResponseError(
                "Gemini API response must be a JSON object", provider="gemini"
            )
        choices = raw.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderMalformedResponseError(
                "Gemini API returned zero choices", provider="gemini"
            )
        first = choices[0]
        finish_reason = str(first.get("finish_reason") or "stop").lower()
        if finish_reason not in {"stop", ""}:
            raise ProviderMalformedResponseError(
                f"Gemini API generation terminated abnormally (finish_reason={finish_reason})",
                provider="gemini",
            )
        msg = first.get("message")
        content_text = str(msg.get("content", "")) if isinstance(msg, dict) else ""
        if not content_text.strip():
            raise ProviderMalformedResponseError(
                "Gemini API returned empty message content", provider="gemini"
            )
        try:
            parsed_output = _extract_json_output(content_text)
        except ValidationError as exc:
            raise ProviderMalformedResponseError(
                f"Gemini model '{request.model}' returned malformed JSON output: {exc}",
                provider="gemini",
            ) from exc

        raw_usage = raw.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        total_tok = int(usage.get("total_tokens", in_tok + out_tok))
        raw_details = usage.get("completion_tokens_details")
        details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}
        thoughts_tok = int(details.get("reasoning_tokens", 0))
        if thoughts_tok == 0 and total_tok > in_tok + out_tok:
            thoughts_tok = total_tok - in_tok - out_tok
        model_version = str(raw.get("model") or request.model)
        response_id = str(raw["id"]) if raw.get("id") else None
        return self._finalize_result(
            request=request,
            parsed_output=parsed_output,
            in_tok=in_tok,
            out_tok=out_tok,
            thoughts_tok=thoughts_tok,
            total_tok=total_tok,
            model_version=model_version,
            response_id=response_id,
        )

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        secret = self._require_gemini_api_key()
        validate_gemini_model_for_tier(request.model, billing_tier=self.billing_tier)

        if self.billing_tier == "free_tier" and request.model in PAID_ONLY_GEMINI_MODELS:
            raise SpendViolationError(
                f"Gemini model '{request.model}' requires paid billing and is blocked on free_tier."
            )

        system_text = request.system_instruction or ROLE_SYSTEM_INSTRUCTIONS.get(
            request.role_id,
            (
                f"You are executing role '{request.role_id}' operation '{request.operation}'. "
                "Return strict JSON only."
            ),
        )
        user_json_text = json.dumps(
            {
                "role_id": request.role_id,
                "operation": request.operation,
                "payload": request.payload,
            },
            sort_keys=True,
        )

        if self._prefer_bearer:
            return self._invoke_google_bearer_endpoint(
                request=request,
                secret=secret,
                system_text=system_text,
                user_json_text=user_json_text,
            )

        try:
            return self._invoke_native_generate_content(
                request=request,
                secret=secret,
                system_text=system_text,
                user_json_text=user_json_text,
            )
        except ProviderAuthError:
            # In proxy-swapped Bearer environments, retry strictly on Google's Gemini host.
            if self.auth_mode != "auto" or self._custom_transport:
                raise
            result = self._invoke_google_bearer_endpoint(
                request=request,
                secret=secret,
                system_text=system_text,
                user_json_text=user_json_text,
            )
            self._prefer_bearer = True
            return result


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
