# Software engineering pack

`manifest.json` identifies the policy, common instructions, two workflow definitions
and their Agent Skills. These files are the canonical sources for host projections.

- `review`: inspect explicit file targets and return findings with evidence.
- `bounded-change`: prepare one frozen task, obtain its exact approval, apply the
  changes and verify all required named checks against the same input manifest.

Pack version 1.1.0 introduced the dedicated `bounded_change_v1` application coordinator
for bounded-change. Completion strings remain descriptive; they are not evaluated
as code. Other workflows guide participants. Skills supply semantic guidance and
do not grant capabilities or authorization. Individual operations remain available.

The default policy protects Git metadata and governance/host configuration. It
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
