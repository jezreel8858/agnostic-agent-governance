# Software engineering pack

`manifest.json` identifies the policy, common instructions, two workflow definitions
and their Agent Skills. These files are the canonical sources for host projections.

- `review`: inspect explicit file targets and return findings with evidence.
- `bounded-change`: inspect, request an authorized write, and run a focal named check.

The workflows guide participants. The foundation evaluates and records individual
operations; it does not claim to schedule a whole workflow. Skills supply semantic
guidance and do not grant capabilities or authorization.

The default policy protects Git metadata and governance/host configuration. It
requires scoped structured reads, preimage checks for writes, and an exact command
allowlist for process execution. Process execution remains outside an OS sandbox.

Load the pack through `aag.packs.load_manifest()`, `load_policy()` and
`load_workflow("review")`. No discovery, download, global installation or provider
SDK is required by the pack.
