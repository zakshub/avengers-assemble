# Avengers Assemble

## Agent Economy and Autonomous Workforce

Avengers Assemble is the project repository for designing and building a governed autonomous workforce with a measurable virtual economy. The first intended business environment is a Marvel focused digital venture, but the workforce platform must remain reusable for other businesses.

This repository owns the product definition, system architecture, agent contracts, economy rules, governance, implementation and operational documentation.

## Current stage

**Stage:** Phase 10 Avengers Doomsday editorial assets implemented and merged. Asset A and Asset B are available in the repository at their guide routes; the Phase 9 Marvel SEO pilot report remains awaiting human owner review and approval alongside constitution sign-off (`#1`).  
**Implementation status:** Phase 10 Asset A and Asset B are merged into `main` through PR #43 (`41c9092`) and PR #44 (`afeecdb`). The combined implementation passed 44 tests with 2 opt-in live Gemini tests skipped, Ruff, strict Mypy, secret hygiene and integrated browser QA. The underlying platform and Phase 9 workflow remain implemented as recorded in the execution log.  
**Production status:** Not deployed  
**External providers:** Google Gemini API (`generativelanguage.googleapis.com`) is the **exclusive** live AI provider (OpenAI, Anthropic, OpenRouter, and all other providers are hard-blocked on default platform boot; falls back to nothing silently and fails closed when keys/quota are absent)  
**Paid API budget:** Zero by default (`$0.00` actual spend verified; Google Cloud Billing NOT activated; paid-only models blocked)

Do not interpret a planned capability as implemented. Every status report must distinguish proposed, specified, implemented, tested, approved and deployed.

## Quick start (local, `$0.00`, Python 3.12+)

```bash
# Run offline verification suite (36 offline tests; 2 live Gemini tests skipped unless opted in)
PYTHONPATH=src pytest -v

# Initialize local SQLite WAL store & run controlled synthetic Marvel research baseline
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 init
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 run-demo
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 eval-suite
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 audit-verify

# Launch the local-only authenticated Control Center Web UI (http://127.0.0.1:8788)
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 serve --port 8788 --print-token
```

### Google Gemini API quick start (Free Tier `$0.00`, exclusive live provider)

> **Important billing disclosure:** A consumer **Google AI Pro** subscription and **Google AI Studio Gemini API** usage/billing are completely separate systems. Do **not** assume Google AI Pro includes Gemini API credits. Avengers Assemble enforces the **Google AI Studio Free Tier (`$0.00`)** by default, blocks paid-only models (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-argon`), and requires explicit human approval before any paid billing is enabled.

1. Generate a Gemini API key in **Google AI Studio** (`aistudio.google.com/apikey`) **without** linking Google Cloud Billing.
2. Copy `.env.example` to `.env` (already excluded by `.gitignore`) and set `GEMINI_API_KEY=...` locally, or export `GEMINI_API_KEY` in your shell environment. Never paste keys into source code, Git, logs, or chat messages.
3. Verify safe, secret-free configuration and run all 4 MVP agents (`orchestrator` → `gemini-4-hydrogen`, `market_researcher` → `gemini-3.5-flash-lite`, `specialist_analyst` → `gemini-4-hydrogen`, `fact_checker` → `gemini-4-hydrogen`; all configurable via `AVENGERS_GEMINI_MODEL_*` env vars):

```bash
# Check provider lock, billing tier, and configured role models (never prints API key)
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 gemini-status

# Execute the full 4-agent Marvel workforce using real Google Gemini API calls
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 run-gemini
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 audit-verify

# Run full offline + live Google Gemini integration suite (38 tests)
AVENGERS_RUN_LIVE_GEMINI_TESTS=1 PYTHONPATH=src pytest -v --tb=short
```

See [docs/EVALUATION-BASELINE.md](docs/EVALUATION-BASELINE.md) for measured `N=1`, `N=5` multi-workspace, and live 4-agent Gemini API baseline results and limitations.

## Phase 10 editorial assets

- **Asset A:** Avengers Doomsday Watch Order Checklist. Application route: `/guides/avengers-doomsday-watch-order`. Dataset: [doomsday-watch-order.v1.json](src/avengers/web/data/doomsday-watch-order.v1.json).
- **Asset B:** Avengers Doomsday Cast and Universe Matrix. Application route: `/guides/avengers-doomsday-cast-matrix`. Dataset: [doomsday-cast-matrix.v1.json](src/avengers/web/data/doomsday-cast-matrix.v1.json).
- **Implementation record:** [Phase 10 Assets Implementation Record](docs/reports/PHASE10-ASSETS-IMPLEMENTATION-PLAN.md).
- **Publication status:** Implemented and merged, but not deployed or publicly published. Pakistan release information remains unverified.

## Start here

1. [Project Constitution](docs/PROJECT-CONSTITUTION.md)
2. [Scope and Boundaries](docs/SCOPE.md)
3. [Operating Model](docs/OPERATING-MODEL.md)
4. [Agent Economy](docs/AGENT-ECONOMY.md)
5. [Governance and Safety](docs/GOVERNANCE.md)
6. [Architecture Direction](docs/ARCHITECTURE.md)
7. [Architecture Decision Records](docs/decisions/README.md)
8. [Repository Reuse Policy & Audit](docs/REPOSITORY-REUSE.md)
9. [Roadmap](docs/ROADMAP.md)
10. [Technical Specifications](docs/specs/AGENT-CONTRACTS.md) (`AGENT-CONTRACTS`, `TASK-LIFECYCLE`, `VIRTUAL-LEDGER`, `PERFORMANCE-SCORING`, `PERMISSION-MATRIX`, `THREAT-MODEL`, `MVP-ACCEPTANCE-TESTS`)
11. [Risk Register](docs/RISK_REGISTER.md) and [Execution Log](docs/EXECUTION-LOG.md)
12. [Antigravity Handoff](docs/ANTIGRAVITY-HANDOFF.md) and [Antigravity Start Prompt](docs/ANTIGRAVITY-START-PROMPT.md)

## Core principles

- Human ownership and authority remain explicit.
- Agents receive only the permissions required for assigned work.
- Virtual credits are accounting units, not real money.
- Actual infrastructure and model costs are recorded separately.
- No agent can grant itself permissions, increase its own budget, disable oversight or prevent shutdown.
- Evidence, quality, reliability, safety and cost matter alongside business outcomes.
- No fabricated research, metrics, completed work or agent activity.
- High impact actions require explicit human approval.
- Reuse existing Zakshub capabilities when appropriate, without merging unrelated repositories.

## Repository relationships

This repository is the source of truth for this product. Other Zakshub repositories may provide reusable capabilities or reference material under the policy in [Repository Reuse](docs/REPOSITORY-REUSE.md). They remain independent projects.

## Project management

- **Issues & Milestones:** GitHub Issues organized into Milestones `M0`–`M6` (`#1` human constitution sign-off and `#11` Projects V2 Web UI view grouping/sorting remain open for owner action).
- **Dedicated Board (Configured & API-Verified):** [Avengers Assemble (GitHub Projects V2 #4)](https://github.com/users/zakshub/projects/4) — linked to `zakshub/avengers-assemble` with all 8 required fields, 5 views, and all tracked issues. *(Note: GitHub GraphQL API does not allow setting table `groupBy`/`sortBy`; apply 1-click Web UI saves on `Roadmap` → Group by `Phase` and `Backlog` → Sort by `Priority`.)*
- **Portfolio Tracker (Intact):** [Zakshub Portfolio (#2)](https://github.com/users/zakshub/projects/2) remains the portfolio-level tracker.

## Definition of done

A work item is complete only when its acceptance criteria are met, relevant checks have been run, evidence is recorded, documentation is updated where needed, and the change is reviewed. See [Antigravity Handoff](docs/ANTIGRAVITY-HANDOFF.md).

## Important

This project is a controlled software system, not an experiment in giving agents unrestricted autonomy or survival incentives. Agent shutdown, access, budgets and policy remain under human controlled governance.
