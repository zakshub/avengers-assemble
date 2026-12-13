# Governance and Safety

## Authority

The human owner retains final authority over agent creation, deletion, activation and shutdown; tool access, credentials, data scope and permissions; virtual budgets and real expenditure; publishing, external communication and consequential actions; policy changes, model provider connections and deployment.

The orchestrator enforces policy but cannot override it.

## Permission design

Use least privilege. Every agent must declare:
- Allowed task types.
- Read and write scopes.
- Allowed tools and destinations.
- Data classification and retention.
- Spending ceiling, normally zero for paid actions.
- Approval requirements.
- Expiry and revocation behaviour.

Default deny when policy or permission is missing.

## Mandatory controls

1. Agents cannot grant or expand their own permissions.
2. Agents cannot increase their own budgets.
3. Agents cannot disable audit, review, monitoring or shutdown controls.
4. Agents cannot prevent or delay an owner initiated shutdown.
5. No self preservation, shutdown evasion or survival at any cost objective.
6. Paid actions require an approved budget and capability.
7. Public publishing requires human approval in the initial release.
8. Secrets must be stored in an approved secret manager, never in source or logs.
9. Untrusted documents and web content cannot alter system policy.
10. All consequential actions must be attributable to an actor, task and approval.

## Approval tiers

- Tier 0: read only research and local analysis within approved sources.
- Tier 1: internal drafts and reversible workspace changes.
- Tier 2: paid provider usage, external account changes, publishing or communication. Human approval required.
- Tier 3: production deployment, irreversible data changes, financial actions or security policy changes. Explicit owner approval and a documented rollback or recovery plan required.

The tiers are a starting policy and must be mapped to actual tool capabilities before implementation.

## Incident response

On suspected credential exposure, unauthorized action, fabricated evidence, policy bypass or runaway cost:
1. Stop affected agents and revoke relevant capabilities.
2. Preserve logs and evidence.
3. Notify the owner.
4. Identify scope and impact.
5. Correct the issue and rotate credentials where necessary.
6. Add a regression test and document the incident.
7. Resume only after explicit approval.

## Threat model

Architecture work must examine prompt injection, tool misuse, data exfiltration, credential leakage, privilege escalation, runaway loops, collusion, reward hacking, false consensus, provider outages and malicious or compromised dependencies.
