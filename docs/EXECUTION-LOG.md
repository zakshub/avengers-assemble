# Project Execution Log & Technical Debt Register

> Honest, evidence-backed record of progress across the lifecycle stages (`Proposed` → `Specified` → `Implemented` → `Tested` → `Approved` → `Deployed`).

---

## Execution Log

### 2026-12-13 — Session 1: Foundation Onboarding, Projects V2 Board, Reuse Audit & M1 Specs/ADRs

- **Owner Mandate:** Autonomous Project Owner / Technical Lead / Architect / Engineering / QA execution mandate issued for `zakshub/avengers-assemble` within strict `$0.00` spend and governance boundaries.
- **Completed & Verified:**
  1. **Repository & Environment Audit (`verified`):** Audited all 12 foundation docs, 13 commits (`main` at `01661ae`), and runtime toolchain (Python `3.12.16`, SQLite `3.50.6`, Node `22.23.5`, `pytest`, `ruff`, `mypy`, `gh 2.103.3`).
  2. **GitHub Projects V2 Setup (`implemented & GraphQL read-back verified`, Web UI grouping/sorting pending):**
     - Created [Avengers Assemble Project #4](https://github.com/users/zakshub/projects/4) (`PVT_kwHOBZeaaM4BvuEh`, Private), linked `zakshub/avengers-assemble`, configured all 8 fields (`Status`, `Priority`, `Work Type`, `Estimate`, `Risk`, `Phase`, `Owner`, `Approval`), created all 5 views (`Roadmap`, `Board`, `Backlog`, `Architecture and Decisions`, `Risks and Blockers`), and linked/populated all 12 issues (`#1`–`#12`).
     - Verified [Zakshub Portfolio #2](https://github.com/users/zakshub/projects/2) untouched (21 items).
     - Created Milestones `#1`–`#4` (`M0`–`M3`) and 15 Project OS labels; tagged all 12 issues.
  3. **Zakshub Repository Reuse Audit (`specified`):** Read-only inspection of `project-os`, `seo`, `designer` (protected), `studio` (protected), `myxmen`, `taxbot`, `zis`, `zaxterlab`, `zedcu`, `zist`, `mizan`, `khoj`. Documented exact `HTTP 403` blocker on `zakshub/agent48` in `docs/REPOSITORY-REUSE.md`.
  4. **Architecture & Specifications (`specified`, PR #13 merged):** Authored `ADR-0001`–`ADR-0005`, `docs/specs/AGENT-CONTRACTS.md` (`#2`), `TASK-LIFECYCLE.md` (`#3`), `VIRTUAL-LEDGER.md` (`#4`), `PERFORMANCE-SCORING.md` (`#5`), `PERMISSION-MATRIX.md` (`#6`), `THREAT-MODEL.md` (`#7`), `MVP-ACCEPTANCE-TESTS.md` (`#10`), and `docs/RISK_REGISTER.md`.
  5. **M2 Core Store, Audit, Control Plane, Policy & Dual Ledgers (`implemented & tested`, PR #18 merged, closes `#14`):** Zero-external-dependency Python 3.12 + SQLite WAL package (`src/avengers/`), immutability triggers, SHA-256 hash-chained `AuditLogger` with secret redaction, HMAC-signed `OwnerSessionManager` + `ControlPlane` kill switch, external default-deny `PolicyEngine`, exact-integer double-entry `VirtualLedgerService` (`non_monetary=1`), and separate micro-USD `ActualCostLedgerService`.
  6. **M2 Orchestrator, Evidence, ModelGateway, 4 MVP Agents & Evaluation (`implemented & tested`, PR #19 merged, closes `#15`):** 12-state `OrchestratorService`, 3-stage `EvidenceStore` with Marvel canon & synthetic-in-live guards, provider-neutral `ModelGateway` with fail-closed `$0.00` spend guard and candidate comparison, versioned `ContractRegistry` with rollback, `IsolatedAgentRuntime` (4 roles, scrubbed env, prompt-injection detection), and anti-gaming `EvaluationEngine` (`rubric_v1`).
  7. **M2 CLI, Local Authenticated HTTP Control Plane, CI & Full Acceptance Suite (`implemented & tested`, PR #20 merged, closes `#10` & `#16`):** `python3 -m avengers` CLI, `127.0.0.1` HMAC-protected HTTP Control Plane API, GitHub Actions CI (`.github/workflows/ci.yml`), and 22 passing tests including all 14 acceptance cases (`AT-01`–`AT-14`), `ruff` clean, `mypy --strict` clean (32 files).
  8. **M3 Controlled Marvel Baseline Run (`tested`, PR #21 merged, closes `#17`):** Measured `497.0 ms` init + `901.1 ms` 3-task workflow, `53` hash-verified audit events (`valid=true`), virtual trial balance `0`, actual spend `$0.00`. Recorded in `docs/EVALUATION-BASELINE.md`.
  9. **M4 OS Subprocess Agent Sandbox (`implemented & tested`, PR #26 merged, closes `#22`):** Hardened Trust Boundary `TB-2` via `SubprocessAgentSandbox` (`python3 -I`, scrubbed env, temp workdir, hard wall-clock timeout kill, stdout byte cap). Verified zero host secrets or owner session tokens reachable in child process.
  10. **M4 Economy Mechanics & Fail-Closed Provider Adapters (`implemented & tested`, PR #27 merged, closes `#23`):** Migration v2 (`task_bids`, `competition_runs`), exact integer `collaboration_split` bounty releases, bounded competitive bidding, non-consensus evidence-first candidate judging, and stdlib HTTP adapters for OpenAI, Anthropic, Gemini, and OpenRouter Free (fail closed on missing keys or unverified pricing).
  11. **M4 Authenticated Local Control Center Web UI & REST API (`implemented & browser-QA verified`, PR #28 merged, closes `#24`):** Zero-dependency `127.0.0.1` Control Center UI (`src/avengers/web/`) with strict CSP headers, Dual-Ledger separation, Evidence/Canon inspector, Contracts & Scorecards, Audit Chain verifier, and live Pause/Stop/Resume. Live browser QA caught and resolved owner read-only access during pause/stop, `/favicon.ico` 204, pill badge wrapping, and inline `<code>` tags.
  12. **M4 `N=5` Multi-Workspace Evaluation (`tested`, PR #29 merged, closes `#25`):** Ran 5 scenarios across `marvel_media` and `generic_business` B2B SaaS workspaces (`4872.2 ms`, `217` hash-verified audit events, `100%` injected defect catch rate, cross-workspace read blocked, `N >= 5` budget-review eligibility `true`, `$0.00` actual spend).
- **Actual Spend:** `$0.00`.

### 2026-12-14 — Session 2: Milestone M5 Interactive Control Center Cockpit & Live Browser E2E Verification

- **Completed & Verified:**
  1. **M5 Interactive Control Plane REST Endpoints (`implemented & tested`, PR #33 merged, closes `#30`):** Added `EvidenceStore.list_memory()`, `OrchestratorService.list_goals()`, `OrchestratorService.list_task_dependencies()`, and authenticated local `127.0.0.1` endpoints for creating workspaces with optional virtual budget allocation, topping up virtual budgets, proposing bounded 3-task research goals, approving/running/accepting/rejecting/canceling tasks, reconstructing SHA-256 task audit timelines, promoting verified evidence to canonical workspace memory, running non-consensus candidate competitions, and rolling back agent contracts (`tests/test_interactive_api.py`).
  2. **M5 Interactive Control Center Web UI (`implemented & browser-QA verified`, Issues `#31` & `#32`):** Upgraded `src/avengers/web/{index.html,app.css,app.js}` with CSP-safe event delegation (zero inline scripts or `window.prompt`), `+ New Workspace` composer, `+ New Research Goal` composer, context-aware task lifecycle controls (`Approve & Escrow`, `Run in Sandbox`, `Accept & Settle`, inline `Reject` correction-criteria bar, `Cancel & Refund`, `Timeline` modal), `+ Allocate Credits` dual-ledger top-up, 3-stage `Promote to Memory` gate + Canonical Memory list, and `Competitions` showdown runner.
  3. **Live Browser E2E Walkthrough (`tested`, Issue `#32`):** Verified all 12 end-to-end operator steps against a fresh local `127.0.0.1` instance (unlock, workspace creation, 3-task goal proposal, escrow, sandbox runs, inline reject + revision `rev 1` + settle, SHA-256 timeline modal with `17` events and `chain=valid`, `+100 cr` top-up with `0 cr` trial balance, canonical memory promotion, verified-minority competition win with `consensus_not_proof=true`, and Pause/Resume with zero HTTP 502, console, or CSP errors). Tightened minor CSS polish (`form-grid`, button/action-row wrapping, timeline modal width & timestamp `nowrap`).
  4. **Full Automated Verification (`tested`):** `ruff format` clean, `ruff check` passed, `mypy src/avengers` strict passed (38 files), `python3 -m compileall -q src tests` passed, and `PYTHONPATH=src pytest -v` passed **31/31 tests** in `26.67s`.
- **Actual Spend:** `$0.00`.
- **Remaining Owner-Only Actions:**
  - Confirm constitution & scope on Issue `#1` (`Owner: Human`, intentionally left open).
  - Clarify `zakshub/agent48` visibility/retirement (`HTTP 403`).
  - Save 1-minute Web UI view grouping/sorting on Project `#4` (`Roadmap` → Group by `Phase`, `Backlog` → Sort by `Priority`) to close Issue `#11`.

### 2026-12-14 — Session 3: Milestone M6 Exclusive Google Gemini API Integration & Live 4-Agent Verification (`#35`)

- **Owner Mandate:** Integrate **Google Gemini API** (Google AI Studio, Free Tier `$0.00` only) as the exclusive live AI provider for all 4 existing MVP agents (`orchestrator`, `market_researcher`, `specialist_analyst`, `fact_checker`), with strict financial safety, zero other AI providers, zero silent mock fallback, and real live integration verification.
- **Completed & Verified:**
  1. **Official Model Catalog & Financial Safety (`implemented & verified`):** Verified Google AI Studio official model catalog (Dec 2026) and live `GET /v1beta/openai/models` availability. Deprecated `gemini-2.5-flash` and paid-only models (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-argon`) are blocked by default on Free Tier. Documented that consumer **Google AI Pro** subscription and **Gemini API** billing are separate systems. Added gitignored `.env.example` template and `src/avengers/gateway/gemini.py`.
  2. **Exclusive Gemini Provider Lock & Telemetry (`implemented & tested`):** Added SQLite Migration v3 (`0003_gemini_telemetry_columns` for `model_version`, `thoughts_tokens`, `total_tokens`, `billing_tier`, `response_id`), `exclusive_live_provider="gemini"` hard lock in `ModelGateway` (blocking OpenAI/Anthropic/OpenRouter registration, allowlisting, and dispatch), `_SecretValue` traceback masking, 8 typed `ProviderError` classes (`ProviderAuthError`, `ProviderRateLimitError`, `ProviderQuotaExhaustedError`, `ProviderUnavailableError`, `ProviderNetworkError`, `ProviderTimeoutError`, `ProviderMalformedResponseError`), bounded transient `HTTP 503` retry on the same Gemini model only, and both native `:generateContent` (`x-goog-api-key`) and official Google Bearer endpoint (`generativelanguage.googleapis.com/v1beta/openai/chat/completions`) support strictly on Google's host.
  3. **All 4 Independent MVP Agents Wired to Gemini (`implemented & live-tested`):**
     - `orchestrator` → `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_ORCHESTRATOR`)
     - `market_researcher` → `gemini-3.5-flash-lite` (`AVENGERS_GEMINI_MODEL_RESEARCHER`)
     - `specialist_analyst` → `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_ANALYST`)
     - `fact_checker` → `gemini-4-hydrogen` (`AVENGERS_GEMINI_MODEL_FACT_CHECKER`)
     Each agent executes with its own role system prompt, strict JSON schema/citation validation, cryptographic fact-check guard, visible `block_task` (on quota exhaustion → `human_owner`) / `fail_task` (other provider errors) without silent fallback, CLI commands (`gemini-status`, `run-gemini`), API `/health` & `/summary` provider telemetry, and Control Center UI backend selector + token columns.
  4. **Real Live 4-Agent Verification (`tested`):**
     - CLI `run-gemini` + `audit-verify` passed end-to-end across all 4 agents (`verdict = pass`, `5,726` input / `1,711` output / `1,322` thoughts / `8,759` total tokens, `0` micro-USD / `$0.00` Free Tier, virtual trial balance `0`, `54` SHA-256 hash-verified audit events).
     - Full verification suite (`ruff format --check`, `ruff check`, `mypy src/avengers` strict across 39 files, `compileall`, and `AVENGERS_RUN_LIVE_GEMINI_TESTS=1 PYTHONPATH=src pytest -v --tb=short`) passed **38/38 tests** in `49.55s` (36 offline + 2 live Gemini API tests).
     - Secret audit confirmed zero API key exposure in source code, Git history, audit events, API/dashboard payloads, or test output.
- **Actual Spend:** `$0.00` (`0` micro-USD; Google Cloud Billing NOT activated).
- **Remaining Owner-Only Actions:**
  - Confirm constitution & scope on Issue `#1` (`Owner: Human`, intentionally left open).
  - Clarify `zakshub/agent48` visibility/retirement (`HTTP 403`).
  - Save 1-minute Web UI view grouping/sorting on Project `#4` (`Roadmap` → Group by `Phase`, `Backlog` → Sort by `Priority`) to close Issue `#11`.

### 2026-12-15 — Session 4: Milestone M7 / Phase 9 First Real Business Pilot (Marvel SEO, `#37`)

- **Owner Mandate:** Move Avengers Assemble from technical development into its first real business operation — a complete Marvel SEO research project using ONLY the 4 existing MVP agents on Google Gemini API Free Tier (`$0.00`), with live website sources, competitor/keyword/intent analysis, independent fact-checking with revision support, Manager report compilation, and explicit Human Owner review gate (no auto-publishing, no public deployment, Project `#2` untouched).
- **Completed & Verified:**
  1. **Live Verified Marvel Web Sources Collected (`2026-12-15`):** Gathered 6 real, current websites covering *Avengers: Doomsday* (World Premiere Dec 14, 2026; US theatrical release Dec 18, 2026): Marvel.com (`2026-12-08`), Disney+ Explore (`2026-12-01`), GamesRadar+ (`2026-12-11`), The Direct (`2026-12-14`), TheWrap (`2026-12-14`), and Road to Doomsday (`2026-12-15`).
  2. **Phase 9 Pilot Engine & Governance Hardening (`implemented & tested`):** Added `src/avengers/pilot.py` (`run_marvel_seo_pilot`, `render_marvel_seo_pilot_markdown`), `SEO_ANALYST_SYSTEM_INSTRUCTION` & `MANAGER_REPORT_SYSTEM_INSTRUCTION` in `src/avengers/gateway/gemini.py`, `run_orchestrator_report()` in `src/avengers/agents/runtime.py`, `audit.fact_check` pre-settlement dependency auditing in `src/avengers/orchestrator/engine.py`, `run-seo-pilot` CLI command, and offline revision-loop verification in `tests/test_phase9_seo_pilot.py`.
  3. **Live 4-Agent Gemini Execution (`tested`, `$0.00` Free Tier):**
     - Initial attempt on `gemini-4-hydrogen` caught live Free-Tier `HTTP 503` / 90s timeout cleanly (`ProviderTimeoutError`, zero silent fallback).
     - Executed complete 6-step pilot via documented per-role env overrides on verified Free-Tier `gemini-3.5-flash-lite` (Orchestrator, Researcher, Analyst) and `gemini-3.1-flash-lite` (independent Fact Checker): 5 real Gemini API calls (`17,000` input / `3,903` output / `135` thoughts / `21,038` total tokens), Fact Checker verdict `pass` (`3/3` claims supported), virtual credit trial balance `0`, actual spend `$0.00` (`0` micro-USD), SHA-256 audit chain `valid = true` (`63` events).
     - Generated human-reviewable business deliverable: `docs/reports/PHASE9-MARVEL-SEO-PILOT-REPORT.md` (`human_approval_status = pending_owner_review`, `auto_publish_blocked = true`).
- **Actual Spend:** `$0.00` (`0` micro-USD; Google Cloud Billing NOT activated).

---

## Technical Debt & Deferred Items Register

| ID | Item | Rationale for Deferral | Target Phase |
|---|---|---|---|
| `TD-01` | PostgreSQL + multi-worker queue adapter | SQLite WAL satisfies single-node MVP with `$0` ops cost; clean repository boundary enables swap | Phase 8 |
| `TD-02` | Paid Gemini tier / multi-provider comparison (GPT / Claude / OpenRouter) | Google Gemini Free Tier (`$0.00`) is live-verified in M6 (`#35`); non-Gemini providers remain hard-blocked and paid Gemini models remain disabled until explicit owner authorization | Owner approval gate |
| `TD-03` | Deferred roles (`operations_manager`, dedicated `seo_strategist`, `editorial_strategist`, `analytics_agent`) | Constitution & `#2` forbid implementing all 8 roles before validating 4-role core loop | Phase 8 |
| `TD-04` | Web UI view grouping (`Roadmap` by `Phase`) and sorting (`Backlog` by `Priority`) on Project `#4` | GitHub Projects V2 GraphQL API `ProjectV2ViewConfigurationInput` only accepts `visibleFieldIds` | Owner 1-min Web UI click |


### 2026-12-22 — Session 5: Phase 10 Avengers Doomsday Editorial Assets

- **Completed & Merged:**
  1. **Asset A — Watch Order Checklist:** Implemented at `/guides/avengers-doomsday-watch-order`, with three viewing routes, 16 canonical entries, in-memory checklist states, viewing-time presets, territory release selector, spoiler disclosures and no-JavaScript fallback. Merged through PR #43 at `41c9092`; closes Issue #41.
  2. **Asset B — Cast and Universe Matrix:** Implemented at `/guides/avengers-doomsday-cast-matrix`, with 34 compiled records, separated confirmation and identity fields, independent filters, source drawers, responsive table/cards and no-JavaScript fallback. Merged through PR #44 at `afeecdb`; closes Issue #42.
  3. **Integrated routing:** PR #44 was updated against the PR #43 merge. Conflicts in `src/avengers/api/server.py` and `src/avengers/content/__init__.py` were resolved while preserving both routes. A dual-route coexistence test was added.
- **Integrated Verification on the combined implementation branch:** Python compilation passed; Ruff format and lint passed; Mypy strict passed across 43 source files; secret-pattern hygiene passed; pytest reported **44 passed, 2 skipped** (46 total). Playwright QA covered both routes and the home route at 1280px and 393px, plus no-JavaScript fallback. GitHub Actions CI passed on updated PR #44 before merge.
- **Privacy & Cost:** No localStorage, sessionStorage, cookies, analytics, account system or paid API calls were introduced. Actual paid API expenditure for this implementation was **$0.00**.
- **Publication Status:** Not deployed and not publicly published. Phase 10 implementation completion does not authorize production deployment or external publishing.
- **Outstanding Owner Actions:** Issue #1 constitution and scope sign-off remains an owner decision. Issue #11 Projects V2 view configuration remains an owner action. Pakistan release date remains unverified. Unresolved runtimes and unconfirmed numbered Earth designations remain explicitly unresolved.
