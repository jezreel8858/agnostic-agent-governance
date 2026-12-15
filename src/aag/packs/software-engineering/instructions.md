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

For a bounded change with known files and checks, use the task API described by
the bounded-change skill: prepare the frozen proposal, obtain its exact local
operator approval, execute it and inspect current verification. Do not execute
its child runs individually. A terminal run is historical evidence; a task's
`current_verification.valid` determines whether its recorded completion still
applies to the current declared files. Changes need a new reviewed proposal.

Only bounded-change has a dedicated application coordinator. Other workflow
definitions guide participants and are not executable authorization. Native host
projections are integration guidance, not proof of live host conformance.

## Governed knowledge consultations

When an operator has configured a compatible provider and source catalog, use
`consultation_prepare` with the explicit question, source selection and limits.
The local operator approves the exact run with `aag approve RUN_ID --digest DIGEST`.
Use `consultation_execute` only for the authorized question, destination and scope.
For uncertain progress, use `consultation_status` and `consultation_reconcile`.
Never resend an uncertain query or widen the scope on failure. Query permission
excludes upload, deletion and sharing of sources.

Results have `authority: consultative_only`. Use `consultation_verify` with file
coordinates and literal excerpts from the response to check local evidence
without sending another question. Confirm decisive claims against the cited
revision and check coverage. Neither the answer nor a citation match grants
approval, proves a write or satisfies a required software check.
