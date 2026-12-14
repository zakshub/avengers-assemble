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

---

## Technical Debt & Deferred Items Register

| ID | Item | Rationale for Deferral | Target Phase |
|---|---|---|---|
| `TD-01` | PostgreSQL + multi-worker queue adapter | SQLite WAL satisfies single-node MVP with `$0` ops cost; clean repository boundary enables swap | Phase 8 |
| `TD-02` | Live LLM provider adapters (OpenAI / Anthropic / Gemini) | Blocked by `$0.00` budget policy until owner approves credentials & Tier 2 budget caps; `ModelGateway` contract & fail-closed guard implemented in M2 | Phase 7/8 |
| `TD-03` | Deferred roles (`operations_manager`, dedicated `seo_strategist`, `editorial_strategist`, `analytics_agent`) | Constitution & `#2` forbid implementing all 8 roles before validating 4-role core loop | Phase 8 |
| `TD-04` | Web UI view grouping (`Roadmap` by `Phase`) and sorting (`Backlog` by `Priority`) on Project `#4` | GitHub Projects V2 GraphQL API `ProjectV2ViewConfigurationInput` only accepts `visibleFieldIds` | Owner 1-min Web UI click |
