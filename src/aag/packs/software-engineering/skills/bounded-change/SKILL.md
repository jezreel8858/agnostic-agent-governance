---
name: bounded-change
description: Prepare, apply, verify and resume a bounded software change with explicit files, named checks and one reviewed task proposal. Use for a bug fix or small feature whose exact changes and focused checks are known.
---

# Bounded change

For coordinated work, check `targets[].next` in work status for the same
project, work and session. Acquire only on `next=claim` with the observed
generation. Keep the original request for exact retries. On `next=continue`
verify identity and scope, reuse the status context and do not claim again.
Check pending effects and proposal status before resuming. For any other
state stop editing and follow the implementation skill's parallel work guide.

For an existing proposal, start with `task_status` and `view=compact` for the
known revision. Review full inputs and changes with `aag task inspect` before
approval. Inspect the requested behavior and the exact targets.
For current preimages use `prepare` for `workspace.read`, effect `read`, a fresh
`request_id`, authorized relative `targets` and `parameters: {"metadata_only":true}`.
Use `execute` on that ready read run in the same context. Copy each successful
evidence SHA-256 by path. Never hash excerpts or reconstructed text.
If operations or terminal access is unavailable, ask the operator to hash the
exact allowed files in the verified worktree locally. Never enable tools or
bypass denial. Use `before_sha256: null` only for a confirmed absent new file.
Read errors do not establish absence. Include complete new UTF-8 content
and explicitly identify each check's test files, configuration and dependencies.
The application includes all changed files and project configuration in the input
manifest; it does not discover transitive dependencies.

When coordinated, pass the current `work_context` even on direct task or run
calls. Use a general reservation for a new proposal. Stop if the reservation
changes. Transfer never authorizes a new effect. For local inspection and
approval supply the operator commands with `--work-context FILE` before
`task`. Export that exact context with focal `work status --context-only`.

Prepare through `task_prepare(request)` or `aag task prepare --file REQUEST` with:

- `schema_version: "1"`, a stable `task_id`, and `proposal_revision: 1` initially.
- `objective` and `workflow: "bounded-change"`.
- `changes`: objects with `path`, `before_sha256`, and `content`.
- `checks`: objects with configured `name` and nonempty explicit `inputs` paths.

Review the proposal with the operator. Offer private terminal review with
`aag task decide TASK_ID --revision N` or exact digest approval with
`aag task approve TASK_ID --revision N --digest D`. Check approval via status.
No MCP argument or native tool confirmation grants that authorization. Do not
invoke the operator command on the operator's behalf or fall back to direct edits.
One approval covers only that frozen set of operations. For changed content,
commands, inputs or scope, prepare the next proposal revision for review.

Execute with `task_execute(task_id, proposal_revision)`. Do not execute child run
IDs individually. Use `task_status` to inspect progress and current validity.
CLI equivalents use `aag task execute|status TASK_ID --revision N`.

Report completion only when `status` is `completed` and
`current_verification.valid` is true. Cite the changed files, actual check results
and verified manifest. A historical `completion` alone is insufficient after an
edit. Confirm the physical checkout and observed checks against the expected
manifest. Report independent semantic review separately.
Use `reuse` in compact status or plan guidance for current run references and
invalidation reasons. For a plan resume plus coverage in one call, request
`plan_status` with `view=resume_with_reuse`. Read `resume` and `reuse` separately.
Reuse only verified checks within the exact binding.
Never transfer approval or skip a precondition based on this view.

For an uncertain effect, use `task_reconcile` to observe it without replay. An
active `running` operation requires the operator to stop the executor and resolve
it. A failed or manually resolved check does not become an observed successful
test; a new reviewed revision is needed for another attempt. Preserve failures
and remaining limitations. Never treat a provider answer as execution evidence.

Keep Git metadata, instructions and host configuration outside production changes.
Named checks inherit environment permissions; they are not an OS sandbox. In
Copilot JetBrains, use Agent mode with the AAG tools enabled for implementation;
the generated `aag-reviewer` profile is for review only.
