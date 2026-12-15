---
name: planning
description: Plan a change or migration for implementation in this or another session. Use when decisions, dependencies or risk warrant an explicit plan.
---

# Planning

For a trivial change, state the intended outcome and relevant check briefly.
Skip formal sections that add no value.

For a substantial change, confirm the objective, repository, baseline revision,
scope, requirements and acceptance criteria. Read the applicable instructions,
contracts, code and tests. Cite evidence behind the architectural decisions.
Identify affected files and interfaces, assumptions and unresolved limits.

Divide the change into complete implementable tasks with stable IDs, explicit
dependencies, acceptance criteria and focused validations. Indicate where risk
or policy calls for review. Include compatibility, migration and rollback only
as relevant. Leave enough context for another session to act without repeating
the investigation.

For a portable handoff, use the [plan contract](references/plan-contract.md).
Share the exact revision and any open decisions. A plan confers no permission
to execute or publish.
