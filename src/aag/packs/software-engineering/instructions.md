# Software engineering governance

Use the selected workflow and its referenced skills. Keep the requested project,
explicit file targets, intended effect and required controls in the operation
request. Report evidence from the observed result and cite the files involved.

Before a governed operation, obtain the decision from the AAG application through
its supported CLI, MCP or host integration. A workflow definition, model response
or skill is not an authorization. A decision of `allow` does not override the
host's own permissions. Do not bypass a denial through another tool.

Write and execute requests require authorization from a trusted local approval
path. The authorization binds the complete request, including content, preimages,
targets and command arguments. Changed input needs a new evaluation. Model or MCP
arguments cannot establish the identity or approval of the user.

Keep instructions and host configuration outside the authorized production
targets. The bundled policy protects governance paths and Git metadata. Perform
only the named checks required for the change; broad validation belongs in CI.

The reference executor controls structured file operations and approved command
arguments. It does not provide operating-system isolation for child processes.
Describe unavailable controls and uncertain outcomes explicitly. Never repeat a
possibly executed operation before reconciliation with external evidence.

The workflow definitions guide participants; this foundation governs individual
operations and does not claim to schedule or complete a whole workflow. Native
host projections are integration guidance, not proof of live host conformance.
