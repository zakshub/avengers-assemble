# Avengers Assemble

## Agent Economy and Autonomous Workforce

Avengers Assemble is the project repository for designing and building a governed autonomous workforce with a measurable virtual economy. The first intended business environment is a Marvel focused digital venture, but the workforce platform must remain reusable for other businesses.

This repository owns the product definition, system architecture, agent contracts, economy rules, governance, implementation and operational documentation.

## Current stage

**Stage:** M5 Interactive Control Center Cockpit complete locally; awaiting owner constitution sign-off (`#1`) before any live provider connection or Phase 8 role expansion  
**Implementation status:** Implemented & Tested locally + GitHub Actions CI verified (Python 3.12 + SQLite WAL, zero external runtime deps, OS subprocess agent sandbox `TB-2`, dual ledgers, bidding/competitions, fail-closed GPT/Claude/Gemini/OpenRouter adapters, interactive `127.0.0.1` Control Center Web UI verified in live browser E2E walkthrough, 31 automated tests including `AT-01`–`AT-14`)  
**Production status:** Not deployed  
**External providers:** Not connected (HTTP adapters fail closed by default when keys/approvals are absent)  
**Paid API budget:** Zero by default (`$0.00` actual spend verified)

Do not interpret a planned capability as implemented. Every status report must distinguish proposed, specified, implemented, tested, approved and deployed.

## Quick start (local, `$0.00`, Python 3.12+)

```bash
# Run full verification suite (unit, security, sandbox TB-2, economy, CLI, API, and AT-01..AT-14)
PYTHONPATH=src pytest -v

# Initialize local SQLite WAL store & run controlled synthetic Marvel research baseline
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 init
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 run-demo
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 eval-suite
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 audit-verify

# Launch the local-only authenticated Control Center Web UI (http://127.0.0.1:8788)
PYTHONPATH=src python3 -m avengers --db data/avengers.sqlite3 serve --port 8788 --print-token
```

See [docs/EVALUATION-BASELINE.md](docs/EVALUATION-BASELINE.md) for measured `N=1` and `N=5` multi-workspace baseline results and limitations.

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

- **Issues & Milestones:** GitHub Issues organized into Milestones `M0`–`M5` (`#1` human constitution sign-off and `#11` Projects V2 Web UI view grouping/sorting remain open for owner action).
- **Dedicated Board (Configured & API-Verified):** [Avengers Assemble (GitHub Projects V2 #4)](https://github.com/users/zakshub/projects/4) — linked to `zakshub/avengers-assemble` with all 8 required fields, 5 views, and all tracked issues. *(Note: GitHub GraphQL API does not allow setting table `groupBy`/`sortBy`; apply 1-click Web UI saves on `Roadmap` → Group by `Phase` and `Backlog` → Sort by `Priority`.)*
- **Portfolio Tracker (Intact):** [Zakshub Portfolio (#2)](https://github.com/users/zakshub/projects/2) remains the portfolio-level tracker.

## Definition of done

A work item is complete only when its acceptance criteria are met, relevant checks have been run, evidence is recorded, documentation is updated where needed, and the change is reviewed. See [Antigravity Handoff](docs/ANTIGRAVITY-HANDOFF.md).

## Important

This project is a controlled software system, not an experiment in giving agents unrestricted autonomy or survival incentives. Agent shutdown, access, budgets and policy remain under human controlled governance.
