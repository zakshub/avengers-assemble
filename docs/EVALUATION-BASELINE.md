# MVP Evaluation Baseline Report (Controlled Marvel Research Workflow)

- **Status:** Tested (Controlled Offline Baseline — Not Deployed, No Live Providers)
- **Date:** 2026-12-13
- **Linked Issue:** #17
- **Execution Mode:** `deterministic_local` + `is_synthetic_baseline = true`
- **Actual Financial Expenditure:** **`$0.00` (`0` micro-USD)**

> **Honesty Disclosure:** This baseline validates the governed workforce engine, task state machine, evidence provenance, dual ledgers, policy controls, and audit reconstruction using synthetic Marvel fixtures (`CONTROLLED_MARVEL_SOURCES`) and the local deterministic rule engine (`local_deterministic/rule_engine_v1`). No live LLM (GPT, Claude, Gemini) or external web API was invoked.

---

## 1. Commands Executed

```bash
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_baseline_run.sqlite3 init
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_baseline_run.sqlite3 run-demo
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_baseline_run.sqlite3 audit-verify
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_baseline_run.sqlite3 reconstruct --workspace <ws_id> --task <task_id>
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_baseline_run.sqlite3 status
```

---

## 2. Measured Baseline Results

| Metric | Measured Result | Notes |
|---|---|---|
| DB init & 4 contract registrations | `497.0 ms` | SQLite 3 WAL schema v1; 4 active contracts (`orchestrator@v1`, `market_researcher@v1`, `specialist_analyst@v1`, `fact_checker@v1`) |
| Full 3-task research workflow duration | `901.1 ms` | Goal → WorkPlan → Approval → T1 Research → T2 Analysis → T3 Fact Check → Human Accept → Settlement |
| Tasks completed (`closed`) | `3 / 3` (`100%`) | `research.gather`, `analysis.synthesize`, `audit.fact_check` |
| Fact Checker verdict | `pass` | Verified 3 provenance-tagged items (2 `official_announcement` across 2 origin groups, 1 `rumour` properly separated) |
| Virtual Credit Ledger trial balance | `0` credits | `treasury_pool=-500`, `workspace_budget=190`, `operating_sink=10`, `task_escrow=0`, `agent:market_researcher=100`, `agent:specialist_analyst=100`, `agent:fact_checker=100` (`non_monetary=1`) |
| Actual Cost Ledger total | `0` micros (`$0.00`) | Physically separate `actual_cost_entries` table |
| Audit chain integrity (`audit-verify`) | `valid = true` (`53` events, `broken_seq = null`) | SHA-256 hash chain unbroken across all 53 events |
| Single-task audit reconstruction (`T1`) | `16` ordered events | Full lifecycle from `task.proposed` → `bounty_escrow` → `evidence.recorded` (×3) → `bounty_release` → `task.closed` → `evaluation.recorded` |
| Budget reallocation eligibility (`N >= 5` gate) | `false` (`sample_size = 1`) | Correctly withheld until `N >= 5` independent reviewed runs |

---

## 3. Automated Verification Suite Summary

- `ruff check src tests` → **All checks passed**
- `mypy src/avengers` (`strict = true`) → **Success: no issues found in 32 source files**
- `python3 -m compileall -q src tests` → **Passed**
- `PYTHONPATH=src pytest -v` → **22 passed in 13.69s** (including all 14 acceptance cases `AT-01`–`AT-14`, unit, security, evaluation anti-gaming, CLI, and local authenticated HTTP Control Plane tests)

---

## 5. M4 Multi-Workspace Evaluation (`N = 5`, Marvel + Non-Marvel B2B SaaS — Issue #25)

Command executed:
```bash
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_n5_eval.sqlite3 eval-suite
```

| Metric | Measured Result | Notes |
|---|---|---|
| Workspaces exercised | `2` (`marvel_media` + `generic_business` B2B SaaS) | Proves core engine is venture-agnostic and not hardcoded to Marvel |
| Scenarios completed (`closed`) | `5 / 5` (`15` specialist tasks + `2` revision loops) | All specialist workers executed inside isolated `python3 -I` OS subprocesses (`TB-2`) |
| Total wall-clock elapsed time | `4872.2 ms` (`~974 ms / scenario`) | Includes full SQLite WAL commits and subprocess isolation overhead |
| Injected uncited defects caught | `2 / 2` (`100%`) | Fact Checker emitted `needs_revision` + `correction_criteria`; escrows held until fixed |
| Cross-workspace read isolation | Blocked (`workspace_isolation_violation`) | B2B analyst denied read access to Marvel evidence |
| `N >= 5` budget-review eligibility | `true` (`sample_size = 5`, composite `100/100`) | Satisfies minimum-sample anti-gaming threshold (`docs/specs/PERFORMANCE-SCORING.md`) |
| Virtual Credit trial balances | `0` (`marvel_media`), `0` (`generic_business`) | Exact double-entry integer conservation (`non_monetary = 1`) |
| Actual expenditure | `0` micros (`$0.00`) | Physically separate `actual_cost_entries` table |
| Audit chain integrity | `valid = true` (`217` hash-chained events) | Zero broken links |

---

## 6. Readiness & Next Evidence-Based Expansion Gate (Phase 8)

Do **not** expand to the deferred 4 roles (`operations_manager`, dedicated `seo_strategist`, `editorial_strategist`, `analytics_agent`) or enable live paid providers until:
1. Human owner confirms [Issue #1](https://github.com/zakshub/avengers-assemble/issues/1) (Constitution & Scope) and clarifies `zakshub/agent48`.
2. If live LLM comparison (GPT / Claude / Gemini) is desired, owner provides explicit credentials (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, or `OPENROUTER_API_KEY` for `:free` routes), verified route pricing allowlist, and a Tier 2 `ApprovalRecord` with a hard `max_cost_micros` cap.
3. Live-source runs replace synthetic baseline fixtures in a `workspace_mode = 'live'` workspace.
