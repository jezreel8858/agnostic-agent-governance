# Software engineering pack

`manifest.json` identifies the policy, common instructions, two workflow definitions
and independent Agent Skills. These files are the canonical sources for host projections.

Pack 1.9.0 refines planning, implementation, review and [initialize-aag](skills/initialize-aag/SKILL.md).
The optional engineering and Jira libraries remain separate. The standalone
ZIP works before AAG is installed. Both skill archives use the **distribution**
version and contain canonical directories. Use onboarding to install personal
copies with scoped names. A compact optional `responsibility` in each manifest
entry supplies the same role guidance to persistent instructions and MCP.
Only open the skill and references relevant to the current task.
For a new window follow the [selection guide](skills/initialize-aag/references/selection.md)
before requesting any change. The agent carries the exact reviewed selection
to the local CLI, including the anchor.
Use its [reconciliation guide](skills/initialize-aag/references/reconciliation.md)
when the window or project selection changes. Routine observation is read-only.

Pack 1.3.0 adds `planning` with a [plan reference](skills/planning/references/plan-contract.md)
and `implementation`. Use `code-review` in any authorized session. These roles
require no custom agent, server or active workflow. Skills are guidance for
consumer projects. The repository root's contributor instructions stay private
to AAG development. Runtime controls remain in the policy and application.

Pack 1.4.0 guides these roles across projects. Select the authorized project
explicitly, load its guidance on demand and keep evidence bound to its local plan.

Pack 1.7.0 adds [parallel work](skills/implementation/references/parallel-work.md)
for opt-in coordination. Preserve the exact project, worktree and participation
references across calls. Hosts still own chat routing and native edit targets.

Declare each skill's exact `skills/<id>/SKILL.md` and any optional `references`
as pack-relative `skills/<id>/references/<name>.md` paths in distribution order.
Use the existing two-line metadata format and relative Markdown links. Each
file is limited to 64 KiB. A skill can declare up to 16 references.

- `review`: inspect explicit file targets and return findings with evidence.
- `bounded-change`: prepare one frozen task, obtain its exact approval, apply the
  changes and verify all required named checks against the same input manifest.

Pack version 1.1.0 introduced the dedicated `bounded_change_v1` application coordinator
for bounded-change. Completion strings remain descriptive; they are not evaluated
as code. Other workflows guide participants. Skills supply semantic guidance and
do not grant capabilities or authorization. Individual operations remain available.

The default policy protects Git metadata and its listed governance paths. It
requires scoped structured reads, preimage checks for writes, and an exact command
allowlist for process execution. Process execution remains outside an OS sandbox.

Pack version 1.2.0 adds `knowledge.query` with `external_write` and the explicit
remote-scope, provenance, response-budget and result-observation controls.
The application binds the question, destination, selected sources, revisions
and budget before operator approval. Trusted configuration selects the optional
provider and catalog independently.
Consultative answers do not satisfy the workflows' software checks or grant
permission to change a project. This is an additive pack version, not a Python
package release or a general workflow scheduler.

Load the pack through `aag.packs.load_manifest()`, `load_policy()` and
`load_workflow("review")`. No discovery, download, global installation or provider
SDK is required by the pack.
