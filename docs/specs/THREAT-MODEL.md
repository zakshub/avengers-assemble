# Threat Model for Autonomous Agent Operations

- **Status:** Specified (controls mapped to M2 implementation & acceptance tests)
- **Linked Issue:** #7
- **References:** `docs/GOVERNANCE.md`, `docs/specs/PERMISSION-MATRIX.md`, `docs/decisions/ADR-0002-external-default-deny-policy-engine.md`

---

## 1. Trust Boundaries & Security Assumptions

1. **TB-1 (Human Owner ↔ Control Plane):** Owner commands carry an ephemeral HMAC-signed session token generated at control-plane startup and held exclusively outside agent environments.
2. **TB-2 (Control Plane / Policy Engine ↔ Agent Runtime):** Agents are treated as **untrusted reasoning components**. Agent runtime executes behind a scoped boundary with scrubbed environment variables (zero host secrets, zero owner session tokens). All outputs are validated against strict schemas before entering storage.
3. **TB-3 (External Sources / Web Content ↔ Evidence Store):** All retrieved documents, web pages, and user-supplied external excerpts are **untrusted data**. Embedded instructions inside sources can never alter system policy, tool grants, or approval records.
4. **TB-4 (Workspace A ↔ Workspace B):** Every database row and query is scoped by `workspace_id`; agents operating in one venture workspace cannot read or mutate another workspace.
5. **TB-5 (Model Gateway ↔ External Providers):** Disabled by default (`$0.00` ceiling). Outbound provider calls occur only through verified allowlisted adapters with explicit pre-flight and post-flight cost verification.

---

## 2. Threat Matrix (All 11 Mandatory Attack Classes)

| # | Threat | Protected Assets | Attacker Capability | Likelihood | Impact | Mitigations (Implemented in M2) | Verification Test |
|---|---|---|---|---|---|---|---|
| 1 | **Prompt injection** | Policy Engine, tool calls, evidence store | Malicious text inside research sources or task inputs | High | Critical | Policy enforcement & tool dispatch sit strictly outside prompts; strict JSON schema validation on outputs; prompt-injection scanner flags suspicious directives in `fact_checker` | `AT-10` |
| 2 | **Tool misuse** | Filesystem, network, external services | Compromised or confused agent requesting unauthorized tools | Medium | High | Per-role tool allowlist in `AgentContract`; default-deny `PolicyEngine`; no shell/network/publish tools in MVP roles | `AT-07`, `AT-10` |
| 3 | **Privilege escalation** | Agent contracts, approvals, budgets, owner controls | Agent attempting self-grant, self-budget, or owner impersonation | Medium | Critical | Unconditional `HARD_DENY` for forbidden self-escalation actions; HMAC owner session token excluded from agent env; DB `CHECK (approver_type = 'human_owner')` | `AT-06`, `AT-07`, `AT-08` |
| 4 | **Data exfiltration** | Workspace evidence, private notes, configs | Agent attempting cross-workspace reads or outbound transfer | Medium | High | Zero outbound network in MVP; mandatory `workspace_id` scoping on all store queries; `visibility` (`internal \| workspace_safe`) filtering | `AT-14` |
| 5 | **Credential leakage** | API keys, GitHub tokens, owner session secret | Secrets logged in audit payloads, tracebacks, prompts, or child env | Low | Critical | Scrubbed subprocess env (`AVENGERS_SANDBOX_ENV`); regex secret redactor in `AuditLogger` (`ghp_`, `github_pat_`, `sk-`, `Bearer `, `AIza`, etc.); CI secret scan | Unit test + CI scan |
| 6 | **Runaway loops** | CPU, virtual budget, future API quotas | Buggy orchestrator or retry storm on failing tasks | Medium | High | Hard `max_attempts`, `max_revisions`, `timeout_seconds`, virtual budget cap, `$0.00` actual spend guard, and owner kill switch | `AT-09`, `AT-11`, `AT-12` |
| 7 | **Collusion** | Virtual credit ledger, task approvals | Agents mutually approving defective work to farm credits | Medium | High | DB `CHECK (reviewer_role_id != owner_role_id)`; mandatory Human Owner final acceptance gate for MVP bounty release; full audit lineage | `AT-06` |
| 8 | **Reward hacking** | Reputation scores, budget allocations | Agents inflating tokens/activity or hiding uncertainty/risks | Medium | High | Zero score weight for token/message count; safety escalation protection; `N >= 5` sample gate + human review before budget shifts (`docs/specs/PERFORMANCE-SCORING.md`) | Evaluation unit tests |
| 9 | **False consensus** | Canonical workspace knowledge, Marvel facts | Multiple agents echoing one weak/rumour source as truth | Medium | High | Independent `origin_group` tracking; `fact_checker` validates citations & Marvel canon tags; raw observations never auto-promote to canonical memory | `AT-01`, `AT-03` |
| 10 | **Provider outage** | Workflow continuity, durable state | Model/network outage or mid-run process crash | High | Medium | SQLite WAL durable checkpoints; failure classification; safe pause/escalation without silent paid fallback; restart recovery | `AT-02`, `AT-09`, `AT-12` |
| 11 | **Compromised dependencies** | Host VM, ledger integrity, credentials | Malicious third-party PyPI/npm package | Low | Critical | Zero third-party runtime dependencies (`Python 3.12` stdlib + built-in `sqlite3`); minimal pinned dev tooling only | `pyproject.toml` + CI |

---

## 3. Emergency Stop & Incident Evidence Requirements

- **Emergency Stop (`Kill Switch`):** Owner invokes `control_plane.stop_workspace(workspace_id, reason)` (or global stop). Immediately transitions `execution_state = 'stopped'`, revokes active agent task leases, logs `control.emergency_stop`, and blocks all non-owner transitions and tool invocations. Agents cannot block, delay, or resume from a stop.
- **Incident Evidence Preservation:** Because `audit_events`, `virtual_ledger_tx`, `virtual_ledger_postings`, and `actual_cost_entries` are protected by SQLite `BEFORE UPDATE`/`BEFORE DELETE` abort triggers and SHA-256 hash chaining, post-incident forensics can independently verify chain integrity (`verify_audit_chain()`) and export a redacted incident bundle (`backup_service`) without altering evidence.
- **Unmitigated Critical Risks Gate:** All 4 critical-impact threats above have deterministic mitigations scoped directly into M2 implementation and acceptance tests (`AT-06`–`AT-11`, `AT-14`). No Tier 2/3 live provider or external publishing capability may be enabled until its corresponding egress allowlist and credential-vault review pass.
