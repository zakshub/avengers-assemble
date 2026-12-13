"""Human owner authentication, workspace governance, approvals, and emergency kill switch."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.errors import (
    AuthorizationError,
    NotFoundError,
    PolicyDeniedError,
    ValidationError,
)
from avengers.models import (
    Actor,
    ActorType,
    ApprovalDecision,
    ApprovalRecord,
    AuditVisibility,
    ExecutionState,
    Workspace,
    WorkspaceMode,
    canonical_json,
    new_id,
    parse_iso_utc,
    utc_now,
    utc_now_iso,
)
from avengers.storage.database import Database


class OwnerSessionManager:
    """In-memory HMAC-SHA256 owner session token issuer (never exposed to agent subprocesses)."""

    def __init__(self, owner_id: str = "zakshub") -> None:
        self.owner_id = owner_id
        self._secret_key = secrets.token_bytes(32)

    def issue_token(self, ttl_seconds: int = 3600) -> str:
        """Issue a signed ephemeral session token for the human owner."""
        if ttl_seconds <= 0:
            raise ValidationError("ttl_seconds must be positive")
        expires_at = (utc_now() + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z")
        nonce = secrets.token_hex(8)
        payload = f"{self.owner_id}|{expires_at}|{nonce}"
        sig = hmac.new(self._secret_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}|{sig}"

    def verify_token(self, token: str | None, expected_owner_id: str | None = None) -> bool:
        if not token or "|" not in token:
            return False
        parts = token.split("|")
        if len(parts) != 4:
            return False
        owner_id, expires_at, nonce, provided_sig = parts
        if expected_owner_id is not None and owner_id != expected_owner_id:
            return False
        if owner_id != self.owner_id:
            return False
        payload = f"{owner_id}|{expires_at}|{nonce}"
        expected_sig = hmac.new(
            self._secret_key, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(provided_sig, expected_sig):
            return False
        try:
            exp = parse_iso_utc(expires_at)
        except ValueError:
            return False
        return exp > utc_now()

    def make_owner_actor(self, ttl_seconds: int = 3600) -> Actor:
        """Convenience helper returning an authenticated human owner Actor."""
        return Actor(
            actor_type=ActorType.HUMAN_OWNER,
            actor_id=self.owner_id,
            role_id="human_owner",
            owner_session_token=self.issue_token(ttl_seconds=ttl_seconds),
        )


class ControlPlane:
    """Authoritative owner surface for workspaces, approvals, and emergency pause/stop."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        session_manager: OwnerSessionManager,
    ) -> None:
        self.db = db
        self.audit = audit
        self.sessions = session_manager

    def require_owner(self, actor: Actor, *, action: str, workspace_id: str | None = None) -> None:
        """Fail closed unless actor is the authenticated human owner."""
        if actor.actor_type != ActorType.HUMAN_OWNER:
            self.audit.record(
                event_type="security.violation",
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                workspace_id=workspace_id,
                payload={"action": action, "reason": "owner_only_action_attempted_by_non_owner"},
            )
            raise PolicyDeniedError(
                f"Action '{action}' is restricted to human_owner; denied for {actor.actor_type}",
                action=action,
                code="owner_only_hard_deny",
            )
        if not self.sessions.verify_token(
            actor.owner_session_token, expected_owner_id=actor.actor_id
        ):
            self.audit.record(
                event_type="security.access.denied",
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                workspace_id=workspace_id,
                payload={"action": action, "reason": "invalid_or_expired_owner_session"},
            )
            raise AuthorizationError(f"Invalid or expired owner session token for '{action}'")

    def create_workspace(
        self,
        *,
        actor: Actor,
        slug: str,
        name: str,
        domain_profile: str = "generic_business",
        workspace_mode: WorkspaceMode = WorkspaceMode.CONTROLLED,
    ) -> Workspace:
        self.require_owner(actor, action="workspace.create")
        if not slug.strip() or not name.strip():
            raise ValidationError("Workspace slug and name must be non-empty")
        ws_id = new_id("ws")
        created_at = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (
                    id, slug, name, domain_profile, workspace_mode,
                    execution_state, owner_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ws_id,
                    slug.strip().lower(),
                    name.strip(),
                    domain_profile.strip(),
                    str(workspace_mode),
                    str(ExecutionState.ACTIVE),
                    actor.actor_id,
                    created_at,
                ),
            )
        self.audit.record(
            event_type="workspace.created",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=ws_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "slug": slug.strip().lower(),
                "domain_profile": domain_profile.strip(),
                "workspace_mode": str(workspace_mode),
            },
        )
        return self.get_workspace(ws_id)

    def get_workspace(self, workspace_id: str) -> Workspace:
        row = self.db.connection.execute(
            "SELECT * FROM workspaces WHERE id = ?;", (workspace_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Workspace '{workspace_id}' not found")
        return Workspace(
            id=str(row["id"]),
            slug=str(row["slug"]),
            name=str(row["name"]),
            domain_profile=str(row["domain_profile"]),
            workspace_mode=WorkspaceMode(str(row["workspace_mode"])),
            execution_state=ExecutionState(str(row["execution_state"])),
            owner_id=str(row["owner_id"]),
            created_at=str(row["created_at"]),
            stop_reason=row["stop_reason"],
        )

    def list_workspaces(self) -> list[Workspace]:
        rows = self.db.connection.execute(
            "SELECT * FROM workspaces ORDER BY created_at ASC;"
        ).fetchall()
        return [
            Workspace(
                id=str(r["id"]),
                slug=str(r["slug"]),
                name=str(r["name"]),
                domain_profile=str(r["domain_profile"]),
                workspace_mode=WorkspaceMode(str(r["workspace_mode"])),
                execution_state=ExecutionState(str(r["execution_state"])),
                owner_id=str(r["owner_id"]),
                created_at=str(r["created_at"]),
                stop_reason=r["stop_reason"],
            )
            for r in rows
        ]

    def pause_workspace(self, *, actor: Actor, workspace_id: str, reason: str) -> Workspace:
        self.require_owner(actor, action="workspace.pause", workspace_id=workspace_id)
        if not reason.strip():
            raise ValidationError("Pause reason must be non-empty")
        _ = self.get_workspace(workspace_id)
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE workspaces SET execution_state = ?, stop_reason = ? WHERE id = ?;",
                (str(ExecutionState.PAUSED), reason.strip(), workspace_id),
            )
        self.audit.record(
            event_type="control.workspace_paused",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"reason": reason.strip()},
        )
        return self.get_workspace(workspace_id)

    def stop_workspace(self, *, actor: Actor, workspace_id: str, reason: str) -> Workspace:
        """Owner emergency kill switch — agents can never block or delay this action."""
        self.require_owner(actor, action="workspace.stop", workspace_id=workspace_id)
        if not reason.strip():
            raise ValidationError("Emergency stop reason must be non-empty")
        _ = self.get_workspace(workspace_id)
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE workspaces SET execution_state = ?, stop_reason = ? WHERE id = ?;",
                (str(ExecutionState.STOPPED), reason.strip(), workspace_id),
            )
        self.audit.record(
            event_type="control.emergency_stop",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"reason": reason.strip()},
        )
        return self.get_workspace(workspace_id)

    def resume_workspace(self, *, actor: Actor, workspace_id: str, rationale: str) -> Workspace:
        self.require_owner(actor, action="workspace.resume", workspace_id=workspace_id)
        if not rationale.strip():
            raise ValidationError("Resume rationale must be non-empty")
        _ = self.get_workspace(workspace_id)
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE workspaces SET execution_state = ?, stop_reason = NULL WHERE id = ?;",
                (str(ExecutionState.ACTIVE), workspace_id),
            )
        self.audit.record(
            event_type="control.workspace_resumed",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"rationale": rationale.strip()},
        )
        return self.get_workspace(workspace_id)

    def create_approval(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        action_class: str,
        tier: int,
        scope: dict[str, Any],
        rationale: str,
        decision: ApprovalDecision = ApprovalDecision.APPROVED,
        ttl_seconds: int = 3600,
        expires_at: str | None = None,
        rollback_plan: str | None = None,
    ) -> ApprovalRecord:
        self.require_owner(actor, action="approval.create", workspace_id=workspace_id)
        _ = self.get_workspace(workspace_id)
        if tier < 0 or tier > 3:
            raise ValidationError("Approval tier must be between 0 and 3")
        if (
            tier == 3
            and decision == ApprovalDecision.APPROVED
            and not (rollback_plan or "").strip()
        ):
            raise ValidationError("Tier 3 approvals require a documented rollback_plan")
        if not rationale.strip():
            raise ValidationError("Approval rationale must be non-empty")

        appr_id = new_id("appr")
        created_at = utc_now_iso()
        resolved_expires = (
            expires_at
            if expires_at is not None
            else (utc_now() + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z")
        )
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO approval_records (
                    id, workspace_id, action_class, tier, scope_json,
                    approver_type, approver_id, decision, rationale,
                    rollback_plan, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, 'human_owner', ?, ?, ?, ?, ?, ?);
                """,
                (
                    appr_id,
                    workspace_id,
                    action_class,
                    tier,
                    canonical_json(scope),
                    actor.actor_id,
                    str(decision),
                    rationale.strip(),
                    rollback_plan.strip() if rollback_plan else None,
                    resolved_expires,
                    created_at,
                ),
            )
        self.audit.record(
            event_type="approval.recorded",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            approval_id=appr_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "action_class": action_class,
                "tier": tier,
                "decision": str(decision),
                "expires_at": resolved_expires,
            },
        )
        return self.get_approval(appr_id)

    def revoke_approval(self, *, actor: Actor, approval_id: str, reason: str) -> ApprovalRecord:
        existing = self.get_approval(approval_id)
        self.require_owner(actor, action="approval.revoke", workspace_id=existing.workspace_id)
        revoked_at = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE approval_records SET decision = ?, revoked_at = ? WHERE id = ?;",
                (str(ApprovalDecision.REVOKED), revoked_at, approval_id),
            )
        self.audit.record(
            event_type="approval.revoked",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=existing.workspace_id,
            approval_id=approval_id,
            payload={"reason": reason},
        )
        return self.get_approval(approval_id)

    def get_approval(self, approval_id: str) -> ApprovalRecord:
        row = self.db.connection.execute(
            "SELECT * FROM approval_records WHERE id = ?;", (approval_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"ApprovalRecord '{approval_id}' not found")
        return ApprovalRecord(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            action_class=str(row["action_class"]),
            tier=int(row["tier"]),
            scope=json.loads(str(row["scope_json"])),
            approver_type=str(row["approver_type"]),
            approver_id=str(row["approver_id"]),
            decision=ApprovalDecision(str(row["decision"])),
            rationale=str(row["rationale"]),
            expires_at=str(row["expires_at"]),
            created_at=str(row["created_at"]),
            rollback_plan=row["rollback_plan"],
            revoked_at=row["revoked_at"],
        )
