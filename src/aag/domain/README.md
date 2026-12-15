# Domain

This module contains pure admission and lifecycle rules. It performs no filesystem,
network, subprocess or provider-SDK operations.

## Public values and rules

- `models.py`: frozen request, policy, host capability, authorization and decision
  dataclasses with `from_dict()` and `to_dict()` boundaries.
- `policy.evaluate()`: produces `allow`, `require_approval` or `deny` from supplied
  facts. Host controls and authorization sources must be established by the caller.
- `scope.validate_relative_target()`: rejects absolute paths, traversal, Windows
  streams/device names and ambiguous portable spellings. Physical link checks and
  filesystem containment are executor responsibilities.
- `serialization.canonical_digest()`: binds every field of a JSON object using
  SHA-256 over UTF-8, sorted keys and compact JSON. NaN, infinities, non-string keys
  and non-JSON values are rejected. The request digest uses `request.to_dict()`.
- `lifecycle.transition()`: validates the single operational state machine.
- `knowledge.py` defines the remote scope rules for external consultations.
  Provider protocols and catalog artifact formats belong to adapters.
- `tasks.py` binds verification to task inputs and evaluates current validity.

`read` can inspect explicitly selected governance files. Effects that may mutate
cannot target the protected names and prefixes in the policy. `write`, `execute`
and `external_write` always require a matching authorization, even if a policy's
approval list is empty. Capabilities, required controls and an explicit target
scope must be available before admission. The default pack does not allow external
writes for arbitrary capabilities; `knowledge.query` is its explicit remote
consultation capability, with empty local targets and a bounded `remote` scope.
It requires exact approval and the controls `remote_scope`, `source_provenance`,
`response_budget` and `result_observation`.

The application owns the origin of approvals. A model-created authorization object
is not trusted merely because it passes schema validation. A decision does not
override the host's permissions or prove OS isolation.

## Lifecycle

An operation is prepared as `pending_approval` or `ready`. Approval can move it to
`ready`; execution moves it to `running`, then to `succeeded`, `failed` or
`needs_reconciliation`. Uncertain effects can only resolve to a terminal outcome
with evidence. They cannot transition back to an executable state. Idempotent
queries and durable revision checks belong to the application/storage boundary.

Dataclass attributes are frozen and JSON input/output is defensively copied.
Embedded parameter dictionaries are not an in-process security boundary; the
application rechecks the complete persisted digest before executing.
