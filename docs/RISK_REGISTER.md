# Risk Register

Maintained per [zakshub/project-os Decision Records & Risk Management](https://github.com/zakshub/project-os/blob/main/standards/decision-records-and-risks.md).

| ID | Risk | Rating | Status | Mitigation & Verification | Owner |
|---|---|---|---|---|---|
| `RSK-01` | Prompt injection inside retrieved sources attempts unauthorized tool or policy actions | `Critical` | Mitigated in Design (`ADR-0002`, `THREAT-MODEL.md`) | Policy Engine executes outside prompts; strict JSON schema validation; `AT-10` verifies denial | Antigravity / Human |
| `RSK-02` | Agent privilege escalation, self-budgeting, or owner impersonation | `Critical` | Mitigated in Design (`ADR-0002`, `PERMISSION-MATRIX.md`) | Unconditional `HARD_DENY` for forbidden actions; HMAC owner session token excluded from agent subprocess env; `AT-06`, `AT-07`, `AT-08` | Antigravity / Human |
| `RSK-03` | Uncontrolled or accidental paid API spend | `Critical` | Mitigated in Design (`ADR-0004`) | Hard `$0.00` spend cap default; fail-closed on unverified pricing; zero silent paid fallback; `AT-09` | Antigravity / Human |
| `RSK-04` | Secret or credential exposure in logs, audit events, prompts, or commits | `Critical` | Mitigated in Design | Scrubbed subprocess env; `AuditLogger` secret-pattern redactor; CI secret-pattern scanner | Antigravity |
| `RSK-05` | Commingling virtual credits with real currency or floating-point rounding drift | `High` | Mitigated in Design (`ADR-0003`) | Physically separate SQLite tables; exact integer credits (`non_monetary=1`) vs micro-USD; `AT-04`, `AT-05` | Antigravity |
| `RSK-06` | `zakshub/agent48` inaccessible (`HTTP 403 Resource not accessible by integration`) | `Medium` | Open Blocker | Recorded in `docs/REPOSITORY-REUSE.md`; does not block MVP since core runtime is built cleanly inside `avengers-assemble` | Human |
| `RSK-07` | GitHub Projects V2 GraphQL API does not expose table `groupBy`/`sortBy` writes | `Low` | Open Minor Action | Project `#4` views, fields, filters, and items are API-verified; owner applies 1-minute Web UI group/sort save on `Roadmap` and `Backlog` | Human |
| `RSK-08` | Collusion or reward hacking in agent evaluation | `High` | Mitigated in Design (`PERFORMANCE-SCORING.md`) | DB `CHECK (reviewer != author)`, mandatory human final acceptance on MVP bounties, zero token/activity weight, `N >= 5` sample gate | Antigravity |
