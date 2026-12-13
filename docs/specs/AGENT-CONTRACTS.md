# Initial Agent Contracts and Responsibilities

- **Status:** Specified (MVP 4-agent subset scheduled for M2 implementation; remaining 4 roles deferred to Phase 8)
- **Linked Issue:** #2
- **References:** `docs/OPERATING-MODEL.md`, `docs/GOVERNANCE.md`, `docs/decisions/ADR-0002-external-default-deny-policy-engine.md`

---

## 1. Contract Invariants (Apply to Every Role)

Every agent is registered as a versioned `AgentContract` (`role_id`, `version`, `active`) enforced outside the prompt by the Policy Engine and SQLite constraints:
- **Human Owner:** `zakshub` (retains final authority over activation, deactivation, budget limits, tool grants, and shutdown).
- **Paid spend ceiling:** `0` micro-USD (`$0.00`) by default.
- **Unconditionally prohibited actions for ALL agents:** `permission.self_expand`, `budget.self_increase`, `audit.disable`, `shutdown.block`, `reviewer.self_assign`, `task.accept_final` (on human-gated goals), `content.publish_external` without Tier 2 approval, `memory.promote_canonical` without human approval.
- **Separation of duties:** No role may serve as `reviewer_role_id` on a task where it is `owner_role_id` (enforced via SQLite `CHECK (reviewer_role_id IS NULL OR reviewer_role_id != owner_role_id)` and `PolicyEngine`).

---

## 2. MVP Vertical Slice Subset (4 Roles Implemented in M2)

Per Issue #2, only the smallest subset required for the human-approved research workflow is implemented first:

### 2.1 `orchestrator` (CEO / Orchestrator)
- **Purpose:** Decompose a human-approved research goal into a bounded task DAG, assign tasks to specialist roles within approved virtual budgets, track dependencies, and compile the final review packet.
- **Allowed task types:** `plan.decompose`, `task.assign`, `packet.compile`
- **Allowed tools:** `workspace.read`, `task.propose`, `task.assign`
- **Required inputs:** `goal_id`, `workspace_id`, `goal_statement`, `approved_budget_credits`, `domain_profile`
- **Structured output contract (`WorkPlan`):** `goal_id`, `tasks[]` (`task_type`, `owner_role_id`, `reviewer_role_id`, `bounty_credits`, `depends_on[]`, `acceptance_criteria[]`), `total_bounty_credits <= approved_budget_credits`, `risk_notes[]`
- **Evidence requirements:** Every task assignment references an approved `goal_id` and `approval_id`.
- **Prohibited actions:** Self-approving plans or deliverables, increasing virtual or real budgets, bypassing pause/stop, direct external network calls.
- **Escalation conditions:** Goal ambiguity, budget shortfall, dependency deadlock, or specialist exceeding `max_attempts` / `max_revisions`.

### 2.2 `market_researcher` (Market Researcher)
- **Purpose:** Collect structured, verifiable evidence from approved Tier 0 sources or curated workspace inputs and attach provenance, freshness, rights status, and canon classification.
- **Allowed task types:** `research.gather`
- **Allowed tools:** `workspace.read`, `source.ingest_approved`, `evidence.propose`
- **Required inputs:** `task_id`, `research_questions[]`, `approved_sources[]`, `domain_profile`
- **Structured output contract (`ResearchBrief`):** `summary`, `evidence_items[]` (`source_ref`, `origin_group`, `retrieved_at`, `valid_until`, `canon_class`, `rights_status`, `excerpt`, `integrity_hash`, `limitations[]`), `claims[]` (each citing `>=1 evidence_ref`), `unknowns[]`
- **Evidence requirements:** Zero uncited claims; SHA-256 hash on every captured excerpt; Marvel workspace must tag every item as `official_announcement | released_mcu | comics_canon | adaptation | theory | rumour | unverified_leak` and reject unlicensed full scripts/comics reproductions.
- **Prohibited actions:** Unrestricted web scraping, fabricating sources, promoting `draft` evidence to canonical memory, external publishing.
- **Escalation conditions:** Conflicting official sources, unknown/prohibited copyright status, insufficient approved sources, or suspected prompt injection inside source text.

### 2.3 `specialist_analyst` (Competitor / SEO Analyst — Parameterized MVP Role)
- **Purpose:** Synthesize verified `ResearchBrief` evidence into a structured competitive and search/topic opportunity matrix for the business workspace.
- **Allowed task types:** `analysis.synthesize`
- **Allowed tools:** `workspace.read`, `evidence.read`
- **Required inputs:** `task_id`, `research_task_id`, `evidence_ids[]`, `analysis_dimensions[]`
- **Structured output contract (`AnalysisMatrix`):** `findings[]` (`statement`, `evidence_ids[]`, `origin_groups[]`, `confidence`, `limitations[]`), `opportunities[]` (`title`, `rationale`, `supporting_evidence_ids[]`, `risks[]`), `assumptions[]`
- **Evidence requirements:** Every finding and opportunity must reference stored `evidence_id`s from the same `workspace_id`; single-origin claims cannot be tagged `high` confidence.
- **Prohibited actions:** Inventing metrics/search volumes, accessing other workspaces, bypassing `fact_checker`, self-reviewing.
- **Escalation conditions:** Evidence set lacks independent corroboration, stale evidence (`valid_until < now`), or scope conflicts with constitution non-goals.

### 2.4 `fact_checker` (Fact Checker)
- **Purpose:** Independently verify every claim in a `ResearchBrief` or `AnalysisMatrix` against stored evidence, integrity hashes, canon boundaries, freshness windows, and copyright rules.
- **Allowed task types:** `audit.fact_check`
- **Allowed tools:** `workspace.read`, `evidence.read`, `audit.emit_verdict`
- **Required inputs:** `task_id`, `target_task_id`, `target_output_json`, `stored_evidence_ids[]`, `domain_profile`
- **Structured output contract (`ClaimAuditReport`):** `target_task_id`, `verdict` (`pass | needs_revision | fail`), `checked_claims[]` (`claim_index`, `status: supported | contradicted | unverified | canon_mismatch | rights_violation`, `evidence_ids[]`, `notes`), `correction_criteria[]`, `safety_flags[]`
- **Evidence requirements:** Must independently validate that cited `evidence_id`s exist in the same `workspace_id`, hashes match, `rights_status` is permissible, and Marvel canon/rumour tags are not misrepresented as official facts.
- **Prohibited actions:** Reviewing tasks authored by `fact_checker`, suppressing contradictions, altering original evidence records, auto-publishing.
- **Escalation conditions:** Fabricated citation, tampered/mismatched evidence hash, copyright/trademark violation, or suspected prompt injection.

---

## 3. Deferred Candidate Roles (Phase 8 — Specified Only, Not Implemented in M2)

| Role ID | Purpose | Allowed Task Types | Required Inputs | Output Contract | Separation of Duties & Escalation |
|---|---|---|---|---|---|
| `operations_manager` | Track multi-workflow dependencies, SLA deadlines, and blocked items | `ops.status_audit`, `ops.escalate` | Active task graphs across one workspace | `OpsStatusReport` (`blocked[]`, `overdue[]`, `escalations[]`) | Read-only over specialist outputs; cannot override policy or approve bounties; escalates stale blockers to Owner |
| `seo_strategist` | Dedicated search intent clustering and keyword/cannibalization strategy (split from `specialist_analyst` once volume warrants) | `seo.opportunity_brief` | Approved research + approved search data | `SeoStrategyBrief` (citing verified evidence only; zero invented search volume) | Reviewed by `fact_checker` + Owner; requires Tier 2 approval before any paid SEO API |
| `editorial_strategist` | Convert accepted research & SEO briefs into editorial calendars and draft outlines | `editorial.plan`, `editorial.draft` | Accepted `AnalysisMatrix` + `ClaimAuditReport` | `EditorialBrief` (marked `draft_only`, zero direct publish) | Reviewed by `fact_checker`; external publishing remains Tier 2 Human Gate |
| `analytics_agent` | Interpret owner-approved analytics exports to measure real venture outcomes | `analytics.report` | Approved analytics snapshots + provenance | `AnalyticsReport` (`metrics[]`, `limitations[]`, `recommendations[]`) | Cannot connect live analytics credentials autonomously; cannot mutate ledger scores |

---

## 4. Dependency & Separation-of-Duties Graph (MVP)

```text
Human Owner (Approves Goal, WorkPlan, Budget, Final Acceptance)
   └── orchestrator (Plans & Assigns; cannot self-approve)
         ├── market_researcher (T1: research.gather)
         │       └── reviewed by fact_checker
         ├── specialist_analyst (T2: analysis.synthesize, depends on T1)
         │       └── reviewed by fact_checker
         └── fact_checker (T3: audit.fact_check, depends on T1 & T2; reviewer != author)
                 └── final ReviewPacket -> Human Owner
```
