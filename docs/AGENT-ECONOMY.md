# Agent Economy

## Purpose

The economy is a transparent mechanism for allocating limited simulated resources, recording work and comparing performance. It must not create incentives to deceive, evade controls or maximize revenue at any cost.

## Two separate ledgers

### Virtual ledger

An internal simulation unit called a credit may be allocated to tasks, budgets, rewards and penalties. Credits have no cash value and cannot be redeemed or transferred outside the simulation.

### Actual cost ledger

Record real expenditure separately, including model usage, API calls, hosting, storage and third party services. Capture provider, model, operation, usage when available, currency, amount, timestamp and approval reference.

Never combine virtual credits and real currency in one balance.

## Proposed mechanisms

- Budget allocation: a bounded credit allowance for a role, project or task.
- Task bounty: credits released only after acceptance against declared criteria.
- Operating cost: simulated resource charge for measured or estimated effort, clearly labelled.
- Reputation: a separate quality and reliability signal, not spendable currency.
- Collaboration reward: shared credit allocation when multiple agents materially contribute.
- Competitive bids: optional proposals for a task, evaluated for expected quality, time and cost.
- Investment allocation: controlled experiments funded from a limited virtual pool.
- Penalties: correction of erroneous ledger entries or reduced future allocation after verified failures; never punitive for raising safety concerns or reporting uncertainty.

## Performance model

Use role specific scorecards. Candidate dimensions:

- Accuracy and evidence quality.
- Acceptance rate and correction rate.
- Reliability and task completion.
- Time and resource efficiency.
- User or reviewer value.
- Policy compliance and safety.
- Collaboration quality.

Revenue is relevant to business roles but is not a universal measure. Fact checking, security and governance create value by reducing risk.

## Anti gaming rules

- No reward for message volume, token volume or activity without accepted outcomes.
- No reward for hiding failures, fabricating evidence or bypassing approval.
- Do not punish agents for escalating a legitimate risk.
- Prevent self approval and circular reward schemes.
- Log score changes and preserve the rubric version.
- Evaluate quality over a meaningful sample before changing budgets.

## Initial release boundary

Start with a simulated ledger and fixed budgets. No real agent payments, financial accounts, crypto, autonomous purchases or self assigned budgets. The human owner approves any future connection to real spending.
