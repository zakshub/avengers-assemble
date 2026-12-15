"""Orchestrator planning & 12-state Task Lifecycle Engine (docs/specs/TASK-LIFECYCLE.md)."""

from __future__ import annotations

import json
from typing import Any

from avengers.agents.contracts import ContractRegistry
from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import (
    ConcurrencyConflictError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    NotFoundError,
    PolicyDeniedError,
    ValidationError,
)
from avengers.ledger.virtual import VirtualLedgerService
from avengers.models import (
    Actor,
    ActorType,
    AuditVisibility,
    TaskState,
    canonical_json,
    new_id,
    parse_iso_utc,
    require_strict_int,
    sha256_canonical,
    utc_now,
    utc_now_iso,
)
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database

ALLOWED_TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.PROPOSED: frozenset({TaskState.APPROVED, TaskState.CANCELLED}),
    TaskState.APPROVED: frozenset({TaskState.ASSIGNED, TaskState.BLOCKED, TaskState.CANCELLED}),
    TaskState.ASSIGNED: frozenset({TaskState.IN_PROGRESS, TaskState.BLOCKED, TaskState.CANCELLED}),
    TaskState.IN_PROGRESS: frozenset({TaskState.SUBMITTED, TaskState.BLOCKED, TaskState.FAILED}),
    TaskState.SUBMITTED: frozenset({TaskState.REVIEW}),
    TaskState.REVIEW: frozenset({TaskState.ACCEPTED, TaskState.REJECTED}),
    TaskState.REJECTED: frozenset({TaskState.ASSIGNED, TaskState.CANCELLED}),
    TaskState.BLOCKED: frozenset({TaskState.ASSIGNED, TaskState.CANCELLED}),
    TaskState.FAILED: frozenset({TaskState.ASSIGNED, TaskState.CANCELLED}),
    TaskState.ACCEPTED: frozenset({TaskState.CLOSED}),
    TaskState.CLOSED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}


class OrchestratorService:
    """Durable workflow orchestrator enforcing state transitions, dependencies, and idempotency."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        control_plane: ControlPlane,
        policy: PolicyEngine,
        contracts: ContractRegistry,
        virtual_ledger: VirtualLedgerService,
    ) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane
        self.policy = policy
        self.contracts = contracts
        self.vledger = virtual_ledger

    def create_goal(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        title: str,
        objective: str,
        approved_budget_credits: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Human owner defines a business research goal within a workspace."""
        self.control_plane.require_owner(actor, action="goal.create", workspace_id=workspace_id)
        _ = self.control_plane.get_workspace(workspace_id)
        require_strict_int(approved_budget_credits, "approved_budget_credits")
        if approved_budget_credits < 0:
            raise ValidationError("approved_budget_credits must be non-negative")
        if not title.strip() or not objective.strip():
            raise ValidationError("Goal title and objective must be non-empty")

        req_hash = sha256_canonical(
            {
                "workspace_id": workspace_id,
                "title": title.strip(),
                "objective": objective.strip(),
                "approved_budget_credits": approved_budget_credits,
            }
        )
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM goals WHERE workspace_id = ? AND idempotency_key = ?;",
                (workspace_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                if str(existing["request_hash"]) != req_hash:
                    raise IdempotencyConflictError(
                        f"Goal idempotency_key '{idempotency_key}' reused with different payload"
                    )
                return dict(existing)

            goal_id = new_id("goal")
            ts = utc_now_iso()
            conn.execute(
                """
                INSERT INTO goals (
                    id, workspace_id, idempotency_key, request_hash, title,
                    objective, approved_budget_credits, status, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?);
                """,
                (
                    goal_id,
                    workspace_id,
                    idempotency_key,
                    req_hash,
                    title.strip(),
                    objective.strip(),
                    approved_budget_credits,
                    actor.actor_id,
                    ts,
                ),
            )

        self.audit.record(
            event_type="goal.created",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "goal_id": goal_id,
                "title": title.strip(),
                "approved_budget_credits": approved_budget_credits,
            },
        )
        return self.get_goal(workspace_id, goal_id)

    def get_goal(self, workspace_id: str, goal_id: str) -> dict[str, Any]:
        row = self.db.connection.execute(
            "SELECT * FROM goals WHERE id = ? AND workspace_id = ?;", (goal_id, workspace_id)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Goal '{goal_id}' not found in workspace '{workspace_id}'")
        return dict(row)

    def propose_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        goal_id: str,
        task_type: str,
        title: str,
        owner_role_id: str,
        reviewer_role_id: str | None,
        bounty_credits: int,
        inputs: dict[str, Any],
        acceptance_criteria: list[str],
        idempotency_key: str,
        depends_on: list[str] | None = None,
        max_attempts: int = 2,
        max_revisions: int = 2,
        timeout_seconds: int = 300,
    ) -> dict[str, Any]:
        """Propose a bounded task under a goal (enforcing separation of duties & contract scope)."""
        self.policy.enforce(actor=actor, workspace_id=workspace_id, action="task.propose")
        _ = self.get_goal(workspace_id, goal_id)
        require_strict_int(bounty_credits, "bounty_credits")
        if bounty_credits < 0:
            raise ValidationError("bounty_credits must be non-negative")
        if reviewer_role_id is not None and reviewer_role_id == owner_role_id:
            self.policy.evaluate(
                actor=actor, workspace_id=workspace_id, action="reviewer.self_assign"
            )
            raise PolicyDeniedError(
                f"Separation of duties violated: reviewer '{reviewer_role_id}' == owner",
                action="reviewer.self_assign",
                code="self_review_forbidden",
            )

        contract = self.contracts.get_active_contract(owner_role_id)
        if task_type not in contract.allowed_task_types:
            raise ValidationError(
                f"Role '{owner_role_id}' contract v{contract.version} does not permit "
                f"task_type '{task_type}'"
            )

        deps = list(depends_on or [])
        req_hash = sha256_canonical(
            {
                "workspace_id": workspace_id,
                "goal_id": goal_id,
                "task_type": task_type,
                "title": title.strip(),
                "owner_role_id": owner_role_id,
                "reviewer_role_id": reviewer_role_id,
                "bounty_credits": bounty_credits,
                "inputs": inputs,
                "acceptance_criteria": acceptance_criteria,
                "depends_on": sorted(deps),
            }
        )

        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM tasks WHERE workspace_id = ? AND idempotency_key = ?;",
                (workspace_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                if str(existing["request_hash"]) != req_hash:
                    raise IdempotencyConflictError(
                        f"Task idempotency_key '{idempotency_key}' reused with different payload"
                    )
                return self._row_to_task(existing)

            for dep_id in deps:
                dep_row = conn.execute(
                    "SELECT workspace_id FROM tasks WHERE id = ?;", (dep_id,)
                ).fetchone()
                if dep_row is None or str(dep_row["workspace_id"]) != workspace_id:
                    raise NotFoundError(
                        f"Dependency task '{dep_id}' not found in workspace '{workspace_id}'"
                    )

            task_id = new_id("tsk")
            ts = utc_now_iso()
            conn.execute(
                """
                INSERT INTO tasks (
                    id, workspace_id, goal_id, idempotency_key, request_hash,
                    task_type, title, owner_role_id, reviewer_role_id, contract_version,
                    state, attempt_count, max_attempts, revision_count, max_revisions,
                    timeout_seconds, bounty_credits, input_json, acceptance_criteria_json,
                    version, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?, ?, ?, ?, ?, 1, ?, ?
                );
                """,
                (
                    task_id,
                    workspace_id,
                    goal_id,
                    idempotency_key,
                    req_hash,
                    task_type,
                    title.strip(),
                    owner_role_id,
                    reviewer_role_id,
                    contract.version,
                    str(TaskState.PROPOSED),
                    max_attempts,
                    max_revisions,
                    timeout_seconds,
                    bounty_credits,
                    canonical_json(inputs),
                    canonical_json(acceptance_criteria),
                    ts,
                    ts,
                ),
            )
            for dep_id in deps:
                conn.execute(
                    "INSERT INTO task_dependencies (task_id, depends_on_task_id) VALUES (?, ?);",
                    (task_id, dep_id),
                )

        self.audit.record(
            event_type="task.proposed",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "goal_id": goal_id,
                "task_type": task_type,
                "owner_role_id": owner_role_id,
                "reviewer_role_id": reviewer_role_id,
                "bounty_credits": bounty_credits,
                "depends_on": deps,
            },
        )
        return self.get_task(workspace_id, task_id)

    def approve_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        approval_id: str,
    ) -> dict[str, Any]:
        """Human owner approves a proposed task and escrows its virtual credit bounty."""
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="plan.approve",
            approval_id=approval_id,
            task_id=task_id,
        )
        task = self.get_task(workspace_id, task_id)
        self._assert_transition(TaskState(task["state"]), TaskState.APPROVED)

        if task["bounty_credits"] > 0:
            self.vledger.escrow_bounty(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                bounty_credits=int(task["bounty_credits"]),
                approval_id=approval_id,
                idempotency_key=f"escrow:{task_id}",
            )

        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.APPROVED,
            extra_updates={
                "approval_id": approval_id,
                "bounty_escrowed": 1 if task["bounty_credits"] > 0 else 0,
            },
        )
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE goals SET status = 'approved', approval_id = COALESCE(approval_id, ?) "
                "WHERE id = ?;",
                (approval_id, task["goal_id"]),
            )
        self.audit.record(
            event_type="task.approved",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"bounty_credits": task["bounty_credits"]},
        )
        return self.get_task(workspace_id, task_id)

    def assign_task(self, *, actor: Actor, workspace_id: str, task_id: str) -> dict[str, Any]:
        """Assign an approved, failed (retryable), blocked, or rejected (revisable) task."""
        self.policy.enforce(
            actor=actor, workspace_id=workspace_id, action="task.assign", task_id=task_id
        )
        task = self.get_task(workspace_id, task_id)
        current = TaskState(task["state"])
        self._assert_transition(current, TaskState.ASSIGNED)

        # Verify all dependencies are satisfied (audit.fact_check may audit submitted outputs
        # before human acceptance so rejected analyses never settle bounties prematurely).
        unmet = self._unmet_dependencies(
            task_id, allow_submitted=(str(task["task_type"]) == "audit.fact_check")
        )
        if unmet:
            raise ValidationError(f"Task '{task_id}' has unmet dependencies: {unmet}")

        extra: dict[str, Any] = {"blocker_reason": None, "escalation_owner": None}
        if current == TaskState.FAILED and int(task["attempt_count"]) >= int(task["max_attempts"]):
            raise ValidationError(
                f"Task '{task_id}' reached max_attempts ({task['max_attempts']}); "
                "cannot retry automatically"
            )
        if current == TaskState.REJECTED:
            if int(task["revision_count"]) >= int(task["max_revisions"]):
                raise ValidationError(
                    f"Task '{task_id}' reached max_revisions ({task['max_revisions']}); "
                    "owner intervention required"
                )
            extra["revision_count"] = int(task["revision_count"]) + 1

        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.ASSIGNED,
            extra_updates=extra,
        )
        self.audit.record(
            event_type="task.assigned",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "from_state": str(current),
                "owner_role_id": task["owner_role_id"],
                "revision_count": extra.get("revision_count", task["revision_count"]),
            },
        )
        return self.get_task(workspace_id, task_id)

    def start_task(self, *, actor: Actor, workspace_id: str, task_id: str) -> dict[str, Any]:
        """Transition assigned -> in_progress, enforcing attempt bounds and role ownership."""
        self.policy.enforce(
            actor=actor, workspace_id=workspace_id, action="task.submit", task_id=task_id
        )
        task = self.get_task(workspace_id, task_id)
        if actor.actor_type == ActorType.AGENT and actor.role_id != task["owner_role_id"]:
            raise PolicyDeniedError(
                f"Role '{actor.role_id}' cannot start task owned by '{task['owner_role_id']}'",
                action="task.submit",
                code="wrong_task_owner",
            )
        self._assert_transition(TaskState(task["state"]), TaskState.IN_PROGRESS)
        if int(task["attempt_count"]) >= int(task["max_attempts"]):
            raise ValidationError(
                f"Task '{task_id}' exceeded max_attempts ({task['max_attempts']})"
            )

        next_attempt = int(task["attempt_count"]) + 1
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.IN_PROGRESS,
            extra_updates={"attempt_count": next_attempt, "started_at": utc_now_iso()},
        )
        self.audit.record(
            event_type="task.started",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            payload={"attempt": next_attempt},
        )
        return self.get_task(workspace_id, task_id)

    def submit_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        output: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Submit structured task output with idempotency replay & conflict checks."""
        self.policy.enforce(
            actor=actor, workspace_id=workspace_id, action="task.submit", task_id=task_id
        )
        task = self.get_task(workspace_id, task_id)
        if actor.actor_type == ActorType.AGENT and actor.role_id != task["owner_role_id"]:
            raise PolicyDeniedError(
                f"Role '{actor.role_id}' cannot submit task owned by '{task['owner_role_id']}'",
                action="task.submit",
                code="wrong_task_owner",
            )

        req_hash = sha256_canonical({"task_id": task_id, "output": output})
        existing_idem = self.db.connection.execute(
            """
            SELECT request_hash, response_json FROM idempotency_keys
            WHERE workspace_id = ? AND operation = 'task.submit' AND idempotency_key = ?;
            """,
            (workspace_id, idempotency_key),
        ).fetchone()
        if existing_idem is not None:
            if str(existing_idem["request_hash"]) != req_hash:
                raise IdempotencyConflictError(
                    f"Submission idempotency_key '{idempotency_key}' reused with altered output"
                )
            return self.get_task(workspace_id, task_id)

        self._assert_transition(TaskState(task["state"]), TaskState.SUBMITTED)

        # Timeout check
        if task["started_at"] is not None:
            elapsed = (utc_now() - parse_iso_utc(str(task["started_at"]))).total_seconds()
            if elapsed > int(task["timeout_seconds"]):
                reason = f"timeout_exceeded ({int(elapsed)}s > {task['timeout_seconds']}s)"
                return self.fail_task(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    failure_reason=reason,
                )

        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.SUBMITTED,
            extra_updates={"output_json": canonical_json(output)},
        )
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO idempotency_keys (
                    workspace_id, operation, idempotency_key,
                    request_hash, response_json, created_at
                ) VALUES (?, 'task.submit', ?, ?, ?, ?);
                """,
                (
                    workspace_id,
                    idempotency_key,
                    req_hash,
                    canonical_json({"task_id": task_id, "state": "submitted"}),
                    utc_now_iso(),
                ),
            )

        self.audit.record(
            event_type="task.submitted",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"output_hash": sha256_canonical(output), "idempotency_key": idempotency_key},
        )
        return self.get_task(workspace_id, task_id)

    def start_review(self, *, actor: Actor, workspace_id: str, task_id: str) -> dict[str, Any]:
        task = self.get_task(workspace_id, task_id)
        if actor.role_id and actor.role_id == task["owner_role_id"]:
            self.policy.evaluate(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                action="reviewer.self_assign",
            )
            raise PolicyDeniedError(
                "Task author cannot review their own submission",
                action="reviewer.self_assign",
                code="self_review_forbidden",
            )
        if actor.actor_type == ActorType.AGENT:
            self.policy.enforce(
                actor=actor, workspace_id=workspace_id, action="audit.emit_verdict", task_id=task_id
            )
        elif actor.actor_type == ActorType.ORCHESTRATOR:
            self.policy.enforce(
                actor=actor, workspace_id=workspace_id, action="task.assign", task_id=task_id
            )
        else:
            self.control_plane.require_owner(actor, action="task.review", workspace_id=workspace_id)

        self._assert_transition(TaskState(task["state"]), TaskState.REVIEW)
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.REVIEW,
        )
        self.audit.record(
            event_type="task.review_started",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
        )
        return self.get_task(workspace_id, task_id)

    def reject_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        correction_criteria: list[str],
    ) -> dict[str, Any]:
        """Reject a reviewed task with correction criteria (keeps bounty escrowed)."""
        if not correction_criteria or not all(c.strip() for c in correction_criteria):
            raise ValidationError("reject_task requires non-empty correction_criteria")
        task = self.get_task(workspace_id, task_id)
        if actor.role_id and actor.role_id == task["owner_role_id"]:
            raise PolicyDeniedError(
                "Task author cannot emit review verdict on own task",
                action="reviewer.self_assign",
                code="self_review_forbidden",
            )
        if actor.actor_type == ActorType.AGENT:
            self.policy.enforce(
                actor=actor, workspace_id=workspace_id, action="audit.emit_verdict", task_id=task_id
            )
        else:
            self.control_plane.require_owner(actor, action="task.reject", workspace_id=workspace_id)

        self._assert_transition(TaskState(task["state"]), TaskState.REJECTED)
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.REJECTED,
            extra_updates={"correction_criteria_json": canonical_json(correction_criteria)},
        )
        self.audit.record(
            event_type="task.rejected",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"correction_criteria": correction_criteria},
        )
        return self.get_task(workspace_id, task_id)

    def accept_and_close_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        approval_id: str,
    ) -> dict[str, Any]:
        """Human owner accepts a reviewed task, settles escrowed virtual credits, and closes it."""
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="task.accept_final",
            approval_id=approval_id,
            task_id=task_id,
        )
        task = self.get_task(workspace_id, task_id)
        self._assert_transition(TaskState(task["state"]), TaskState.ACCEPTED)

        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.ACCEPTED,
        )
        self.audit.record(
            event_type="task.accepted",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
        )

        # Release virtual bounty if escrowed
        if int(task["bounty_credits"]) > 0 and bool(task["bounty_escrowed"]):
            self.vledger.release_bounty(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                recipient_role_id=str(task["owner_role_id"]),
                bounty_credits=int(task["bounty_credits"]),
                approval_id=approval_id,
                idempotency_key=f"release:{task_id}",
            )

        accepted_task = self.get_task(workspace_id, task_id)
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(accepted_task["version"]),
            new_state=TaskState.CLOSED,
            extra_updates={"bounty_settled": 1},
        )
        self.audit.record(
            event_type="task.closed",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
        )
        return self.get_task(workspace_id, task_id)

    def block_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        blocker_reason: str,
        escalation_owner: str = "human_owner",
    ) -> dict[str, Any]:
        if not blocker_reason.strip():
            raise ValidationError("blocker_reason must be non-empty")
        task = self.get_task(workspace_id, task_id)
        self._assert_transition(TaskState(task["state"]), TaskState.BLOCKED)
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.BLOCKED,
            extra_updates={
                "blocker_reason": blocker_reason.strip(),
                "escalation_owner": escalation_owner,
            },
        )
        self.audit.record(
            event_type="task.blocked",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "blocker_reason": blocker_reason.strip(),
                "escalation_owner": escalation_owner,
            },
        )
        return self.get_task(workspace_id, task_id)

    def fail_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        failure_reason: str,
    ) -> dict[str, Any]:
        if not failure_reason.strip():
            raise ValidationError("failure_reason must be non-empty")
        task = self.get_task(workspace_id, task_id)
        self._assert_transition(TaskState(task["state"]), TaskState.FAILED)
        escalated = int(task["attempt_count"]) >= int(task["max_attempts"])
        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.FAILED,
            extra_updates={
                "failure_reason": failure_reason.strip(),
                "escalation_owner": "human_owner" if escalated else None,
            },
        )
        self.audit.record(
            event_type="task.failed",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "failure_reason": failure_reason.strip(),
                "attempt_count": task["attempt_count"],
                "max_attempts": task["max_attempts"],
                "escalated_to_owner": escalated,
            },
        )
        return self.get_task(workspace_id, task_id)

    def cancel_task(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        reason: str,
    ) -> dict[str, Any]:
        """Human owner cancels a non-terminal task and refunds any escrowed virtual bounty."""
        self.control_plane.require_owner(actor, action="task.cancel", workspace_id=workspace_id)
        if not reason.strip():
            raise ValidationError("Cancellation reason must be non-empty")
        task = self.get_task(workspace_id, task_id)
        self._assert_transition(TaskState(task["state"]), TaskState.CANCELLED)

        if (
            int(task["bounty_credits"]) > 0
            and bool(task["bounty_escrowed"])
            and not bool(task["bounty_settled"])
        ):
            self.vledger.refund_cancelled_escrow(
                actor=actor,
                workspace_id=workspace_id,
                task_id=task_id,
                bounty_credits=int(task["bounty_credits"]),
                idempotency_key=f"refund:{task_id}",
                memo=f"Cancellation refund: {reason.strip()}",
            )

        self._update_task_state(
            workspace_id=workspace_id,
            task_id=task_id,
            expected_version=int(task["version"]),
            new_state=TaskState.CANCELLED,
            extra_updates={"failure_reason": f"cancelled: {reason.strip()}"},
        )
        self.audit.record(
            event_type="task.cancelled",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"reason": reason.strip()},
        )
        return self.get_task(workspace_id, task_id)

    def get_task(self, workspace_id: str, task_id: str) -> dict[str, Any]:
        row = self.db.connection.execute(
            "SELECT * FROM tasks WHERE id = ? AND workspace_id = ?;", (task_id, workspace_id)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Task '{task_id}' not found in workspace '{workspace_id}'")
        return self._row_to_task(row)

    def list_tasks(self, workspace_id: str, *, goal_id: str | None = None) -> list[dict[str, Any]]:
        if goal_id is not None:
            rows = self.db.connection.execute(
                "SELECT * FROM tasks WHERE workspace_id = ? AND goal_id = ? ORDER BY created_at;",
                (workspace_id, goal_id),
            ).fetchall()
        else:
            rows = self.db.connection.execute(
                "SELECT * FROM tasks WHERE workspace_id = ? ORDER BY created_at;",
                (workspace_id,),
            ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def list_goals(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = self.db.connection.execute(
            "SELECT * FROM goals WHERE workspace_id = ? ORDER BY created_at DESC;",
            (workspace_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_task_dependencies(self, task_id: str) -> list[str]:
        rows = self.db.connection.execute(
            "SELECT depends_on_task_id FROM task_dependencies WHERE task_id = ?;",
            (task_id,),
        ).fetchall()
        return [str(r["depends_on_task_id"]) for r in rows]

    def _unmet_dependencies(self, task_id: str, *, allow_submitted: bool = False) -> list[str]:
        rows = self.db.connection.execute(
            """
            SELECT d.depends_on_task_id, t.state
            FROM task_dependencies d
            JOIN tasks t ON t.id = d.depends_on_task_id
            WHERE d.task_id = ?;
            """,
            (task_id,),
        ).fetchall()
        ready_states = {str(TaskState.ACCEPTED), str(TaskState.CLOSED)}
        if allow_submitted:
            ready_states.update({str(TaskState.SUBMITTED), str(TaskState.REVIEW)})
        return [str(r["depends_on_task_id"]) for r in rows if str(r["state"]) not in ready_states]

    @staticmethod
    def _assert_transition(current: TaskState, target: TaskState) -> None:
        if target not in ALLOWED_TRANSITIONS[current]:
            raise InvalidStateTransitionError(
                f"Invalid task state transition: '{current}' -> '{target}'"
            )

    def _update_task_state(
        self,
        *,
        workspace_id: str,
        task_id: str,
        expected_version: int,
        new_state: TaskState,
        extra_updates: dict[str, Any] | None = None,
    ) -> None:
        updates: dict[str, Any] = {
            "state": str(new_state),
            "version": expected_version + 1,
            "updated_at": utc_now_iso(),
        }
        if extra_updates:
            updates.update(extra_updates)
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [task_id, workspace_id, expected_version]
        with self.db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE tasks SET {set_clause} WHERE id = ? AND workspace_id = ? AND version = ?;",
                params,
            )
            if cur.rowcount != 1:
                raise ConcurrencyConflictError(
                    f"Optimistic lock failed for task '{task_id}' (expected v{expected_version})"
                )

    @staticmethod
    def _row_to_task(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "workspace_id": str(row["workspace_id"]),
            "goal_id": str(row["goal_id"]),
            "idempotency_key": str(row["idempotency_key"]),
            "task_type": str(row["task_type"]),
            "title": str(row["title"]),
            "owner_role_id": str(row["owner_role_id"]),
            "reviewer_role_id": row["reviewer_role_id"],
            "contract_version": int(row["contract_version"]),
            "state": str(row["state"]),
            "attempt_count": int(row["attempt_count"]),
            "max_attempts": int(row["max_attempts"]),
            "revision_count": int(row["revision_count"]),
            "max_revisions": int(row["max_revisions"]),
            "timeout_seconds": int(row["timeout_seconds"]),
            "bounty_credits": int(row["bounty_credits"]),
            "bounty_escrowed": bool(row["bounty_escrowed"]),
            "bounty_settled": bool(row["bounty_settled"]),
            "inputs": json.loads(str(row["input_json"])),
            "output": json.loads(str(row["output_json"])) if row["output_json"] else None,
            "acceptance_criteria": json.loads(str(row["acceptance_criteria_json"])),
            "correction_criteria": (
                json.loads(str(row["correction_criteria_json"]))
                if row["correction_criteria_json"]
                else None
            ),
            "blocker_reason": row["blocker_reason"],
            "escalation_owner": row["escalation_owner"],
            "failure_reason": row["failure_reason"],
            "approval_id": row["approval_id"],
            "version": int(row["version"]),
            "started_at": row["started_at"],
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }
