# Zakshub Repository Reuse Policy

## Rule

Before implementing a capability, inspect the Zakshub repositories that plausibly own it. Reuse a capability only when it is relevant, compatible, maintainable and permitted. Do not merge unrelated repositories or copy whole systems into Avengers Assemble.

## Known capability references

| Repository | Potential reuse | Boundary |
|---|---|---|
| [project-os](https://github.com/zakshub/project-os) | Project lifecycle, issue standards, Antigravity delivery rules and templates | Canonical shared process; reference it rather than duplicating its manual |
| [seo](https://github.com/zakshub/seo) | Web venture research, evidence collection, approval gates and SEO business workflows | Separate autonomous web venture product; inspect interfaces before integration |
| [designer](https://github.com/zakshub/designer) | UX judgment, design evidence, review and design intelligence | Canonical design resource; do not modify without explicit approval |
| [studio](https://github.com/zakshub/studio) | Image generation, editing, production planning, visual quality control and provenance | Canonical image production resource; do not duplicate its production brain |
| [agent48](https://github.com/zakshub/agent48) | Potential agent runtime, messaging or orchestration patterns | Inspect current implementation and constraints before considering reuse |

This is an initial shortlist, not a complete organization audit or an assertion that these capabilities are integration ready.

## Reuse decision checklist

Before reuse, record:
1. Capability needed and user outcome.
2. Candidate repository and exact files, APIs or service boundary.
3. License, ownership, visibility and permission constraints.
4. Technical compatibility and dependency cost.
5. Runtime coupling, security and data boundaries.
6. Whether reference, package, API integration or selective adaptation is best.
7. Maintenance owner and versioning strategy.

## Preferred integration order

1. Reuse a documented external API or stable package.
2. Reuse a separately deployable service through a documented interface.
3. Reuse a small compatible module with clear provenance and tests.
4. Use a documented design pattern or process reference.
5. Build a new local capability when no suitable reusable implementation exists.

Avoid copying code merely because it exists. Avoid creating cross repository dependencies without a clear operational benefit.

## Protected repositories

Treat designer and studio as canonical protected resources under Project OS policy. Read and reference them as permitted. Do not modify them without explicit owner approval.

---

## Verified Reuse Audit (2026-12-13 — Issue #8)

All inspections were strictly read-only. No other repository was modified. Every inspected `zakshub/*` repository currently reports `licenseInfo: null` (no root `LICENSE` file; internal owner-owned repositories).

### Core shortlist decisions

| Repository | Inspected Exact Paths / Interfaces | Protection & Compatibility | Classification | Integration Boundary |
|---|---|---|---|---|
| [zakshub/project-os](https://github.com/zakshub/project-os) | `antigravity/OPERATING_INSTRUCTIONS.md`, `procedures/github-projects-guide.md`, `standards/issue-creation-standards.md`, `standards/decision-records-and-risks.md`, `templates/docs/ADR-template.md`, `templates/github/PULL_REQUEST_TEMPLATE.md`, `templates/workflows/python-ci.yml` | Canonical process standard; zero runtime coupling | **Reference Only** (+ selective template adaptation) | Link canonical standards; adopt `.github/PULL_REQUEST_TEMPLATE.md`, ADR format, and CI starter; never copy full manual. |
| [zakshub/seo](https://github.com/zakshub/seo) | `packages/contracts/src/policy.ts` (`evaluatePolicy`, `hardGated`), `packages/contracts/src/workflow.ts` (`canTransition`, `assertEvidence`), `packages/db/migrations/0001_foundation.sql` (`workspaces`, `idempotency_key`, `approval_requests`, `outbox_events`), `docs/DECISIONS/0003-approval-hard-gates.md` | Separate TypeScript + NestJS + Temporal + Postgres + Redis stack | **Reference Only (MVP)**; **Optional API/Service Integration (Phase 8+)** | Do not import packages or require Temporal/Postgres for MVP. Adapt pure-function hard-gate policy and workspace-scoped idempotency patterns locally. |
| [zakshub/designer](https://github.com/zakshub/designer) | `constitution/evidence-policy.md`, `schemas/common.schema.json`, `docs/architecture/ADR-002-executable-backend.md` | **PROTECTED** (Python + SQLite) | **Reference Only (Protected)** | Read-only standard for origin-group evidence corroboration, fixture-vs-live DB rejection, and future UX review. Never modify. |
| [zakshub/studio](https://github.com/zakshub/studio) | `backend/state-machines/task-lifecycle.md`, `backend/events/audit-event-model.md`, `architecture/privacy-trade-secret-boundary.md` | **PROTECTED** | **Reference Only (Protected)**; **Future API Boundary** post-MVP | Adopt append-only transition events and `internal` vs `workspace_safe` audit visibility. Never duplicate or modify Studio. |
| [zakshub/agent48](https://github.com/zakshub/agent48) | **Blocked:** `gh repo view` and `gh api repos/zakshub/agent48` returned `HTTP 403 Resource not accessible by integration`. Absent from `project-os/portfolio/repository-inventory.md`. | Private unattached or non-existent | **Not Reusable (Blocked Pending Owner Clarification)** | Do not wait on `agent48` for MVP; build core runtime cleanly inside `avengers-assemble`. |

### Additional Zakshub repositories inspected for specific MVP needs

| Repository | Inspected Exact Paths | Classification | Integration Boundary |
|---|---|---|---|
| [zakshub/myxmen](https://github.com/zakshub/myxmen) | `docs/architecture/DECISION_LOG.md` (ADR-001..004), `src/myxmen/domain/governance.py`, `src/myxmen/services/audit_service.py` | **Reference Only (Pattern Adaptation)** | Keep repositories strictly separate (`myxmen` has no virtual agent economy or multi-venture workspace engine). Adapt Python stdlib + SQLite WAL + DB `CHECK (reviewer != owner)` + hash-chained audit + honest execution-mode tagging patterns. |
| [zakshub/taxbot](https://github.com/zakshub/taxbot) | `taxbot/ledger.py`, `taxbot/money.py`, `taxbot/database.py` | **Reference Only (Pattern Adaptation)** | Adapt exact-integer (zero-float) double-entry posting balance (`SUM == 0`), `IdempotencyConflictError`, and compensating reversal patterns for `src/avengers/ledger/`. |
| [zakshub/zis](https://github.com/zakshub/zis) | `schemas/EvidenceRecord.schema.json`, `docs/architecture/M7_OBSERVATION_LEDGER.md` | **Reference Only (Pattern Adaptation)** | Adapt Observation → Reviewed Evidence → Promoted Memory boundary and `supersedes`/`valid_until` provenance chain. |
| [zakshub/zaxterlab](https://github.com/zakshub/zaxterlab) | `zaxterlab/security/guard.py`, `zaxterlab/engine/auditor.py` | **Reference Only (Pattern Adaptation with Hardening)** | Adapt fail-closed `$0.00` spend guard concept, replacing `float` arithmetic with exact integer `amount_micros`. |
| [zakshub/zedcu](https://github.com/zakshub/zedcu) | `docs/COST_POLICY.md` | **Reference Only (Pattern Adaptation)** | Adapt allowlist-only model routing, fail-closed ambiguous pricing, and zero silent paid fallback in `ModelGateway`. |

