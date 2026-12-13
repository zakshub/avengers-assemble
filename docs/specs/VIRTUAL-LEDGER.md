# Virtual Credit Ledger and Actual Cost Ledger Specification

- **Status:** Specified (target for M2 implementation)
- **Linked Issue:** #4
- **References:** `docs/AGENT-ECONOMY.md`, `docs/decisions/ADR-0003-separated-dual-ledger-accounting.md`

---

## 1. Fundamental Separation Rules

1. **Zero Cash Value:** Virtual credits (`credits`, integer) are internal simulation units. Every virtual account and transaction carries a database-checked `non_monetary = 1` flag. Credits cannot be redeemed, converted to fiat/crypto, or transferred outside the simulation.
2. **Physical Table Separation:** Real expenditure lives in an entirely separate `actual_cost_entries` table using exact integer `amount_micros` (`1 USD = 1,000,000 micros`) and `currency`. No query or function may sum or compare virtual credits and real currency in a single balance.
3. **Append-Only Immutability:** SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers raise `ABORT` on `virtual_ledger_tx`, `virtual_ledger_postings`, and `actual_cost_entries`. Errors are corrected solely by posting a new compensating transaction (`reverses_tx_id`).
4. **Double-Entry Balance Invariant:** Every virtual ledger transaction must contain at least 2 postings whose signed integer `amount_credits` sum to exactly `0`.
5. **No Self-Budgeting:** Only `human_owner` (with an authenticated owner session and `ApprovalRecord`) may create or increase a `virtual_budget` or transfer credits out of `treasury_pool`. Any agent call to `budget.allocate` or `budget.increase` is `HARD_DENY` and logged.

---

## 2. Virtual Ledger Data Model

- **`virtual_accounts`**: `id`, `workspace_id`, `account_code` (e.g. `treasury_pool`, `workspace_budget`, `task_escrow`, `operating_sink`, `agent:market_researcher`), `account_type` (`treasury | budget | escrow | agent | sink`), `non_monetary INTEGER NOT NULL DEFAULT 1 CHECK (non_monetary = 1)`.
- **`virtual_budgets`**: `id`, `workspace_id`, `scope_type` (`workspace | role | goal`), `scope_id`, `owner_id` (must be human owner), `limit_credits INTEGER NOT NULL CHECK (limit_credits >= 0)`, `period` (`fixed | monthly | goal`), `approval_id`, `expires_at`, `active`.
- **`virtual_ledger_tx`**: `id`, `workspace_id`, `idempotency_key`, `tx_type` (`budget_allocation | bounty_escrow | bounty_release | collaboration_split | operating_charge | correction | cancellation_refund`), `task_id`, `approval_id`, `reverses_tx_id`, `actor_id`, `memo`, `non_monetary INTEGER NOT NULL DEFAULT 1 CHECK (non_monetary = 1)`, `created_at`.
- **`virtual_ledger_postings`**: `id`, `tx_id`, `workspace_id`, `account_id`, `amount_credits INTEGER NOT NULL CHECK (amount_credits != 0)`.

---

## 3. Actual Cost Ledger Data Model (Separate Real Expenditure)

- **`actual_cost_entries`**: `id`, `workspace_id`, `task_id`, `run_id`, `provider`, `model`, `execution_mode` (`manual | deterministic_local | fixture_replay | live_provider`), `operation`, `input_tokens`, `output_tokens`, `currency` (`USD`), `amount_micros INTEGER NOT NULL CHECK (amount_micros >= 0)`, `pricing_verified INTEGER NOT NULL CHECK (pricing_verified IN (0, 1))`, `approval_id`, `recorded_at`.
- Default spending ceiling is `0` micros (`$0.00`). Recording or projecting `amount_micros > 0` without a valid unexpired Tier 2 `approval_id` fails closed.

---

## 4. Worked Virtual Ledger Transaction Examples

All examples operate inside one workspace (`ws_marvel_01`) with balanced postings (`SUM == 0`):

### Example A: Owner Budget Allocation (`budget_allocation`)
Owner approves `500` virtual credits for Goal `G-01` (`approval_id = appr_001`):
- `treasury_pool`: `-500`
- `workspace_budget`: `+500`
- **Sum:** `0` | **Actual Cost:** `$0.00` (untouched)

### Example B: Task Bounty Escrow on Plan Approval (`bounty_escrow`)
Task `T1` (`market_researcher`) is approved with a `100` credit bounty:
- `workspace_budget`: `-100`
- `task_escrow`: `+100`
- **Sum:** `0`

### Example C: Simulated Operating Cost Charge (`operating_charge`)
Task `T1` incurs a labeled `10` credit simulated resource fee for an execution attempt:
- `workspace_budget`: `-10`
- `operating_sink`: `+10`
- **Sum:** `0`

### Example D: Bounty Release on Human Acceptance (`bounty_release`)
Task `T1` passes Fact Check and Human Acceptance:
- `task_escrow`: `-100`
- `agent:market_researcher`: `+100`
- **Sum:** `0`

### Example E: Compensating Error Correction (`correction`)
If `tx_004` mistakenly over-credited `100` instead of `80`, post a reversal referencing `reverses_tx_id = tx_004`:
- `agent:market_researcher`: `-20`
- `workspace_budget`: `+20`
- **Sum:** `0` (original `tx_004` remains immutable)

### Example F: Task Cancellation Refund (`cancellation_refund`)
Owner cancels approved Task `T2` (`120` credits escrowed):
- `task_escrow`: `-120`
- `workspace_budget`: `+120`
- **Sum:** `0`
