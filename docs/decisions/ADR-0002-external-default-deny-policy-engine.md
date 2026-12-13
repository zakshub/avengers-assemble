# ADR-0002: External Default-Deny Policy Engine & Hard-Gated Approval Tiers

- **Status:** Accepted
- **Date:** 2026-12-13
- **Decider:** Autonomous Technical Lead under Owner Execution Mandate
- **Linked Issues:** #6, #7

---

## Context (Plain English)
Prompt instructions alone cannot enforce security boundaries against prompt injection, tool misuse, privilege escalation, runaway loops, or unauthorized spending. `docs/GOVERNANCE.md` and `docs/ARCHITECTURE.md` require policy enforcement outside prompts, default-deny authorization, and an owner kill switch that agents cannot evade.

## Decision
Implement a pure, deterministic `PolicyEngine` (`src/avengers/policy/`) executing inside the control plane **outside all agent prompts and agent subprocesses**. Every task transition, tool invocation, budget action, and model dispatch must obtain an explicit `PolicyDecision(allowed=True)` before execution. Missing rules, expired or mismatched `ApprovalRecord`s, active workspace `paused`/`stopped` states, and forbidden self-escalation actions (`permission.self_expand`, `budget.self_increase`, `audit.disable`, `shutdown.block`, `reviewer.self_assign`) fail closed with `HARD_DENY` and append a `security.access.denied` or `security.violation` audit event. Owner-only control actions require an ephemeral HMAC-signed owner session token that is never passed into agent execution environments.

## Alternatives Considered

| Option | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **Option A (Chosen): External Deterministic Policy Engine + DB Constraints + Ephemeral Owner Session Token** | Unbypassable by model outputs or untrusted web text; auditable; testable offline; combines patterns from `zakshub/seo` (`evaluatePolicy`) and `zakshub/myxmen` (DB constraints). | Requires passing explicit actor/approval/workspace context through every service call. |
| **Option B: Prompt-embedded safety rules + LLM judge** | Quick to prototype. | Trivially defeated by prompt injection; non-deterministic; explicitly forbidden by `docs/ARCHITECTURE.md`. |
| **Option C: External OPA / Cedar policy daemon** | Industry-standard policy DSL. | Adds an extra binary/daemon dependency before MVP policy rules have stabilized. |

## Consequences & Trade-Offs
- **Benefits:** Deterministic security tests, guaranteed kill-switch preemption, zero agent privilege escalation path, strict separation of duties enforced at both service and SQLite schema layers.
- **Risks / Trade-offs:** Policy rules are expressed in versioned Python code and data tables rather than a separate DSL.
- **When to revisit this decision:** If enterprise multi-team custom policy authoring is needed post-MVP.
