---
name: bounded-change
description: Apply a local change within explicit file targets after trusted authorization, then report observed focal verification results.
---

# Bounded change

Understand the requested behavior and inspect the exact targets. Prepare a change
with the observed preimage digest for every existing file; a null preimage means
create-only. Include the complete new content in the request that will be reviewed.

Obtain the application decision and the trusted authorization required for the
effect. Preserve every authorized field. If targets, contents, preimages or
verification arguments change, re-evaluate the new request before acting.

Apply the change through the supported structured executor. Keep Git metadata,
governance instructions and host configuration outside the production scope.
Execute only explicitly authorized named checks. An approved command is not an
operating-system sandbox and must not be described as one.

Report the changed files and the observed verification result. If an interruption
leaves the effect uncertain, stop and reconcile with external evidence; do not
automatically repeat the write or command. Surface failed checks and remaining
limitations without fabricating a successful completion.
