# Zakshub Repository Reuse Policy

## Rule

Before implementing a capability, inspect the Zakshub repositories that plausibly own it. Reuse a capability only when it is relevant, compatible, maintainable and permitted. Do not merge unrelated repositories or copy whole systems into Avengers Assemble.

## Known capability references

| Repository | Potential reuse | Boundary |
|---|---|---|
| [project-os](https://github.com/zakshub/project-os) | Project lifecycle, issue standards, Antigravity delivery rules and templates | Canonical shared process; reference it rather than duplicating its manual |
| [seo](https://github.com/zakshub/seo) | Web venture research, evidence collection, approval gates and SEO business workflows | Separate autonomous web venture product; inspect interfaces before integration |
| [designer](https://github.com/zakshub/designer) | UX judgment, design evidence, review and design intelligence | Canonical design resource; do not modify without explicit approval |
| [studio](https://github.com/zakshub/studio) | Image generation, editing, production planning, visual quality control and provenance | Canonical image production resource; do not duplicate its production brain |
| [agent48](https://github.com/zakshub/agent48) | Potential agent runtime, messaging or orchestration patterns | Inspect current implementation and constraints before considering reuse |

This is an initial shortlist, not a complete organization audit or an assertion that these capabilities are integration ready.

## Reuse decision checklist

Before reuse, record:
1. Capability needed and user outcome.
2. Candidate repository and exact files, APIs or service boundary.
3. License, ownership, visibility and permission constraints.
4. Technical compatibility and dependency cost.
5. Runtime coupling, security and data boundaries.
6. Whether reference, package, API integration or selective adaptation is best.
7. Maintenance owner and versioning strategy.

## Preferred integration order

1. Reuse a documented external API or stable package.
2. Reuse a separately deployable service through a documented interface.
3. Reuse a small compatible module with clear provenance and tests.
4. Use a documented design pattern or process reference.
5. Build a new local capability when no suitable reusable implementation exists.

Avoid copying code merely because it exists. Avoid creating cross repository dependencies without a clear operational benefit.

## Protected repositories

Treat designer and studio as canonical protected resources under Project OS policy. Read and reference them as permitted. Do not modify them without explicit owner approval.
