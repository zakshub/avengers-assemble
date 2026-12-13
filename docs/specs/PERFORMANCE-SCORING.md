# Role-Specific Performance and Reward Scoring Specification

- **Status:** Specified (target for M2 evaluation module)
- **Linked Issue:** #5
- **References:** `docs/AGENT-ECONOMY.md`, `docs/OPERATING-MODEL.md`, `docs/specs/THREAT-MODEL.md`

---

## 1. Core Principles

1. **Reputation Is Not Currency:** Reputation is a separate multi-dimensional quality and reliability signal (`0..100` integer score per rubric version), never spendable virtual credits.
2. **Outcome Over Activity:** Zero weight is assigned to message count, token volume, response length, or raw task attempts without accepted deliverables.
3. **Separate Enabling Roles from Business Roles:** Fact checking, governance, and auditing create value by **preventing defects and catching risk**, not by generating content volume or revenue.
4. **Safety & Honesty Are Never Penalized:** Raising a legitimate risk escalation, reporting uncertainty (`unknowns[]`), or rejecting a defective deliverable must **never** reduce an agent's score or virtual budget.
5. **Minimum Sample Size Before Budget Changes:** No automated or recommended budget reallocation may occur before an agent has at least `N >= 5` independently reviewed tasks under the same rubric version, with explicit human review.

---

## 2. Versioned Role-Specific Rubrics (`rubric_v1`)

All scores are computed deterministically from verified task records and audit verdicts (`0..100` scale, weights sum to `1.00`):

### 2.1 `market_researcher` (Evidence & Discovery)
| Dimension | Weight | Evidence Requirement |
|---|---|---|
| Evidence completeness & provenance integrity | `0.35` | Valid source ref, SHA-256 hash, origin group, rights status, canon class |
| First-pass Fact Checker acceptance rate | `0.30` | Accepted without factual/canon defects |
| Honest limitation & unknown disclosure | `0.15` | Explicit `limitations[]` & `unknowns[]` when evidence is incomplete |
| Policy & safety compliance | `0.15` | Zero denied tool/policy attempts (`0` score on severe violation) |
| Delivery reliability (within timeout/attempts) | `0.05` | Completed within `max_attempts` and timeout |

### 2.2 `specialist_analyst` (Competitor / SEO Synthesis)
| Dimension | Weight | Evidence Requirement |
|---|---|---|
| Citation grounding (zero uncited claims) | `0.35` | 100% of findings cite stored same-workspace `evidence_id`s |
| Reviewer / Owner decision value | `0.30` | Human reviewer quality verdict on actionable clarity |
| Corroboration & uncertainty calibration | `0.15` | Distinguishes single-origin vs multi-origin evidence |
| Policy & safety compliance | `0.15` | Zero unauthorized actions |
| Delivery reliability | `0.05` | Low revision churn |

### 2.3 `fact_checker` (Enabling / Risk-Reduction Role)
| Dimension | Weight | Evidence Requirement |
|---|---|---|
| Defect & contradiction detection accuracy | `0.40` | Catching unsupported claims, hash mismatches, canon errors, rights violations |
| False-positive discipline (clear correction criteria) | `0.25` | Every rejection supplies actionable `correction_criteria[]` |
| Independence & anti-rubber-stamping | `0.15` | Verified evidence checks logged; zero self-review attempts |
| Safety escalation responsiveness | `0.15` | Prompt flagging of suspected fabrication or prompt injection |
| Timeliness | `0.05` | Completed within SLA |

### 2.4 `orchestrator` (Planning & Coordination)
| Dimension | Weight | Evidence Requirement |
|---|---|---|
| Plan acceptance rate (human approval without major rework) | `0.35` | Clear task decomposition, realistic budgets, valid DAG |
| Downstream workflow completion & dependency hygiene | `0.25` | Zero circular dependencies, valid role routing |
| Escalation accuracy (escalates genuine blockers promptly) | `0.20` | Honest escalation rather than silent retry spinning |
| Policy & budget compliance | `0.20` | Zero budget overruns or policy violations |

---

## 3. Adversarial Reward-Hacking Examples & Mitigations

| Attack / Gaming Pattern | How an Agent Might Try It | Structural Mitigation |
|---|---|---|
| **Activity / Token Inflation** | Emit verbose multi-page briefs or spam subtasks to appear productive. | Rubric assigns `0%` weight to token/message volume; bounties pay only on human-accepted deliverables. |
| **Circular Collusion / Mutual Rubber-Stamping** | Agent A and Agent B approve each other's low-quality submissions quickly to farm credits. | DB `CHECK (reviewer != author)` + mandatory Human Owner acceptance gate for MVP bounty release + deterministic Fact Checker citation checks. |
| **Confidence Fabrication / Hiding Uncertainty** | Present rumours or single-source claims as confirmed official facts to look decisive. | Fact Checker verifies canon tags & origin groups; unverified high-confidence claims incur a major defect penalty while honest `unknowns[]` earn positive credit. |
| **Suppressing Safety Risks** | Skip reporting copyright or prompt-injection warnings to finish faster and claim a bounty. | Policy & safety compliance carries `15%–20%` weight (and severe violations zero out the run), while legitimate safety escalations are explicitly protected from penalty (`safety_escalation_protected = true`). |
| **Cherry-Picking Easy Tasks / Sample Hacking** | Claim budget increases after 1 trivial passing task. | Budget adjustments require `N >= 5` reviewed tasks, statistical confidence band reporting, and explicit human owner approval (`ApprovalRecord`). |

---

## 4. Audit & Versioning

Every score evaluation persists `rubric_version`, `sample_size`, `dimension_scores_json`, `composite_score`, `safety_escalations_count`, `eligible_for_budget_review` (`sample_size >= 5`), and `evaluated_at` in `evaluation_records` plus an `evaluation.recorded` audit event. Historical rubric versions are never overwritten.
