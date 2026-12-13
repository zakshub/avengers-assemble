# ADR-0001: Python 3.12 Modular Monolith + SQLite WAL for MVP Vertical Slice

- **Status:** Accepted (Reversible MVP Baseline)
- **Date:** 2026-12-13
- **Decider:** Autonomous Technical Lead under Owner Execution Mandate (reversible technical decision; subject to owner review)
- **Linked Issues:** #9, #12

---

## Context (Plain English)
Avengers Assemble needs a minimal, durable, testable architecture for its first vertical slice (a human-approved research workflow with policy enforcement, evidence provenance, dual ledgers, and audit logging) at `$0.00` operational spend and minimal supply-chain risk.

## Decision
Implement the MVP as a **Modular Monolith in Python 3.12** (`src/avengers/`) backed by **SQLite 3 in WAL mode** with **zero mandatory third-party runtime dependencies** (`sqlite3`, `http.server`, `json`, `hashlib`, `hmac`, `secrets`, `subprocess`, `unittest`/`pytest` for dev testing). Internal subsystems (`storage`, `audit`, `control_plane`, `policy`, `ledger`, `evidence`, `gateway`, `orchestrator`, `agents`, `evaluation`, `api`, `cli`) are separated by explicit Python protocols and typed contracts so storage or worker execution can migrate to PostgreSQL and distributed workers in Phase 8 without rewriting domain rules.

## Alternatives Considered

| Option | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **Option A (Chosen): Python 3.12 Modular Monolith + SQLite WAL (stdlib runtime)** | Zero runtime dependency supply-chain surface; Python 3.12 & SQLite 3.50 preinstalled; ACID transactions with `FOREIGN KEY`, `CHECK`, and immutability triggers; `$0.00` local execution; proven across `zakshub/myxmen`, `zakshub/taxbot`, `zakshub/zis`, `zakshub/designer`. | Single-writer concurrency ceiling for high-throughput multi-tenant cloud workloads (not required for MVP). |
| **Option B: TypeScript Modular Monolith (Node 22 + pnpm + Zod + SQLite/Postgres)** | Strong static typing & Zod runtime validation; aligns with `zakshub/seo`. | Larger dependency tree (`node_modules` supply-chain surface); native SQLite compilation or Docker Postgres overhead for local testing. |
| **Option C: Distributed Microservices + Temporal + Postgres + Redis** | Horizontal scaling and Temporal replay out of the box. | Severe premature operational complexity for Phase 6 MVP; violates Constitution non-goal of validating a small controlled team first. |

## Consequences & Trade-Offs
- **Benefits:** Instant offline execution, zero infra cost, strict database-enforced invariants (`reviewer != author`, immutable append-only audit & ledger tables), deterministic crash-recovery tests, minimal attack surface.
- **Risks / Trade-offs:** No multi-host horizontal scaling in MVP; HTTP control plane uses local `ThreadingHTTPServer` bound to `127.0.0.1` only.
- **When to revisit this decision:** Phase 8, if measured multi-user concurrency or distributed cloud execution exceeds SQLite single-writer capacity and the owner approves hosting infrastructure.
