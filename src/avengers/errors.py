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
