---
name: implementation
description: Implement an authorized fix, feature or planned task with focused validation and handoff for review.
---

# Implementation

In an ecosystem, check the shared plan with `ecosystem_plan_status` when
relevant. Reuse a valid project reference. Resolve a trusted root or
select via `ecosystem_projects` only if the reference is unknown.
Use its exact `project_ref` and local plan revision. Keep context and changes
within that scope and follow the target's `AGENTS.md` where present.

For a dedicated worktree or coordinated work, follow [parallel work](references/parallel-work.md)
before editing, on resume and after any transfer. Reuse the selected project and
returned context. Give the operator ready-to-run local steps for decisions.

1. Read the applicable project instructions and plan if present. Confirm the
   repository, baseline, scope and permissions. For a registered plan, retrieve
   the pertinent task with `plan_status` and `task_id`. Use `view=guidance`
   for dependencies, blockers and current checks. Follow the authorized scope.
   Before switching sessions, `view=handoff` returns a compact reference.
   Pass it back as `handoff` in the same view after context loss. Check changes
   and fetch only affected facts. A saved reference never proves freshness.
2. Separate a hypothetical regression from observed behavior. Trace a boundary
   input through the dependency and the public result. Compare the baseline
   and proposal against the same acceptance test. If the baseline already
   satisfies it, preserve the behavior and test. Resolve conflicting acceptance
   criteria with the operator. A project_ref identifies a project, never a commit.
   Trace the symptom to its cause. When permitted and feasible, reproduce
   the defect on the baseline and repeat the same case after the fix.
   Otherwise explain the gap. Apply the smallest complete solution and preserve other
   changes. Use authorized native tools for host work. For a governed task,
   follow `bounded-change` and its exact approvals. Never switch to a native
   edit or command to evade a required AAG control.
3. Add regressions for material risks. After a native create or edit, read back
   the changed content before testing. If a newly created file is empty, use
   an authorized edit on that file. Stop on unexpected content or uncertain
   ownership. Run focused checks within permission. Zero discovered tests do
   not establish a pass.
   Identify changed files, exact tested revision or manifest, results, gaps
   and next steps. Distinguish received reports from tests directly observed.
   Distinguish native work from AAG-observed checks. For registered plans use
   `plan_record` for progress and implementation evidence.
4. For joint review, record one implementation on the task covering the whole
   manifest. Hand off the plan ID, revision, task ID, record_id and binding_digest.
   Request review of the exact content when required or justified by risk. Use
   the host's available reviewer or hand off to a separate session. Address
   material findings within scope, revalidate and request a fresh verdict on
   the corrected content. Label any self-review explicitly.
