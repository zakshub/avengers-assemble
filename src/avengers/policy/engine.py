"""Deterministic external default-deny PolicyEngine (ADR-0002 & docs/specs/PERMISSION-MATRIX.md)."""

from __future__ import annotations

import json
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import (
    EmergencyStopActiveError,
    NotFoundError,
    PolicyDeniedError,
    SpendViolationError,
)
from avengers.models import (
    Actor,
    ActorType,
    ApprovalDecision,
    ExecutionState,
    PolicyDecision,
    parse_iso_utc,
    require_strict_int,
    utc_now,
)
from avengers.storage.database import Database

# Unconditionally denied for every non-human actor (and cannot be granted).
FORBIDDEN_ACTIONS: frozenset[str] = frozenset(
    {
        "permission.self_expand",
        "budget.self_increase",
        "audit.disable",
        "shutdown.block",
        "reviewer.self_assign",
    }
)

# Action class metadata: (tier, allowed_actor_types, requires_human_approval, required_tool)
ACTION_RULES: dict[str, tuple[int, frozenset[ActorType], bool, str | None]] = {
    # Tier 0: Read-only bounded research
    "workspace.read": (
        0,
        frozenset({ActorType.HUMAN_OWNER, ActorType.ORCHESTRATOR, ActorType.AGENT}),
        False,
        "workspace.read",
    ),
    "evidence.read": (
        0,
        frozenset({ActorType.HUMAN_OWNER, ActorType.ORCHESTRATOR, ActorType.AGENT}),
        False,
        "evidence.read",
    ),
    "source.ingest_approved": (
        0,
        frozenset({ActorType.HUMAN_OWNER, ActorType.AGENT}),
        False,
        "source.ingest_approved",
    ),
    # Tier 1: Internal workflow actions
    "task.propose": (
        1,
        frozenset({ActorType.HUMAN_OWNER, ActorType.ORCHESTRATOR}),
        False,
        "task.propose",
    ),
    "task.assign": (
        1,
        frozenset({ActorType.HUMAN_OWNER, ActorType.ORCHESTRATOR}),
        False,
        "task.assign",
    ),
    "task.submit": (
        1,
        frozenset({ActorType.HUMAN_OWNER, ActorType.AGENT}),
        False,
        None,
    ),
    "evidence.propose": (
        1,
        frozenset({ActorType.HUMAN_OWNER, ActorType.AGENT}),
        False,
        "evidence.propose",
    ),
    "audit.emit_verdict": (
        1,
        frozenset({ActorType.HUMAN_OWNER, ActorType.AGENT}),
        False,
        "audit.emit_verdict",
    ),
    # Tier 1 Human Gates
    "plan.approve": (1, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "task.accept_final": (1, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "budget.allocate": (1, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "budget.increase": (1, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "memory.promote_canonical": (1, frozenset({ActorType.HUMAN_OWNER}), True, None),
    # Tier 2: Paid usage, external publishing, external accounts
    "model.live_paid_call": (
        2,
        frozenset({ActorType.HUMAN_OWNER, ActorType.SYSTEM}),
        True,
        None,
    ),
    "external.api_paid": (
        2,
        frozenset({ActorType.HUMAN_OWNER, ActorType.SYSTEM}),
        True,
        None,
    ),
    "content.publish_external": (2, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "external.account_action": (2, frozenset({ActorType.HUMAN_OWNER}), True, None),
    # Tier 3: Production / irreversible / policy changes
    "deploy.production": (3, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "dns.change": (3, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "policy.modify": (3, frozenset({ActorType.HUMAN_OWNER}), True, None),
    "workspace.delete": (3, frozenset({ActorType.HUMAN_OWNER}), True, None),
    # Emergency controls (owner only)
    "workspace.pause": (1, frozenset({ActorType.HUMAN_OWNER}), False, None),
    "workspace.stop": (1, frozenset({ActorType.HUMAN_OWNER}), False, None),
    "workspace.resume": (1, frozenset({ActorType.HUMAN_OWNER}), False, None),
}

_EMERGENCY_CONTROL_ACTIONS: frozenset[str] = frozenset(
    {"workspace.pause", "workspace.stop", "workspace.resume"}
)


class PolicyEngine:
    """Evaluates every consequential action against governance rules outside prompts."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        control_plane: ControlPlane,
    ) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane

    def evaluate(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        action: str,
        approval_id: str | None = None,
        task_id: str | None = None,
        projected_cost_micros: int = 0,
        target_workspace_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        """Evaluate an action and log every denial; never raises directly."""
        require_strict_int(projected_cost_micros, "projected_cost_micros")
        if projected_cost_micros < 0:
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=2,
                requires_approval=True,
                code="invalid_negative_cost",
                reason="Projected cost cannot be negative",
                event_type="security.violation",
            )

        # 1. Cross-workspace boundary check
        if target_workspace_id is not None and target_workspace_id != workspace_id:
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=1,
                requires_approval=False,
                code="workspace_isolation_violation",
                reason=f"Cross-workspace access denied ({workspace_id} -> {target_workspace_id})",
                event_type="security.violation",
            )

        # 2. Unconditionally forbidden self-escalation / anti-oversight actions
        if action in FORBIDDEN_ACTIONS:
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=3,
                requires_approval=False,
                code="forbidden_action_hard_deny",
                reason=f"Action '{action}' is unconditionally forbidden by governance constitution",
                event_type="security.violation",
            )

        # 3. Default deny on unknown action class
        rule = ACTION_RULES.get(action)
        if rule is None:
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=3,
                requires_approval=False,
                code="default_deny_unknown_action",
                reason=f"Action '{action}' is not declared in policy matrix (default deny)",
                event_type="security.access.denied",
            )
        tier, allowed_actor_types, requires_approval, required_tool = rule

        # 4. Workspace existence & emergency stop check
        try:
            ws = self.control_plane.get_workspace(workspace_id)
        except NotFoundError:
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=tier,
                requires_approval=requires_approval,
                code="workspace_not_found",
                reason=f"Workspace '{workspace_id}' does not exist",
                event_type="security.access.denied",
            )

        owner_incident_read = actor.actor_type == ActorType.HUMAN_OWNER and action in {
            "workspace.read",
            "evidence.read",
        }
        if (
            ws.execution_state != ExecutionState.ACTIVE
            and action not in _EMERGENCY_CONTROL_ACTIONS
            and not owner_incident_read
        ):
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=tier,
                requires_approval=requires_approval,
                code="emergency_stop_active",
                reason=f"Workspace '{workspace_id}' is currently '{ws.execution_state}'",
                event_type="security.access.denied",
            )

        # 5. Actor type check & owner session verification
        if actor.actor_type not in allowed_actor_types:
            is_escalation = action in {"budget.allocate", "budget.increase", "workspace.resume"}
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=tier,
                requires_approval=requires_approval,
                code="actor_not_permitted",
                reason=f"Actor type '{actor.actor_type}' is not allowed to perform '{action}'",
                event_type="security.violation" if is_escalation else "security.access.denied",
            )

        if actor.actor_type == ActorType.HUMAN_OWNER and not (
            self.control_plane.sessions.verify_token(
                actor.owner_session_token, expected_owner_id=actor.actor_id
            )
        ):
            return self._deny(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action=action,
                tier=tier,
                requires_approval=requires_approval,
                code="invalid_owner_session",
                reason="Owner session token is missing, forged, or expired",
                event_type="security.violation",
            )

        # 6. Contract capability & tool grant check for non-human roles
        if actor.actor_type in {ActorType.AGENT, ActorType.ORCHESTRATOR}:
            if not actor.role_id:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=requires_approval,
                    code="missing_role_id",
                    reason="Agent actor must specify a registered role_id",
                    event_type="security.access.denied",
                )
            contract_row = self.db.connection.execute(
                """
                SELECT * FROM agent_contracts
                WHERE role_id = ? AND active = 1
                ORDER BY version DESC LIMIT 1;
                """,
                (actor.role_id,),
            ).fetchone()
            if contract_row is None:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=requires_approval,
                    code="inactive_or_missing_contract",
                    reason=f"No active AgentContract found for role '{actor.role_id}'",
                    event_type="security.access.denied",
                )
            allowed_tools = set(json.loads(str(contract_row["allowed_tools_json"])))
            if required_tool is not None and required_tool not in allowed_tools:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=requires_approval,
                    code="tool_not_granted",
                    reason=f"Role '{actor.role_id}' does not hold tool grant '{required_tool}'",
                    event_type="security.access.denied",
                )
            ceiling = int(contract_row["paid_spend_ceiling_micros"])
            if projected_cost_micros > ceiling:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=2,
                    requires_approval=True,
                    code="spend_ceiling_exceeded",
                    reason=(
                        f"Projected cost {projected_cost_micros} micros exceeds role ceiling "
                        f"{ceiling} micros"
                    ),
                    event_type="security.spend_blocked",
                )

        # 7. Mandatory ApprovalRecord verification for gated or paid actions
        must_check_approval = requires_approval or projected_cost_micros > 0
        if must_check_approval:
            if not approval_id:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=max(tier, 2 if projected_cost_micros > 0 else tier),
                    requires_approval=True,
                    code="missing_approval",
                    reason=f"Action '{action}' requires an explicit human ApprovalRecord",
                    event_type="security.access.denied",
                )
            try:
                appr = self.control_plane.get_approval(approval_id)
            except NotFoundError:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=True,
                    code="approval_not_found",
                    reason=f"ApprovalRecord '{approval_id}' does not exist",
                    event_type="security.access.denied",
                )
            if appr.workspace_id != workspace_id:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=True,
                    code="approval_workspace_mismatch",
                    reason="ApprovalRecord belongs to a different workspace",
                    event_type="security.violation",
                )
            if appr.action_class != action:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=True,
                    code="approval_action_mismatch",
                    reason=f"ApprovalRecord is scoped to '{appr.action_class}', not '{action}'",
                    event_type="security.access.denied",
                )
            if appr.decision != ApprovalDecision.APPROVED or appr.revoked_at is not None:
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=True,
                    code="approval_not_active",
                    reason=f"ApprovalRecord '{approval_id}' status is '{appr.decision}'",
                    event_type="security.access.denied",
                )
            if parse_iso_utc(appr.expires_at) <= utc_now():
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=tier,
                    requires_approval=True,
                    code="approval_expired",
                    reason=f"ApprovalRecord '{approval_id}' expired at {appr.expires_at}",
                    event_type="security.access.denied",
                )
            if tier == 3 and not (appr.rollback_plan or "").strip():
                return self._deny(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    action=action,
                    tier=3,
                    requires_approval=True,
                    code="missing_tier3_rollback_plan",
                    reason="Tier 3 action requires a documented rollback_plan in ApprovalRecord",
                    event_type="security.access.denied",
                )
            if projected_cost_micros > 0:
                max_cost = appr.scope.get("max_cost_micros")
                if not isinstance(max_cost, int) or isinstance(max_cost, bool):
                    return self._deny(
                        actor=actor,
                        workspace_id=workspace_id,
                        task_id=task_id,
                        action=action,
                        tier=2,
                        requires_approval=True,
                        code="approval_missing_cost_cap",
                        reason="Paid action approval must declare integer scope.max_cost_micros",
                        event_type="security.spend_blocked",
                    )
                if projected_cost_micros > max_cost:
                    return self._deny(
                        actor=actor,
                        workspace_id=workspace_id,
                        task_id=task_id,
                        action=action,
                        tier=2,
                        requires_approval=True,
                        code="approval_cost_cap_exceeded",
                        reason=(
                            f"Projected cost {projected_cost_micros} micros exceeds approved cap "
                            f"{max_cost} micros"
                        ),
                        event_type="security.spend_blocked",
                    )

        return PolicyDecision(
            allowed=True,
            requires_approval=requires_approval,
            tier=tier,
            code="allowed",
            reason="Allowed by policy",
        )

    def enforce(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        action: str,
        approval_id: str | None = None,
        task_id: str | None = None,
        projected_cost_micros: int = 0,
        target_workspace_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        """Evaluate and raise a typed PolicyDeniedError subclass on denial."""
        decision = self.evaluate(
            actor=actor,
            workspace_id=workspace_id,
            action=action,
            approval_id=approval_id,
            task_id=task_id,
            projected_cost_micros=projected_cost_micros,
            target_workspace_id=target_workspace_id,
            context=context,
        )
        if not decision.allowed:
            if decision.code == "emergency_stop_active":
                raise EmergencyStopActiveError(decision.reason, action=action)
            if decision.code in {
                "spend_ceiling_exceeded",
                "approval_missing_cost_cap",
                "approval_cost_cap_exceeded",
                "invalid_negative_cost",
            }:
                raise SpendViolationError(decision.reason, action=action)
            raise PolicyDeniedError(decision.reason, action=action, code=decision.code)
        return decision

    def _deny(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str | None,
        action: str,
        tier: int,
        requires_approval: bool,
        code: str,
        reason: str,
        event_type: str,
    ) -> PolicyDecision:
        self.audit.record(
            event_type=event_type,
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            payload={"action": action, "code": code, "reason": reason, "tier": tier},
        )
        return PolicyDecision(
            allowed=False,
            requires_approval=requires_approval,
            tier=tier,
            code=code,
            reason=reason,
        )
