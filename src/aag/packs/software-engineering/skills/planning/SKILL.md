---
name: planning
description: Plan a change or migration for implementation in this or another session. Use when decisions, dependencies or risk warrant an explicit plan.
---

# Planning

For a trivial change, state the intended outcome and relevant check briefly.
Skip formal sections that add no value. Resume a known plan directly with
`plan_status` and `view=resume`. Use `plan_list` for discovery only.

For a substantial change, confirm the objective, repository, baseline revision,
scope, requirements and acceptance criteria. Read the applicable instructions,
contracts, code and tests. Cite evidence behind the architectural decisions.
Identify affected files and interfaces, assumptions and unresolved limits.

In an ecosystem, confirm each authorized target before investigating. Use
`ecosystem_projects` if needed and pass its exact `project_ref` to project tools.
Read only that project's relevant context, including applicable `AGENTS.md`.

Divide the change into complete implementable tasks with stable IDs, explicit
dependencies, acceptance criteria and focused validations. Indicate where risk
or policy calls for review. Include compatibility, migration and rollback only
as relevant. Leave enough context for another session to act without repeating
the investigation.

For a portable handoff, use the [plan contract](references/plan-contract.md).
Share the exact revision and any open decisions. A plan confers no permission
to execute or publish.

For cross-project work, keep one local plan per target. Save a shared JSON
document in an authorized location linking project references, plan IDs,
revisions, digests and cross-project task dependencies. Check it with
`ecosystem_plan_status` before handoff.
