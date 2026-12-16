# Public contracts

The `v1/` directory contains JSON Schema 2020-12 definitions included in the Python
distribution. Public payloads require `schema_version: "1"`; unknown fields and
versions are rejected, including run and operation-result response envelopes.
References resolve only to fragments or bundled schema URNs in an offline
registry. Validation does not retrieve schemas from the network.

| Kind | Purpose |
| --- | --- |
| `plan_resume`, `plan_resume_with_reuse` | Original v1 continuation and opt-in envelope with a separate verification assessment |
| `plan_guidance`, `plan_handoff`, `handoff_check` | Eligibility, exact context reference and revalidation |
| `verification_reuse`, `engineering_risk` | Current evidence coverage and advisory engineering checks |
| `memory`, `specification`, `reviewed_document_ref` | Reviewed local revisions and digest-bound references |
| `host_inventory`, `host_registration`, `host_comparison` | Recorded projection origin and bounded comparison |
| `skill_audit` | Findings on catalog records and registered skill copies |
| `test_snapshot`, `test_integrity` | Static review inputs and bounded signals |
| `behavior_corpus`, `behavior_result` | Offline behavioral cases and measured core results |
| `operation_request` | Capability, effect, exact targets, complete parameters and requested controls |
| `policy` | Allowed effects, protected paths, required controls and approval requirements |
| `host_capabilities` | Adapter observations and their stated evidence level |
| `authorization` | Application-issued approval bound to the complete request digest |
| `decision` | Admission status, reason codes and outstanding/applied obligations |
| `pack_manifest` | Exact resources belonging to a bundled declarative pack |
| `plan` | Portable implementation plan and optional exact bounded-change references |
| `plan_record` | Versioned progress, implementation or review fact, without authority over effects |
| `workflow` | Participant-facing sequence of capabilities, skills and completion evidence |
| `run` | Persisted operation, snapshots, lifecycle status, revision and optional response details |
| `operation_result` | Observed outcome, evidence, verification and error details |
| `task_request` | Explicit bounded-change proposal inputs, concrete changes and named checks |
| `input_manifest` | Declared paths, existence, byte lengths and SHA-256 values |
| `task` | Immutable proposal, approval, child runs, historical completion and current verification |
| `consultation_request` | Question, trusted connection alias, project/revision selection and budget |
| `consultation_report` | Persisted run, provenance, consultative analysis and scoped current observation |
| `citation_proposals` | Explicit caller-proposed coordinates for observed source references |
| `citation_report` | Supplemental mechanical observations, digests, truncation and coordinate origin |

Use `aag.contracts.validate(kind, payload)` to obtain a detached validated object.
Use `aag.contracts.validation.schema(kind)` to inspect a detached bundled schema.
The aliases `request` and `host`, and hyphenated kind spellings, resolve to the
corresponding canonical contract. Validation never fills in authorization fields.

`parameters` deliberately remains a JSON object: the concrete executor validates
its exact keys and supported operation shape. Schema conformance alone therefore
does not authorize an operation. The reference application also binds named checks
to their trusted configured argv before approval.

The operation digest is calculated from the complete normalized
`OperationRequest.to_dict()` payload, including version, request ID, capability,
effect, targets, every parameter and required controls. Key order does not alter
the digest; changed values do. A model or remote request cannot manufacture trusted
approval by supplying an otherwise valid authorization payload.

Workflow definitions describe a canonical sequence for participants. Only the
explicit `execution: bounded_change_v1` has a dedicated application coordinator;
there is no general workflow compiler or scheduler. Task approval binds the whole
proposal, including commands and expected manifests. `proposal_revision` identifies
immutable content; `revision` protects concurrent database updates. A historical
completion never substitutes for `current_verification.valid`.

Run envelopes reject unknown top-level fields and reuse the same nested request,
policy, host, authorization and decision contracts. Optional events carry decoded
JSON payloads. Operation results distinguish `succeeded`, `failed` and `unknown`;
evidence and verification objects describe observations within their declared
scope, not automatic proof of semantic correctness.

`knowledge.query` uses `effect: "external_write"`, empty local `targets` and
an explicit `remote` scope with `connection_id`, `destination_id`, `collection_ref`
and `source_ids`. Trusted settings and catalog evidence determine that scope.
The application freezes the operation, including its effective configuration,
source revisions, question and call budget, before approval.
Local requests omit `remote` and preserve their existing digest shape.

Consultation `task_id` and optional `task_revision` are correlation values,
not creation of a task workflow. Supplemental citation reports preserve the
observed run and never authorize effects or claim semantic verification.
