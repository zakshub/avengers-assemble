# Architecture Direction

## Status

This document records constraints and questions, not a final technology selection. No implementation stack is approved by this document.

## Required logical components

1. Control plane: human settings, policy, approvals and emergency stop.
2. Orchestrator: goal decomposition, task assignment and workflow state.
3. Agent runtime: isolated execution of role specific instructions and tools.
4. Model gateway: provider neutral model access, routing, limits and usage capture.
5. Task and event store: durable tasks, state transitions and audit events.
6. Economy ledger: virtual credits, budgets, rewards and immutable transaction history.
7. Policy engine: permission checks before tool execution and consequential actions.
8. Evaluation service: role specific quality, safety, reliability and cost scoring.
9. Knowledge and evidence service: sources, provenance, freshness and reviewed memory.
10. Observability: logs, metrics, traces, alerts and incident records.
11. Business workspaces: separate goals, data, brand context and workflows for each venture.

## Architecture constraints

- Policy enforcement must sit outside the agent prompt and cannot be overridden by model output.
- Every tool action must pass authorization and budget checks.
- Durable state must survive process restart.
- Task execution must be idempotent where retries are possible.
- Events and ledger entries must be auditable.
- Model providers must be replaceable without rewriting business workflows.
- Business workspace data must be isolated.
- Agent outputs must use validated schemas at system boundaries.
- Secrets must never enter prompts or logs unless specifically required and safely scoped.

## Open decisions

- Single service versus modular services for MVP.
- Workflow engine and durable execution strategy.
- Database and event storage.
- Agent isolation and sandbox boundary.
- Model gateway and provider adapters.
- Memory retrieval and retention.
- Evaluation datasets and review interface.
- Deployment and hosting model.

Each decision must be based on repository inspection, operational constraints, security, cost and a recorded Architecture Decision Record. Do not select technology by trend alone.
