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

## 6. M6 Live Google Gemini API 4-Agent Verification (Free Tier `$0.00` — Issue #35)

- **Status:** Tested (Live Google Gemini API Free Tier — Not Deployed, Zero Paid Billing)
- **Date:** 2026-12-14
- **Provider Lock:** `gemini` exclusive (`generativelanguage.googleapis.com` only; OpenAI, Anthropic, OpenRouter hard-blocked)
- **Billing Disclosure:** Google AI Pro consumer subscription and Google AI Studio Gemini API billing are separate; executed strictly on **Free Tier (`$0.00`)** with Google Cloud Billing NOT activated.

Commands executed:
```bash
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_live_verify.sqlite3 init
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_live_verify.sqlite3 gemini-status
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_live_verify.sqlite3 run-gemini
PYTHONPATH=src python3 -m avengers --db /tmp/avengers_live_verify.sqlite3 audit-verify
AVENGERS_RUN_LIVE_GEMINI_TESTS=1 PYTHONPATH=src pytest -v --tb=short
```

### Per-Agent Real Gemini API Call Results (`run-gemini`)

| Agent Role | Configured Model (Env Var) | Returned `model_version` | Live `response_id` | Input Tokens | Output Tokens | Thoughts Tokens | Total Tokens | Latency | Actual Cost |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `orchestrator` | `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_ORCHESTRATOR`) | `gemini-4-hydrogen` | `aDoga9HYH-HfjrEP2ZCQqA4` | `651` | `340` | `320` | `1,311` | `3,720 ms` | `$0.00` (`0` micros) |
| `market_researcher` | `gemini-3.5-flash-lite` (`AVENGERS_GEMINI_MODEL_RESEARCHER`) | `gemini-3.5-flash-lite` | `bDoga4WqFbyX_uMPnr7nqA4` | `1,261` | `502` | `0` | `1,763` | `1,880 ms` | `$0.00` (`0` micros) |
| `specialist_analyst` | `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_ANALYST`) | `gemini-4-hydrogen` | `bjoga5_JE_3S39IPpqGOuAQ` | `1,396` | `535` | `535` | `2,466` | `4,351 ms` | `$0.00` (`0` micros) |
| `fact_checker` | `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_FACT_CHECKER`) | `gemini-4-hydrogen` | `cjoga9bXL7jR_uMPhYqf8QQ` | `2,418` | `334` | `467` | `3,219` | `4,821 ms` | `$0.00` (`0` micros) |
| **Total (4 agents)** | **Gemini Exclusive (`free_tier`)** | — | **4 live responses** | **`5,726`** | **`1,711`** | **`1,322`** | **`8,759`** | **`~14.8 s`** | **`$0.00` (`0` micros)** |

### Governance, Ledger & Security Verification

| Metric | Measured Result | Notes |
|---|---|---|
| Fact Checker verdict | `pass` | Audited real Gemini research/analysis outputs against SHA-256 hashed public Marvel sources (`LIVE_PUBLIC_MARVEL_SOURCES`) |
| Virtual Credit Ledger trial balance | `0` credits | `workspace_budget=200`, `agent:market_researcher=100`, `agent:specialist_analyst=120`, `agent:fact_checker=80` (`non_monetary = 1`) |
| Actual Cost Ledger total | `0` micros (`$0.00`) | Recorded in `actual_cost_entries` (`billing_tier = 'free_tier'`) with full token & `response_id` provenance |
| Audit chain integrity (`audit-verify`) | `valid = true` (`54` events, `broken_seq = null`) | SHA-256 hash chain unbroken; zero secrets in audit log |
| Full automated + live test suite | **38 / 38 passed** (`49.55s`) | Includes 36 offline tests + `test_live_gemini_four_agent_workforce_end_to_end` + `test_live_gemini_failed_requests_are_reported_cleanly` |
| Static verification | `ruff format --check` (50 files), `ruff check`, `mypy` strict (39 files), `compileall` | All passed with zero errors |

---

## 7. Readiness & Next Evidence-Based Expansion Gate (Phase 8)

Do **not** expand to the deferred 4 roles (`operations_manager`, dedicated `seo_strategist`, `editorial_strategist`, `analytics_agent`) or activate paid billing until:
1. Human owner confirms [Issue #1](https://github.com/zakshub/avengers-assemble/issues/1) (Constitution & Scope) and clarifies `zakshub/agent48`.
2. If Free Tier Gemini quota is exceeded or paid-only Gemini models (`gemini-4-carbon`, `gemini-4-neon`) are needed, human owner explicitly authorizes paid Google Cloud Billing (`AVENGERS_GEMINI_BILLING_TIER=paid_tier` + `AVENGERS_ALLOW_PAID_BILLING=true`) with a hard `max_cost_micros` cap.
3. Any future external publishing or production deployment remains human-approved.
