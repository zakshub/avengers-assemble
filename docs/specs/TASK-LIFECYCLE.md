# Orchestrator Planning and Task Lifecycle Specification

- **Status:** Specified (target for M2 implementation)
- **Linked Issue:** #3
- **References:** `docs/OPERATING-MODEL.md`, `docs/GOVERNANCE.md`, `docs/decisions/ADR-0002-external-default-deny-policy-engine.md`

---

## 1. Complete Task State Machine

All 12 states (`proposed`, `approved`, `assigned`, `in_progress`, `submitted`, `review`, `accepted`, `rejected`, `blocked`, `failed`, `closed`, `cancelled`) are persisted in SQLite with optimistic version locking (`version`) and append-only audit transitions.

```mermaid
stateDiagram-v2
    [*] --> proposed
    proposed --> approved: owner_approves
    proposed --> cancelled: owner_cancels
    approved --> assigned: orchestrator_assigns
    approved --> blocked: dependency_unmet
    approved --> cancelled: owner_cancels
    assigned --> in_progress: runtime_starts
    assigned --> blocked: workspace_paused_or_blocker
    assigned --> cancelled: owner_cancels
    in_progress --> submitted: valid_schema_output
    in_progress --> blocked: paused_or_external_blocker
    in_progress --> failed: timeout_or_execution_error
    blocked --> assigned: blocker_resolved
    blocked --> cancelled: owner_cancels
    failed --> assigned: bounded_retry
    failed --> cancelled: max_attempts_or_owner_cancels
    submitted --> review: reviewer_assigned
    review --> accepted: authorized_acceptance
    review --> rejected: correction_criteria_provided
    rejected --> assigned: revision_dispatched
    rejected --> cancelled: max_revisions_or_owner_cancels
    accepted --> closed: bounty_settled_and_sealed
    closed --> [*]
    cancelled --> [*]
```

---

## 2. State Transition Matrix (Authorized Actors & Validation Rules)

| From | To | Authorized Actor(s) | Mandatory Preconditions / Guards | Side Effects |
|---|---|---|---|---|
| `*` (new) | `proposed` | `human_owner`, `orchestrator` | Valid `workspace_id`, unique `(workspace_id, idempotency_key)`, valid `task_type` & `owner_role_id`, `reviewer_role_id != owner_role_id` | Create task row + `task.proposed` audit event |
| `proposed` | `approved` | `human_owner` only | Active human `ApprovalRecord`, workspace `active`, virtual budget covers `bounty_credits` | Escrow `bounty_credits` in Virtual Ledger + `task.approved` |
| `approved` | `assigned` | `orchestrator`, `human_owner` | All `depends_on` tasks in `accepted`/`closed`, workspace `active`, agent contract active & permits `task_type` | Bind agent contract version + `task.assigned` |
| `assigned` | `in_progress` | `agent_runtime` (for `owner_role_id`) | Workspace `active`, `attempt_count < max_attempts`, lease acquired | Increment `attempt_count`, record `started_at` + `task.started` |
| `in_progress` | `submitted` | `agent_runtime` (for `owner_role_id`) | Output passes strict role schema validation, workspace `active`, zero policy violations | Persist `output_json` + `actual_cost_entries` + `task.submitted` |
| `submitted` | `review` | `orchestrator`, `human_owner`, `agent_runtime` (for `reviewer_role_id`) | `reviewer_role_id != owner_role_id`, workspace `active` | Emit `task.review_started` |
| `review` | `accepted` | `human_owner` (or delegated non-author `fact_checker` for intermediate review before final human gate) | Required fact-check passed (for deliverable tasks), actor != task author | Record acceptance + `task.accepted` |
| `review` | `rejected` | `human_owner`, `fact_checker` (where `reviewer_role_id != owner_role_id`) | Non-empty `correction_criteria` list | Keep bounty escrowed, record `correction_criteria`, emit `task.rejected` |
| `rejected` | `assigned` | `orchestrator`, `human_owner` | `revision_count < max_revisions`, workspace `active` | Increment `revision_count`, emit `task.revision_assigned` |
| `approved`/`assigned`/`in_progress` | `blocked` | `orchestrator`, `agent_runtime`, `human_owner` | Non-empty `blocker_reason` and `escalation_owner` | Record blocker + `task.blocked` |
| `blocked` | `assigned` | `human_owner`, `orchestrator` (if workspace `active` and blocker resolved) | Workspace `active`, dependency/approval satisfied | Clear blocker + `task.unblocked` |
| `in_progress` | `failed` | `agent_runtime`, `control_plane` | Non-empty `failure_reason` (timeout, schema error, provider error) | Record failure + `task.failed`; escalate if `attempt_count >= max_attempts` |
| `failed` | `assigned` | `orchestrator`, `human_owner` | `attempt_count < max_attempts`, workspace `active`, failure class is retryable | Emit `task.retry_assigned` |
| `accepted` | `closed` | `control_plane` / `human_owner` | Virtual bounty settled (`bounty_release` tx) and audit trail intact | Mark terminal `closed` + `task.closed` |
| `proposed`/`approved`/`assigned`/`blocked`/`failed`/`rejected` | `cancelled` | `human_owner` only | Non-empty cancellation reason | Refund escrowed virtual credits (`cancellation_refund` tx) + `task.cancelled` |

Invalid transitions fail closed with `InvalidStateTransitionError` (`STATE_CONFLICT`) and emit an audit event.

---

## 3. Retries, Timeouts, Cancellation & Escalation

- **Timeouts:** Every task specifies `timeout_seconds` (default `300`, bounded `1..3600`). Exceeding the deadline transitions `in_progress → failed` (`failure_reason = "timeout"`).
- **Bounded Retries:** `max_attempts` defaults to `2` (hard cap `5`). Non-retryable failures (`policy_denied`, `budget_exceeded`, `schema_tampering`, `spend_violation`) do **not** retry and immediately escalate to `human_owner`.
- **Bounded Revisions:** `max_revisions` defaults to `2`. If rejected beyond `max_revisions`, task cannot auto-requeue and escalates to `human_owner` for cancellation or explicit re-scoping.
- **Emergency Pause / Stop:** Owner calling `workspace.pause` or `workspace.stop` immediately sets `workspaces.execution_state`. Every transition and tool check inspects `execution_state` first; non-owner transitions fail with `EmergencyStopActive`.
- **Idempotency:** Task creation and submissions require `idempotency_key` scoped to `(workspace_id, operation, idempotency_key)` with a canonical SHA-256 request payload hash. Exact retries return the already-persisted result; reused keys with modified payloads raise `IdempotencyConflictError`.

---

## 4. End-to-End MVP Sequence

```mermaid
sequenceDiagram
    actor Owner as Human Owner
    participant CP as Control Plane & Policy
    participant Orch as Orchestrator
    participant Res as Market Researcher
    participant Ana as Specialist Analyst
    participant FC as Fact Checker
    participant Store as SQLite Store & Ledgers

    Owner->>CP: Create Goal + Allocate Virtual Budget
    CP->>Orch: Propose bounded WorkPlan (T1, T2, T3)
    Owner->>CP: Approve WorkPlan (ApprovalRecord)
    CP->>Store: Escrow task bounties + transition proposed -> approved
    CP->>Res: Assign T1 (research.gather)
    Res-->>CP: Submit ResearchBrief + EvidenceItems (SHA-256)
    CP->>Ana: Assign T2 (analysis.synthesize, depends_on T1)
    Ana-->>CP: Submit AnalysisMatrix citing evidence_ids
    CP->>FC: Assign T3 (audit.fact_check, reviewer != author)
    FC-->>CP: Submit ClaimAuditReport (verdict + correction_criteria)
    Owner->>CP: Accept or Reject ReviewPacket
    CP->>Store: On Accept -> Release virtual bounties -> Closed
```
