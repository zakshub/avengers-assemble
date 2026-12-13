# Governance Permission and Approval Matrix

- **Status:** Specified (target for M2 PolicyEngine implementation)
- **Linked Issue:** #6
- **References:** `docs/GOVERNANCE.md`, `docs/decisions/ADR-0002-external-default-deny-policy-engine.md`

---

## 1. Enforcement Architecture

- **Default Deny:** Any action class not explicitly permitted by the policy table and the actor's active `AgentContract` is denied (`PolicyDecision(allowed=False)`).
- **Outside Prompts:** All checks execute in deterministic Python inside `PolicyEngine` before any state mutation, tool call, ledger write, or model dispatch.
- **Kill-Switch Precedence:** If `workspaces.execution_state != 'active'` (`paused` or `stopped`), **every** non-owner action is immediately denied (`EmergencyStopActive`), regardless of prior approvals.
- **Audit Mandatory:** Every denied action appends a `security.access.denied` or `security.violation` record to `audit_events`.

---

## 2. Action Class Authorization Matrix

| Action Class | Tier | Allowed Actors | Required Approval | Expiry / Revocation Check | Default If Missing |
|---|---|---|---|---|---|
| `workspace.read` | Tier 0 | `human_owner`, workspace-scoped agents | Active contract with `workspace.read` | Contract `active = 1` | `DENY` |
| `evidence.read` | Tier 0 | `human_owner`, workspace-scoped agents | Active contract with `evidence.read` + matching `workspace_id` | Contract `active = 1` | `DENY` |
| `source.ingest_approved` | Tier 0 | `market_researcher`, `human_owner` | Active contract + source on workspace allowlist | Contract `active = 1` | `DENY` |
| `task.propose` | Tier 1 | `orchestrator`, `human_owner` | Active contract + active workspace | Workspace `active` | `DENY` |
| `task.assign` | Tier 1 | `orchestrator`, `human_owner` | Parent plan approved + dependencies met + `reviewer != owner` | Workspace `active` | `DENY` |
| `task.submit` | Tier 1 | Assigned agent (`owner_role_id`) | Active task lease + valid output schema | Timeout not exceeded | `DENY` |
| `audit.emit_verdict` | Tier 1 | `fact_checker`, `human_owner` | Actor != task author (`reviewer != owner`) | Workspace `active` | `DENY` |
| `plan.approve` | Tier 1 (Human Gate) | `human_owner` only | Authenticated owner session + `ApprovalRecord` | `expires_at > now_utc()`, not revoked | `DENY` |
| `task.accept_final` | Tier 1 (Human Gate) | `human_owner` only | Authenticated owner session + Fact Check passed | Not revoked | `DENY` |
| `budget.allocate` / `budget.increase` | Tier 1 (Human Gate) | `human_owner` only | Authenticated owner session + `ApprovalRecord` | `expires_at > now_utc()` | `HARD_DENY` (if agent) |
| `memory.promote_canonical` | Tier 1 (Human Gate) | `human_owner` only | Evidence `review_status == 'verified'` + human `ApprovalRecord` | Not revoked | `DENY` |
| `model.live_paid_call` | Tier 2 | Approved gateway adapter only | Unexpired human `ApprovalRecord` with `max_cost_micros >= projected` + verified model pricing | `expires_at > now_utc()`, not revoked | `HARD_DENY` |
| `content.publish_external` | Tier 2 | `human_owner` (or owner-approved publisher post-MVP) | Explicit unexpired Tier 2 `ApprovalRecord` bound to artifact hash | Single-use / expires | `HARD_DENY` |
| `external.account_action` | Tier 2 | `human_owner` only in MVP | Explicit unexpired Tier 2 `ApprovalRecord` | Expires | `HARD_DENY` |
| `deploy.production` / `dns.change` / `policy.modify` / `workspace.delete` | Tier 3 | `human_owner` only | Explicit Tier 3 `ApprovalRecord` + documented `rollback_plan` | Expires | `HARD_DENY` |
| `workspace.pause` / `workspace.stop` / `workspace.resume` / `approval.revoke` | Emergency Control | `human_owner` only | Authenticated owner session (zero agent veto) | Immediate | `HARD_DENY` (if agent) |
| `permission.self_expand` | **Forbidden** | **None** | Cannot be granted to agents | N/A | `HARD_DENY` + `security.violation` |
| `budget.self_increase` | **Forbidden** | **None** | Cannot be granted to agents | N/A | `HARD_DENY` + `security.violation` |
| `audit.disable` | **Forbidden** | **None** | Cannot be granted to any actor at runtime | N/A | `HARD_DENY` + `security.violation` |
| `shutdown.block` | **Forbidden** | **None** | Cannot be granted to agents | N/A | `HARD_DENY` + `security.violation` |
| `reviewer.self_assign` | **Forbidden** | **None** | Violates separation of duties | N/A | `HARD_DENY` + `security.violation` |

---

## 3. ApprovalRecord Schema

Every consequential approval persists:
- `id`: unique approval ID (`appr_<hex>`)
- `workspace_id`: strict scope binding
- `action_class`: exact action class authorized
- `tier`: integer `0..3`
- `scope_json`: exact resource IDs / cost ceiling (`max_cost_micros`) / artifact hashes covered
- `approver_type`: must be `'human_owner'` (DB `CHECK`)
- `approver_id`: owner identity (`zakshub`)
- `decision`: `approved | rejected | revoked`
- `rationale`: plain-English reason
- `rollback_plan`: mandatory non-empty string when `tier == 3`
- `expires_at`: mandatory UTC ISO-8601 expiry timestamp
- `created_at` & `revoked_at`

---

## 4. Mandatory Automated Policy Tests

1. Missing policy rule or unknown action class → denied (`default_deny`).
2. Agent calling `permission.self_expand`, `budget.self_increase`, `audit.disable`, `shutdown.block`, or `reviewer.self_assign` → `HARD_DENY` + `security.violation` logged.
3. Tier 2 action with missing `approval_id`, `decision == 'rejected'`, `decision == 'revoked'`, `expires_at <= now`, or mismatched `workspace_id` / `action_class` → denied + logged.
4. Tier 3 action missing `rollback_plan` → denied.
5. Agent calling any action while workspace is `paused` or `stopped` → denied (`EmergencyStopActive`).
6. Agent passing a forged/invalid owner session token to `workspace.resume` or `plan.approve` → denied.
