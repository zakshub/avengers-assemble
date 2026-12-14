"""Typed exception hierarchy for Avengers Assemble."""

from __future__ import annotations


class AvengersError(Exception):
    """Base error for all domain, governance, and storage failures."""


class ValidationError(AvengersError):
    """Raised when input, schema, or contract validation fails."""


class NotFoundError(AvengersError):
    """Raised when a requested entity does not exist in the scoped workspace."""


class WorkspaceIsolationError(AvengersError):
    """Raised when an operation crosses workspace boundaries."""


class AuthorizationError(AvengersError):
    """Raised when actor authentication or owner session validation fails."""


class PolicyDeniedError(AvengersError):
    """Raised when the external PolicyEngine denies an action."""

    def __init__(self, message: str, *, action: str, code: str = "policy_denied") -> None:
        super().__init__(message)
        self.action = action
        self.code = code


class EmergencyStopActiveError(PolicyDeniedError):
    """Raised when an action is blocked because the workspace is paused or stopped."""

    def __init__(self, message: str, *, action: str) -> None:
        super().__init__(message, action=action, code="emergency_stop_active")


class SpendViolationError(PolicyDeniedError):
    """Raised when an action violates the $0.00 default or approved actual spend ceiling."""

    def __init__(self, message: str, *, action: str = "model.live_paid_call") -> None:
        super().__init__(message, action=action, code="spend_violation")


class InvalidStateTransitionError(AvengersError):
    """Raised when a task state transition violates the task lifecycle state machine."""


class ConcurrencyConflictError(AvengersError):
    """Raised when optimistic locking detects a stale version update."""


class IdempotencyConflictError(AvengersError):
    """Raised when an idempotency key is reused with a different request payload."""


class UnbalancedLedgerError(AvengersError):
    """Raised when double-entry virtual credit postings do not sum to zero."""


class InsufficientCreditsError(AvengersError):
    """Raised when a virtual budget or escrow account lacks sufficient credits."""


class SyntheticDataBoundaryError(AvengersError):
    """Raised when synthetic fixture data is submitted to a live workspace."""


class ExecutionTimeoutError(AvengersError):
    """Raised when a task execution exceeds its declared timeout."""


class ProviderError(AvengersError):
    """Base error for external model provider failures (always visible & traceable)."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        failure_class: str = "provider_error",
        http_status: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.failure_class = failure_class
        self.http_status = http_status
        self.retryable = retryable


class ProviderAuthError(ProviderError):
    """Raised when provider API key is missing, invalid, or lacks permission."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        http_status: int | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="auth_error",
            http_status=http_status,
            retryable=False,
        )


class ProviderRateLimitError(ProviderError):
    """Raised when transient provider rate limits (RPM/TPM) are exceeded."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        http_status: int | None = 429,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="rate_limited",
            http_status=http_status,
            retryable=True,
        )


class ProviderQuotaExhaustedError(ProviderError):
    """Raised when free-tier or project quota is exhausted; execution must stop for approval."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        http_status: int | None = 429,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="quota_exhausted",
            http_status=http_status,
            retryable=False,
        )


class ProviderUnavailableError(ProviderError):
    """Raised when a model is unavailable, deprecated/not found, or temporarily overloaded."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        http_status: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="model_unavailable",
            http_status=http_status,
            retryable=retryable,
        )


class ProviderNetworkError(ProviderError):
    """Raised when a network/DNS/TLS error prevents reaching the provider API."""

    def __init__(self, message: str, *, provider: str = "gemini") -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="network_error",
            http_status=None,
            retryable=True,
        )


class ProviderTimeoutError(ExecutionTimeoutError, ProviderError):
    """Raised when a provider HTTP request times out."""

    def __init__(self, message: str, *, provider: str = "gemini") -> None:
        ProviderError.__init__(
            self,
            message,
            provider=provider,
            failure_class="timeout",
            http_status=None,
            retryable=True,
        )


class ProviderMalformedResponseError(ProviderError):
    """Raised when a provider returns blocked, empty, truncated, or malformed output."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "gemini",
        http_status: int | None = 200,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            failure_class="malformed_response",
            http_status=http_status,
            retryable=False,
        )
