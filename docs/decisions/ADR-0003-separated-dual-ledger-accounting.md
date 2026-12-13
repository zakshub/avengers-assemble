# ADR-0003: Separated Dual-Ledger Accounting (Integer Virtual Credits vs. Micro-USD Actual Costs)

- **Status:** Accepted
- **Date:** 2026-12-13
- **Decider:** Autonomous Technical Lead under Owner Execution Mandate
- **Linked Issues:** #4

---

## Context (Plain English)
`docs/AGENT-ECONOMY.md` requires simulating resource allocation and bounties with internal virtual credits while recording real infrastructure/API costs separately, with zero possibility of confusing virtual credits with cash or losing accounting precision.

## Decision
Maintain **two physically separate SQLite table families** using exact integer arithmetic only (no floating-point values, adapting `zakshub/taxbot`'s zero-float double-entry discipline):
1. **Virtual Credit Ledger** (`virtual_accounts`, `virtual_budgets`, `virtual_ledger_tx`, `virtual_ledger_postings`): stores integer `credits` with a schema-enforced `non_monetary = 1` invariant, balanced double-entry postings (`SUM(signed_credits) == 0` per transaction), idempotency keys, and SQLite triggers forbidding `UPDATE` or `DELETE`. Corrections use compensating transactions (`reverses_tx_id`).
2. **Actual Cost Ledger** (`actual_cost_entries`): append-only table storing exact integer `amount_micros` (1 USD = `1_000_000` micros), `currency`, `provider`, `model`, `execution_mode`, `operation`, `usage_json`, `pricing_verified`, and `approval_id`. No query or calculation may combine `credits` and `amount_micros`.

## Alternatives Considered

| Option | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **Option A (Chosen): Two physical table families, integer double-entry virtual credits + integer micro-USD actual costs** | Zero float rounding drift; impossible to commingle balances; full auditability and compensating reversals; enforces `non_monetary = 1`. | Slightly more verbose posting creation compared to single-column balance updates. |
| **Option B: Single ledger table with currency column (`VIRTUAL` vs `USD`)** | Fewer tables. | High risk of accidental `SUM(amount)` commingling; violates spirit of strict separation in `docs/AGENT-ECONOMY.md`. |
| **Option C: Floating-point spend counters (as seen in `zakshub/zaxterlab`)** | Simpler literals. | Accumulates IEEE-754 rounding drift over thousands of micro-transactions. |

## Consequences & Trade-Offs
- **Benefits:** Mathematically verifiable trial balance (`SUM == 0`), exact micro-dollar spend tracking, tamper-resistant append-only triggers.
- **Risks / Trade-offs:** Balances are computed from postings (or verified against postings), requiring indexed account queries.
- **When to revisit this decision:** Only if multi-currency real billing requires minor-unit precision beyond 6 decimal places.
