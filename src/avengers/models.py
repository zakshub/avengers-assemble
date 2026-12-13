"""Core domain models, enums, and deterministic serialization helpers."""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


def utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Return canonical ISO-8601 UTC timestamp with Z suffix."""
    return utc_now().isoformat().replace("+00:00", "Z")


def parse_iso_utc(raw: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into an aware UTC datetime."""
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def new_id(prefix: str) -> str:
    """Generate a prefixed collision-resistant identifier."""
    return f"{prefix}_{secrets.token_hex(10)}"


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and audit storage."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    """Return lowercase hex SHA-256 digest for UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_canonical(data: Any) -> str:
    """Return SHA-256 digest of canonical JSON representation."""
    return sha256_text(canonical_json(data))


def require_strict_int(value: Any, name: str) -> int:
    """Enforce exact integer arithmetic (rejects bool and float)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an exact int (got {type(value).__name__})")
    return value


class ExecutionState(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"


class WorkspaceMode(StrEnum):
    CONTROLLED = "controlled"
    LIVE = "live"


class ActorType(StrEnum):
    HUMAN_OWNER = "human_owner"
    ORCHESTRATOR = "orchestrator"
    AGENT = "agent"
    SYSTEM = "system"


class ExecutionMode(StrEnum):
    MANUAL = "manual"
    DETERMINISTIC_LOCAL = "deterministic_local"
    FIXTURE_REPLAY = "fixture_replay"
    LIVE_PROVIDER = "live_provider"


class TaskState(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    REVIEW = "review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    FAILED = "failed"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    REVOKED = "revoked"


class AuditVisibility(StrEnum):
    INTERNAL = "internal"
    WORKSPACE_SAFE = "workspace_safe"


class RightsStatus(StrEnum):
    VERIFIED_PUBLIC = "verified_public"
    LICENSED = "licensed"
    METADATA_ONLY = "metadata_only"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class EvidenceReviewStatus(StrEnum):
    DRAFT = "draft"
    VERIFIED = "verified"
    PROMOTED = "promoted"
    CONTRADICTED = "contradicted"
    SUPERSEDED = "superseded"
    RETIRED = "retired"


MARVEL_CANON_CLASSES: frozenset[str] = frozenset(
    {
        "official_announcement",
        "released_mcu",
        "comics_canon",
        "adaptation",
        "theory",
        "rumour",
        "unverified_leak",
    }
)

GENERIC_EVIDENCE_CLASSES: frozenset[str] = frozenset(
    {
        "primary_source",
        "official_release",
        "secondary_analysis",
        "market_observation",
        "hypothesis",
        "unverified_claim",
    }
)


@dataclass(frozen=True)
class Actor:
    actor_type: ActorType
    actor_id: str
    role_id: str | None = None
    owner_session_token: str | None = None


@dataclass(frozen=True)
class Workspace:
    id: str
    slug: str
    name: str
    domain_profile: str
    workspace_mode: WorkspaceMode
    execution_state: ExecutionState
    owner_id: str
    created_at: str
    stop_reason: str | None = None


@dataclass(frozen=True)
class AgentContract:
    id: str
    role_id: str
    version: int
    purpose: str
    human_owner: str
    allowed_task_types: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    read_scopes: tuple[str, ...]
    write_scopes: tuple[str, ...]
    paid_spend_ceiling_micros: int = 0
    max_attempts: int = 2
    max_revisions: int = 2
    active: bool = True
    created_at: str = field(default_factory=utc_now_iso)


@dataclass(frozen=True)
class ApprovalRecord:
    id: str
    workspace_id: str
    action_class: str
    tier: int
    scope: dict[str, Any]
    approver_type: str
    approver_id: str
    decision: ApprovalDecision
    rationale: str
    expires_at: str
    created_at: str
    rollback_plan: str | None = None
    revoked_at: str | None = None


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    tier: int
    code: str
    reason: str


@dataclass(frozen=True)
class LedgerPostingInput:
    account_code: str
    amount_credits: int


@dataclass(frozen=True)
class ChainVerificationResult:
    valid: bool
    event_count: int
    broken_seq: int | None
    reason: str
