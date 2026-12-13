# ADR-0005: Multi-Workspace Isolation & Governed Evidence Provenance

- **Status:** Accepted
- **Date:** 2026-12-13
- **Decider:** Autonomous Technical Lead under Owner Execution Mandate
- **Linked Issues:** #1, #2, #9

---

## Context (Plain English)
The first business environment is a Marvel-focused content and discovery venture, but `docs/PROJECT-CONSTITUTION.md` mandates that the workforce engine remain venture-agnostic and reusable across businesses. Additionally, Marvel claims require strict canon/rumour classification, copyright respect, and separation of unreviewed observations from canonical workspace memory.

## Decision
1. **Strict Workspace Partitioning:** Every domain entity (`tasks`, `evidence_items`, `virtual_accounts`, `virtual_budgets`, `actual_cost_entries`, `approval_records`, `audit_events`, `evaluations`) carries a mandatory `workspace_id`. All store queries and policy checks require a matching `workspace_id`; cross-workspace reads or writes are denied and logged.
2. **Pluggable Domain Profiles:** Domain-specific taxonomies (such as Marvel's `official_announcement`, `released_mcu`, `comics_canon`, `adaptation`, `theory`, `rumour`, `unverified_leak` classifications and copyright guardrails) live in workspace configuration (`domain_profile`), never hardcoded into the core orchestrator or ledger.
3. **3-Stage Evidence Lifecycle:** Adapting `zakshub/zis` and `zakshub/designer`, captured observations start as `draft`, require independent origin-group tracking + SHA-256 integrity hash + Fact Checker verification to reach `verified`, and require explicit human approval to promote into durable canonical `workspace_memory`. Synthetic test fixtures (`is_synthetic = 1`) are rejected by live workspaces (`workspace_mode = 'live'`).

## Alternatives Considered

| Option | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **Option A (Chosen): Mandatory `workspace_id` isolation + pluggable `domain_profile` + 3-stage evidence promotion** | Proves multi-business reuse immediately; enforces Marvel canon and copyright safety cleanly; blocks false consensus. | Slightly richer evidence metadata required on submission. |
| **Option B: Hardcode Marvel schemas directly into core tables** | Slightly fewer config fields. | Violates `docs/PROJECT-CONSTITUTION.md` explicit non-goal ("A Marvel only architecture"). |
| **Option C: Separate SQLite database per workspace** | Physical file isolation. | Complicates portfolio-level cross-workspace reporting and global emergency stop controls; still available as a deployment choice per DB path. |

## Consequences & Trade-Offs
- **Benefits:** Core workforce platform runs identical code for Marvel media research or any future B2B/SaaS/e-commerce workspace; unverified rumours cannot silently corrupt canonical knowledge.
- **Risks / Trade-offs:** Every repository query must enforce `WHERE workspace_id = ?` (verified by acceptance test `AT-14`).
- **When to revisit this decision:** If regulatory multi-tenancy requires physical per-tenant database encryption keys in Phase 8+.
