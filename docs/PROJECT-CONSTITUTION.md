# Project Constitution

## Mission

Design and build a reusable, governed autonomous workforce whose agents can perform bounded business work, coordinate with one another, account for resource use, and improve through measured evaluation.

The first business environment is a Marvel focused digital venture. The workforce platform must not be hardcoded to Marvel or entertainment.

## Product thesis

A useful autonomous workforce requires more than multiple chatbots. It needs defined roles, task ownership, shared state, delegation rules, evidence, budgets, evaluation, permissions, audit logs and human escalation.

## Design principles

1. Outcome over activity: count verified deliverables, not messages or simulated effort.
2. Evidence over confidence: claims need sources, provenance and freshness.
3. Bounded autonomy: every agent has a declared role, allowed tools, data scope and action limits.
4. Human authority: the owner controls policy, access, budgets, approvals and shutdown.
5. Economic realism: virtual credits are a simulation and accounting mechanism, not real money.
6. Cost transparency: record actual model, API, hosting and operational expenditure separately.
7. Reversible change: agent configuration, prompts, models and workflows must be versioned and rollback capable.
8. Provider neutrality: models are interchangeable executors where practical; no provider is assumed best without evaluation.
9. Modular reuse: use existing Zakshub capabilities through clear boundaries; avoid unnecessary repository coupling.
10. Honest reporting: no invented progress, metrics, market demand or test results.

## Explicit non goals for the first release

- Unrestricted agent autonomy.
- Agents controlling their own permissions or survival.
- Real payments or wallets between agents.
- Self modifying production code without review.
- Automatic public publishing.
- Unapproved paid model or data provider usage.
- Building dozens of agents before a small team demonstrates useful coordination.
- A Marvel only architecture.

## Success criteria

The MVP must demonstrate, in a controlled environment:

- A human can define a business goal and approve a bounded work plan.
- The orchestrator can assign work to specialized agents.
- Agents can return structured outputs with evidence and status.
- Work can be reviewed, rejected, revised and accepted.
- A virtual ledger records approved credits and debits without representing real cash.
- Actual provider costs are separately captured when live providers are enabled.
- Policy prevents unauthorized actions and records blocked attempts.
- The system can pause or stop agents centrally.
- A full task can be reconstructed from its audit trail.

Numerical targets must be set after baseline measurements, not invented in advance.
