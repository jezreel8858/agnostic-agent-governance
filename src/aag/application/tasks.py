"""A bounded-change coordinator over the existing operation service and lifecycle."""

from __future__ import annotations

import getpass
from typing import TYPE_CHECKING

from aag.adapters.evidence.manifest import observe_manifest, observed_at
from aag.application.project import PROJECT_FILE, load_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import OperationRequest, Policy
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.tasks import (
    COMPLETION_KIND,
    completion_reasons,
    declared_paths,
    expected_manifest,
    task_identity,
)
from aag.packs import load_default_policy, load_workflow

if TYPE_CHECKING:
    from aag.application.service import GovernanceService


class BoundedChange:
    """One immutable proposal, one finite authorization, no retry or workflow interpreter."""

    def __init__(self, service: GovernanceService):
        self.service = service
        self.store = service.store
        self.workspace = service.workspace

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
        paths = tuple(sorted(set(declared_paths(request)) | {PROJECT_FILE}))
        identity = request["task_id"], request["proposal_revision"]
        input_digest = canonical_digest(request)
        with self.service.workspace_lock:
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
            workflow = load_workflow("bounded-change")
            if workflow.get("execution") != COMPLETION_KIND:
                raise GovernanceError("unsupported_task_workflow", "Explicit bounded-change semantics required")
            policy = load_default_policy().to_dict()
            _, project_digest = load_project(self.workspace)
            before = observe_manifest(self.workspace, paths)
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
                evaluated = self.service._evaluate_request({
                    "schema_version": "1", "request_id": f"task:{prefix}:{position}",
                    "capability": capability, "effect": effect,
                    "targets": targets, "parameters": parameters,
                }, prospective_targets=created)
                if evaluated["decision"]["status"] == "deny":
                    raise GovernanceError("operation_denied", ", ".join(evaluated["decision"]["reasons"]))
                operations.append({
                    **{key: evaluated[key] for key in ("request", "request_digest", "policy_digest",
                                                        "project_digest", "host")},
                    "policy": policy, "status": "pending_approval", "role": role,
                })
                planned.append({"position": position, "role": role, "request": evaluated["request"],
                                "request_digest": evaluated["request_digest"], "declared_inputs": inputs})
            proposal = {
                "schema_version": "1", "task_id": identity[0], "proposal_revision": identity[1],
                "objective": request["objective"], "workflow": "bounded-change",
                "workflow_digest": canonical_digest(workflow), "policy_digest": canonical_digest(policy),
                "project_digest": project_digest, "input_manifest": before, "expected_manifest": after,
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
        active = self.store.active_runs()
        if active:
            raise GovernanceError("workspace_busy", active[0]["run_id"])

    def _environment_reasons(self, task: dict) -> list[str]:
        proposal = task["proposal"]
        reasons = []
        try:
            _, current_project = load_project(self.workspace)
            if current_project != proposal["project_digest"]:
                reasons.append("project_changed")
            if canonical_digest(load_default_policy().to_dict()) != proposal["policy_digest"]:
                reasons.append("policy_changed")
            if canonical_digest(load_workflow("bounded-change")) != proposal["workflow_digest"]:
                reasons.append("workflow_changed")
        except (GovernanceError, OSError) as exc:
            reasons.append(getattr(exc, "code", "context_unavailable"))
        return reasons

    def approve(self, task_id: str, proposal_revision: int, expected_digest: str) -> dict:
        with self.service.workspace_lock:
            task = self._get(task_id, proposal_revision)
            if task["proposal_digest"] != expected_digest:
                raise GovernanceError("approval_digest_mismatch", "Review the exact task proposal")
            if not task["is_current"]:
                raise GovernanceError("task_superseded", "A newer proposal exists")
            if task["approval"] is not None:
                return self._report(task)
            self._require_idle()
            reasons = self._environment_reasons(task)
            if reasons:
                raise GovernanceError("task_context_changed", ", ".join(reasons))
            if observe_manifest(self.workspace, self._paths(task)) != task["proposal"]["input_manifest"]:
                raise GovernanceError("task_inputs_changed", "Review a new proposal for the current files")
            for entry in self.store.task_runs(task_id, proposal_revision):
                run = entry["run"]
                self.service._check_current(run)
                decision = evaluate(OperationRequest.from_dict(run["request"]),
                                    Policy.from_dict(run["policy"]), self.service.host)
                if decision.status == "deny":
                    raise GovernanceError("operation_denied", ", ".join(decision.reasons))
            approved = self.store.approve_task(
                task_id, proposal_revision, task["revision"], expected_digest, getpass.getuser(),
            )
            return self._report(approved)

    def status(self, task_id: str, proposal_revision: int) -> dict:
        with self.service.workspace_lock:
            return self._report(self._get(task_id, proposal_revision))

    def _report(self, task: dict) -> dict:
        entries = self.store.task_runs(task["task_id"], task["proposal_revision"])
        reasons = completion_reasons(task, entries)
        context_reasons = self._environment_reasons(task)
        reasons.extend(context_reasons)
        manifest = None
        try:
            manifest = observe_manifest(self.workspace, self._paths(task))
        except (GovernanceError, OSError) as exc:
            context_reasons.append(getattr(exc, "code", "inputs_unavailable"))
            reasons.append(context_reasons[-1])
        states = [entry["run"]["status"] for entry in entries]
        expected_now = task["proposal"]["expected_manifest"] if states[0] == "succeeded" else task["proposal"]["input_manifest"]
        if manifest != expected_now:
            context_reasons.append("task_inputs_changed")
        if manifest != task["proposal"]["expected_manifest"]:
            reasons.append("task_inputs_changed")
        if not task["is_current"]:
            reasons.append("task_superseded")
        if task["approval"] is None:
            reasons.append("task_not_approved")
        if task["completion"] is None:
            reasons.append("completion_not_recorded")
        else:
            completion = task["completion"]
            if (completion["task_id"] != task["task_id"]
                    or completion["proposal_revision"] != task["proposal_revision"]
                    or completion["proposal_digest"] != task["proposal_digest"]
                    or completion["manifest_digest"] != canonical_digest(task["proposal"]["expected_manifest"])
                    or completion["run_ids"] != [entry["run"]["run_id"] for entry in entries]):
                reasons.append("completion_binding_mismatch")
        active = self.store.active_runs()
        if active:
            reasons.append("workspace_has_unresolved_effects")
        valid = not reasons
        if not task["is_current"]:
            status = "superseded"
        elif "running" in states:
            status = "running"
        elif "needs_reconciliation" in states:
            status = "needs_reconciliation"
        elif "failed" in states:
            status = "failed"
        elif context_reasons:
            status = "stale"
        elif task["approval"] is None:
            status = "pending_approval"
        elif valid:
            status = "completed"
        elif all(state == "ready" for state in states):
            status = "ready"
        else:
            status = "incomplete"
        report = {
            **task, "status": status, "runs": entries,
            "current_verification": {"valid": valid, "reasons": sorted(set(reasons)),
                                     "observed_at": observed_at(), "manifest": manifest},
        }
        return validate("task", report)

    def execute(self, task_id: str, proposal_revision: int) -> dict:
        with self.service.workspace_lock:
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
            binding = {"task_id": task_id, "proposal_revision": proposal_revision,
                       "proposal_digest": task["proposal_digest"], "manifest_digest": canonical_digest(expected)}
            for entry in self.store.task_runs(task_id, proposal_revision):
                run = entry["run"]
                if run["status"] == "succeeded":
                    continue
                if run["status"] != "ready":
                    return self._report(task)
                # Write preconditions and check inputs are re-observed while holding
                # the same interprocess lock used by every mediated operation.
                if self._environment_reasons(task):
                    return self._report(task)
                expected_inputs = task["proposal"]["input_manifest"] if entry["role"] == "apply" else expected
                if observe_manifest(self.workspace, self._paths(task)) != expected_inputs:
                    return self._report(task)
                if entry["role"] == "verify":
                    applied = self.store.task_runs(task_id, proposal_revision)[0]["run"]
                    kind = (applied.get("result") or {}).get("verification", {}).get("kind")
                    if kind not in {"content_sha256", "reconciled_content_sha256"}:
                        return self._report(task)
                result = self.service._execute_run(run["run_id"], task_inputs={
                    "paths": self._paths(task), "expected": expected, "binding": binding,
                } if entry["role"] == "verify" else None)
                if result["status"] != "succeeded":
                    return self._report(task)
            entries = self.store.task_runs(task_id, proposal_revision)
            if (completion_reasons(task, entries) or self._environment_reasons(task)
                    or observe_manifest(self.workspace, self._paths(task)) != expected):
                return self._report(task)
            if task["completion"] is None:
                task = self.store.record_task_completion(task_id, proposal_revision, task["revision"], {
                    "schema_version": "1", "kind": COMPLETION_KIND,
                    "task_id": task_id, "proposal_revision": proposal_revision,
                    "proposal_digest": task["proposal_digest"], "manifest_digest": canonical_digest(expected),
                    "run_ids": [entry["run"]["run_id"] for entry in entries], "verified_at": observed_at(),
                })
            return self._report(task)

    def reconcile(self, task_id: str, proposal_revision: int) -> dict:
        with self.service.workspace_lock:
            task = self._get(task_id, proposal_revision)
            for entry in self.store.task_runs(task_id, proposal_revision):
                if entry["run"]["status"] == "running":
                    raise GovernanceError("execution_may_be_active", "Stop the executor before operator resolution")
            for entry in self.store.task_runs(task_id, proposal_revision):
                if entry["run"]["status"] == "needs_reconciliation":
                    self.service._reconcile_run(entry["run"]["run_id"])
            return self._report(task)
