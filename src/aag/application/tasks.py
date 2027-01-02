"""Bounded-change proposals and their aggregate evidence."""

from __future__ import annotations

import getpass
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aag.application.operations import Operations
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import OperationRequest
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.tasks import (
    COMPLETION_KIND,
    check_inputs,
    completion_reasons,
    current_verification,
    declared_paths,
    expected_manifest,
    task_identity,
    verification_binding,
    write_observed,
)

if TYPE_CHECKING:
    from aag.adapters.storage.sqlite import RunStore


@dataclass(kw_only=True)
class BoundedChange:
    """One immutable proposal, one finite authorization, no retry or workflow interpreter."""

    operations: Operations
    store: RunStore
    lock: AbstractContextManager
    observe: Callable[[tuple[str, ...] | list[str]], dict]
    now: Callable[[], str]
    workflow: Callable[[], dict]
    reservation: Callable[[str, int], str]

    def _get(self, task_id: str, proposal_revision: int) -> dict:
        task_identity(task_id, proposal_revision)
        task = self.store.get_task(task_id, proposal_revision)
        proposal = task["proposal"]
        if (canonical_digest(proposal) != task["proposal_digest"]
                or proposal["task_id"] != task_id
                or proposal["proposal_revision"] != proposal_revision
                or proposal["completion_kind"] != COMPLETION_KIND):
            raise GovernanceError("stored_task_mismatch", "The stored proposal binding differs")
        return task

    @staticmethod
    def _paths(task: dict) -> list[str]:
        return [item["path"] for item in task["proposal"]["input_manifest"]["files"]]

    def prepare(self, payload: dict) -> dict:
        request = validate("task_request", payload)
        if len(canonical_json(request).encode("utf-8")) > 4_194_304:
            raise GovernanceError("request_too_large", "Maximum task input size is 4 MiB")
        declared = declared_paths(request)
        identity = request["task_id"], request["proposal_revision"]
        input_digest = canonical_digest(request)
        with self.lock:
            try:
                previous = self._get(*identity)
            except GovernanceError as exc:
                if exc.code != "task_not_found":
                    raise
            else:
                if previous["input_digest"] != input_digest:
                    raise GovernanceError("idempotency_conflict", "Use a new proposal revision for changes")
                return self._report(previous)
            self._require_idle()
            workflow = self.workflow()
            if workflow.get("execution") != COMPLETION_KIND:
                raise GovernanceError("unsupported_task_workflow", "Explicit bounded-change semantics required")
            context = self.operations.context()
            paths = tuple(sorted(set(declared) | {context.project_file}))
            before = self.observe(paths)
            after = expected_manifest(before, request["changes"])
            # A missing input is only meaningful when the reviewed proposal creates it.
            created = frozenset(c["path"] for c in request["changes"] if c["before_sha256"] is None)
            missing = [item["path"] for item in before["files"]
                       if not item["exists"] and item["path"] not in created]
            if missing:
                raise GovernanceError("task_input_missing", ", ".join(missing))
            targets = sorted(c["path"] for c in request["changes"])
            operations = []
            planned = []
            definitions = [("apply", "workspace.write", "write", {"changes": request["changes"]}, [])]
            definitions.extend(("verify", "process.execute", "execute", {"check": check["name"]},
                                sorted(check["inputs"])) for check in request["checks"])
            prefix = canonical_digest({"task_id": identity[0], "proposal_revision": identity[1]})
            for position, (role, capability, effect, parameters, inputs) in enumerate(definitions):
                snapshot, _ = self.operations.plan({
                    "schema_version": "1", "request_id": f"task:{prefix}:{position}",
                    "capability": capability, "effect": effect,
                    "targets": targets, "parameters": parameters,
                }, context, prospective_targets=created)
                operations.append({**snapshot, "role": role})
                planned.append({"position": position, "role": role, "request": snapshot["request"],
                                "request_digest": snapshot["request_digest"], "declared_inputs": inputs})
            proposal = {
                "schema_version": "1", "task_id": identity[0], "proposal_revision": identity[1],
                "objective": request["objective"], "workflow": "bounded-change",
                "workflow_digest": canonical_digest(workflow), "policy_digest": context.policy_digest,
                "project_digest": context.project_digest, "input_manifest": before, "expected_manifest": after,
                "operations": planned, "completion_kind": COMPLETION_KIND,
            }
            if len(canonical_json(proposal).encode("utf-8")) > 4_194_304:
                raise GovernanceError("request_too_large", "Maximum normalized task proposal size is 4 MiB")
            task = self.store.prepare_task(
                task_id=identity[0], proposal_revision=identity[1], input_digest=input_digest,
                proposal_digest=canonical_digest(proposal), proposal=proposal, operations=operations,
            )
            return self._report(task)

    def _require_idle(self) -> None:
        blocker = self.store.local_blocker()
        if blocker is not None:
            raise GovernanceError("workspace_busy", blocker)

    def _environment(self, task: dict, pending: set[int], *,
                     check_controls: bool = True) -> tuple[list[str], list[dict]]:
        proposal = task["proposal"]
        reasons = []
        checks = {op["position"]: {"position": op["position"], "configured": "unknown",
                                   "executable": "unknown"}
                  for op in proposal["operations"] if op["role"] == "verify"}
        try:
            context = self.operations.context()
            reasons.extend(context.changes(proposal))
            for operation in proposal["operations"]:
                check = checks.get(operation["position"])
                try:
                    request = context.bind(OperationRequest.from_dict(operation["request"]))
                except GovernanceError as exc:
                    if check and exc.code in {"check_not_configured", "check_configuration_mismatch"}:
                        check["configured"] = "missing" if exc.code == "check_not_configured" else "changed"
                    raise
                if check:
                    check["configured"] = "verified"
                if check_controls and evaluate(request, context.policy, self.operations.host).status == "deny":
                    reasons.append("control_unavailable")
                    break
                # Probe only the current bound configuration. Completed checks are
                # historical evidence and never require today's executable.
                if check and operation["position"] in pending:
                    found = self.operations.executor.command_available(
                        self.operations.workspace, request.parameters["argv"][0])
                    if found is not None:
                        check["executable"] = "available" if found else "unavailable"
                    if found is False:
                        reasons.append("check_unavailable")
            if canonical_digest(self.workflow()) != proposal["workflow_digest"]:
                reasons.append("workflow_changed")
        except (GovernanceError, OSError) as exc:
            reasons.append(getattr(exc, "code", "context_unavailable"))
        return list(dict.fromkeys(reasons)), list(checks.values())

    @staticmethod
    def _pending(entries):
        return {entry["position"] for entry in entries if entry["role"] == "verify"
                and entry["run"]["status"] in {"pending_approval", "ready"}}

    def approve(self, task_id: str, proposal_revision: int, expected_digest: str) -> dict:
        with self.lock:
            task = self._get(task_id, proposal_revision)
            if task["proposal_digest"] != expected_digest:
                raise GovernanceError("approval_digest_mismatch", "Review the exact task proposal")
            if not task["is_current"]:
                raise GovernanceError("task_superseded", "A newer proposal exists")
            if task["approval"] is not None:
                return self._report(task)
            self._require_idle()
            # check_approval below enforces the decision with the original error code.
            entries = self.store.task_runs(task_id, proposal_revision)
            reasons, _ = self._environment(task, self._pending(entries), check_controls=False)
            if reasons:
                raise GovernanceError("task_context_changed", ", ".join(reasons))
            if self.observe(self._paths(task)) != task["proposal"]["input_manifest"]:
                raise GovernanceError("task_inputs_changed", "Review a new proposal for the current files")
            for entry in entries:
                self.operations.check_approval(entry["run"])
            approved = self.store.approve_task(
                task_id, proposal_revision, task["revision"], expected_digest, getpass.getuser(),
            )
            return self._report(approved)

    def status(self, task_id: str, proposal_revision: int) -> dict:
        with self.lock:
            return self._report(self._get(task_id, proposal_revision))

    def _report(self, task: dict) -> dict:
        entries = self.store.task_runs(task["task_id"], task["proposal_revision"])
        context_reasons, checks = self._environment(task, self._pending(entries))
        manifest = None
        try:
            manifest = self.observe(self._paths(task))
        except (GovernanceError, OSError) as exc:
            context_reasons.append(getattr(exc, "code", "inputs_unavailable"))
        status, reasons = current_verification(
            task, entries, manifest, context_reasons, workspace_binding=self.store.evidence_scope(),
            unresolved=self.store.local_blocker() is not None,
        )
        inputs = check_inputs(task, entries, manifest)
        for check in checks:
            check["inputs"] = inputs[check["position"]]
        readiness = {
            "proposal": "verified",
            "reservation": self.reservation(task["task_id"], task["proposal_revision"]),
            "environment": "unknown", "checks": checks,
        }
        return validate("task", {
            **task, "status": status, "runs": entries,
            "readiness": readiness,
            "current_verification": {"valid": not reasons, "reasons": reasons,
                                     "observed_at": self.now(), "manifest": manifest},
        })

    def execute(self, task_id: str, proposal_revision: int) -> dict:
        with self.lock:
            task = self._get(task_id, proposal_revision)
            if not task["is_current"]:
                raise GovernanceError("task_superseded", "Execute the current reviewed proposal")
            if task["approval"] is None:
                raise GovernanceError("task_approval_required", "Approve the exact proposal first")
            report = self._report(task)
            if report["status"] in {"completed", "failed", "stale", "running", "needs_reconciliation"}:
                return report
            self._require_idle()
            expected = task["proposal"]["expected_manifest"]
            binding = verification_binding(task)
            paths = self._paths(task)
            pending = self._pending(report["runs"])
            for entry in report["runs"]:
                run = entry["run"]
                if run["status"] == "succeeded":
                    continue
                if run["status"] != "ready":
                    return self._report(task)
                # Write preconditions and check inputs are re-observed while holding
                # the same interprocess lock used by every mediated operation.
                reasons, _ = self._environment(task, pending)
                if reasons:
                    return self._report(task)
                expected_inputs = task["proposal"]["input_manifest"] if entry["role"] == "apply" else expected
                if self.observe(paths) != expected_inputs:
                    return self._report(task)
                inputs = None
                if entry["role"] == "verify":
                    applied = self.store.task_runs(task_id, proposal_revision)[0]["run"]
                    if not write_observed(applied):
                        return self._report(task)
                    inputs = {"paths": paths, "expected": expected, "binding": binding,
                              "workspace_binding": self.store.evidence_scope()}
                result = self.operations.execute(
                    run["run_id"], owner=(task_id, proposal_revision), task_inputs=inputs,
                )
                if result["status"] != "succeeded":
                    return self._report(task)
                pending.discard(entry["position"])
            entries = self.store.task_runs(task_id, proposal_revision)
            if (completion_reasons(task, entries, workspace_binding=self.store.evidence_scope())
                    or self._environment(task, set())[0]
                    or self.observe(paths) != expected):
                return self._report(task)
            if task["completion"] is None:
                task = self.store.record_task_completion(task_id, proposal_revision, task["revision"], {
                    "schema_version": "1", "kind": COMPLETION_KIND, **binding,
                    "run_ids": [entry["run"]["run_id"] for entry in entries], "verified_at": self.now(),
                })
            return self._report(task)

    def reconcile(self, task_id: str, proposal_revision: int) -> dict:
        with self.lock:
            task = self._get(task_id, proposal_revision)
            entries = self.store.task_runs(task_id, proposal_revision)
            if any(entry["run"]["status"] == "running" for entry in entries):
                raise GovernanceError("execution_may_be_active", "Stop the executor before operator resolution")
            for entry in entries:
                if entry["run"]["status"] == "needs_reconciliation":
                    self.operations.reconcile(entry["run"]["run_id"])
            return self._report(task)
