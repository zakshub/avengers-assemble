# ADR-0004: Provider-Neutral Model Gateway, Fail-Closed $0.00 Spend Guard & Honest Execution Modes

- **Status:** Accepted
- **Date:** 2026-12-13
- **Decider:** Autonomous Technical Lead under Owner Execution Mandate
- **Linked Issues:** #9

---

## Context (Plain English)
Avengers Assemble must remain provider-neutral (supporting future GPT, Claude, and Gemini comparisons when approved), enforce a hard `$0.00` default paid spend boundary, and never silently substitute fake/simulated outputs for live integrations.

## Decision
Route all model and agent reasoning invocations through a single `ModelGateway` (`src/avengers/gateway/`) that tags every run with an explicit, persisted `execution_mode`:
- `manual`: human-supplied structured JSON matching the role contract.
- `deterministic_local`: real rule-based Python processing (e.g., citation, hash, canon, and conflict auditing) with `$0.00` actual cost.
- `fixture_replay`: explicitly marked `is_synthetic = true` deterministic test/demo replay, rejected in live workspaces.
- `live_provider`: **disabled by default**; requires an allowlisted `(provider, model)` entry, verified pricing metadata, an explicit owner `ApprovalRecord` for any projected `cost_micros > 0`, and post-flight cost verification. Ambiguous pricing, unallowlisted models, or exhausted free quotas fail closed (pause/escalate) and **never** fall back to a paid route (adapting `zakshub/zedcu`'s `COST_POLICY.md`).

## Alternatives Considered

| Option | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **Option A (Chosen): Explicit 4-mode ModelGateway with fail-closed $0.00 guard and pluggable provider adapters** | Honest provenance; `$0.00` verified offline testing; ready for side-by-side GPT/Claude/Gemini comparison once owner approves credentials/budgets. | Requires explicit adapter wiring before live LLM calls. |
| **Option B: Direct vendor SDK calls inside agent classes** | Faster for single-vendor demos. | Couples workflows to one vendor; bypasses centralized spend/usage capture; violates `docs/ARCHITECTURE.md`. |
| **Option C: Auto-mocking missing API keys silently** | Tests never fail on missing keys. | Explicitly forbidden by `AGENTS.md` ("Never silently substitute a mock for a live integration"). |

## Consequences & Trade-Offs
- **Benefits:** Clean provider benchmarking (competition runs compare independent adapters against identical rubrics), zero risk of surprise API bills, full cost provenance.
- **Risks / Trade-offs:** Live LLM execution requires explicit owner setup of credentials and budget approval in a later step.
- **When to revisit this decision:** When adding the first owner-approved live provider integration (OpenAI / Anthropic / Gemini / free-tier router).
