"""Authoritative application lifecycle shared by CLI and MCP."""

from __future__ import annotations

import getpass
import hashlib
import json
import uuid
from pathlib import Path

from aag.adapters.evidence.filesystem import workspace_root
from aag.adapters.evidence.manifest import observe_manifest
from aag.adapters.execution import local
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import resolve_paths
from aag.adapters.storage.sqlite import RunStore
from aag.application.project import check_parameters, load_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import Authorization, OperationRequest, Policy
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


class GovernanceService:
    """Coordinate trusted local adapters; model-supplied approvals are never accepted.

    ``approve`` and ``resolve`` are operator APIs, deliberately absent from MCP.
    The local operator and the installation are trusted. A user/agent with full
    shell access to this same account is not isolated by this Python object.
    """

    def __init__(self, workspace: Path, runtime_dir: Path | None = None,
                 config_file: Path | None = None):
        self.workspace = workspace_root(Path(workspace))
        self.paths = resolve_paths(runtime_dir, config_file)
        for path in (self.paths.state, self.paths.cache, self.paths.temporary, self.paths.logs):
            if path.resolve().is_relative_to(self.workspace):
                raise GovernanceError("runtime_inside_workspace", str(path))
        self.paths.ensure()
        workspace_id = hashlib.sha256(str(self.workspace).encode("utf-8")).hexdigest()
        self.store = RunStore(self.paths.state / "workspaces" / workspace_id / "runs.sqlite3")
        self.workspace_lock = WorkspaceLock(self.store.database.with_suffix(".sqlite3.lock"))
        self.host = local.capabilities()

    def _request(self, payload: dict, *,
                 prospective_targets: frozenset[str] = frozenset()) -> tuple[OperationRequest, str]:
        validate("request", payload)
        project, project_digest = load_project(self.workspace)
        request = OperationRequest.from_dict(payload)
        # Resolve a named check BEFORE approval; argv/configuration are part of the digest.
        if request.capability == "process.execute":
            params = request.parameters
            if set(params) not in ({"check"}, {"check", "argv", "timeout_seconds", "configuration_digest"}):
                raise GovernanceError("invalid_operation_parameters", "Provide a named check")
            name = params.get("check")
            if not isinstance(name, str):
                raise GovernanceError("invalid_operation_parameters", "check must be a string")
            bound = check_parameters(project, project_digest, name)
            if set(params) != {"check"} and params != bound:
                raise GovernanceError("check_configuration_mismatch", name)
            enriched = request.to_dict()
            enriched["parameters"] = bound
            request = OperationRequest.from_dict(enriched)
        if len(json.dumps(request.to_dict(), ensure_ascii=False).encode("utf-8")) > 4_194_304:
            raise GovernanceError("request_too_large", "Maximum normalized request size is 4 MiB")
        local.validate_operation(self.workspace, request, prospective_targets=prospective_targets)
        return request, project_digest

    def evaluate_request(self, payload: dict) -> dict:
        return self._evaluate_request(payload)

    def _evaluate_request(self, payload: dict, *,
                          prospective_targets: frozenset[str] = frozenset()) -> dict:
        request, project_digest = self._request(payload, prospective_targets=prospective_targets)
        policy = load_default_policy()
        decision = evaluate(request, policy, self.host)
        return {"request": request.to_dict(), "request_digest": canonical_digest(request.to_dict()),
                "policy_digest": canonical_digest(policy.to_dict()), "project_digest": project_digest,
                "decision": decision.to_dict(), "host": self.host.to_dict(), "diagnostic_only": True}

    def prepare(self, request: dict) -> dict:
        evaluated = self.evaluate_request(request)
        decision = evaluated["decision"]
        if decision["status"] == "deny":
            raise GovernanceError("operation_denied", ", ".join(decision["reasons"]))
        row = self.store.prepare(
            request=evaluated["request"], request_digest=evaluated["request_digest"],
            policy=load_default_policy().to_dict(), policy_digest=evaluated["policy_digest"],
            project_digest=evaluated["project_digest"], host=evaluated["host"],
            status="ready" if decision["status"] == "allow" else "pending_approval",
        )
        return {**row, "decision": decision}

    def status(self, run_id: str) -> dict:
        row = self.store.get(run_id)
        return {**row, "events": self.store.events(run_id)}

    def approve(self, run_id: str, expected_digest: str) -> dict:
        with self.workspace_lock:
            if self.store.task_for_run(run_id) is not None:
                raise GovernanceError("task_operation_managed", "Approve the complete task proposal")
            return self._approve_run(run_id, expected_digest)

    def _approve_run(self, run_id: str, expected_digest: str) -> dict:
        row = self.store.get(run_id)
        if row["request_digest"] != expected_digest:
            raise GovernanceError("approval_digest_mismatch", "Review the exact prepared request")
        self._check_current(row)
        if row["status"] == "ready":
            return row
        if row["status"] != "pending_approval":
            raise GovernanceError("approval_not_pending", row["status"])
        authorization = Authorization.from_dict({
            "schema_version": "1", "authorization_id": str(uuid.uuid4()),
            "request_digest": expected_digest, "actor": getpass.getuser(), "source": "local_operator",
        })
        decision = evaluate(OperationRequest.from_dict(row["request"]),
                            Policy.from_dict(row["policy"]), self.host, authorization)
        if decision.status != "allow":
            raise GovernanceError("operation_denied", ", ".join(decision.reasons))
        return self.store.advance(run_id, row["revision"], "ready",
                                  authorization=authorization.to_dict(),
                                  evidence={"source": "local_operator", "request_digest": expected_digest})

    def _check_current(self, row: dict) -> None:
        _, current = load_project(self.workspace)
        if current != row["project_digest"]:
            raise GovernanceError("project_changed", "Prepare a new request after reviewing project changes")
        if canonical_digest(load_default_policy().to_dict()) != row["policy_digest"]:
            raise GovernanceError("policy_changed", "Prepare a new request against the current policy")
        if canonical_digest(row["request"]) != row["request_digest"]:
            raise GovernanceError("stored_request_mismatch", "Stored request digest differs")

    def execute(self, run_id: str) -> dict:
        with self.workspace_lock:
            if self.store.task_for_run(run_id) is not None:
                raise GovernanceError("task_operation_managed", "Execute through the owning task")
            return self._execute_run(run_id)

    def _execute_run(self, run_id: str, *, task_inputs: dict | None = None) -> dict:
        """Internal operation path; the coordinator holds the workspace lock and binds inputs."""
        row = self.store.get(run_id)
        if row["status"] in ("succeeded", "failed"):
            return row
        if row["status"] != "ready":
            raise GovernanceError("run_not_ready", row["status"])
        self._check_current(row)
        request, _ = self._request(row["request"])
        auth = Authorization.from_dict(row["authorization"]) if row["authorization"] else None
        decision = evaluate(request, Policy.from_dict(row["policy"]), self.host, auth)
        if decision.status != "allow":
            raise GovernanceError("operation_denied", ", ".join(decision.reasons))
        before = None
        if task_inputs is not None:
            before = observe_manifest(self.workspace, task_inputs["paths"])
            if before != task_inputs["expected"]:
                raise GovernanceError("task_inputs_changed", "Check inputs differ from the approved proposal")
        running = self.store.advance(run_id, row["revision"], "running")
        try:
            result = local.execute(self.workspace, request, self.paths.temporary)
            if task_inputs is not None:
                result["verification"]["task_inputs"] = {
                    "binding": task_inputs["binding"], "before": before,
                    "after": observe_manifest(self.workspace, task_inputs["paths"]),
                }
        except (GovernanceError, OSError, ValueError) as exc:
            # The durable running marker precedes effects; unknown writes/commands cannot replay.
            code = getattr(exc, "code", "execution_error")
            result = {"schema_version": "1", "outcome": "unknown", "error": {"code": code, "message": str(exc)}}
            state = "failed" if request.effect == "read" else "needs_reconciliation"
            return self.store.advance(run_id, running["revision"], state, result=result)
        return self.store.advance(run_id, running["revision"], result["outcome"], result=result,
                                  evidence={"source": "reference_executor", "verification": result["verification"]})

    def reconcile(self, run_id: str) -> dict:
        with self.workspace_lock:
            return self._reconcile_run(run_id)

    def _reconcile_run(self, run_id: str) -> dict:
        row = self.store.get(run_id)
        if row["status"] in ("succeeded", "failed"):
            return row
        if row["status"] == "running":
            # Running may still be owned by a live process. Only an operator may declare it interrupted.
            raise GovernanceError("execution_may_be_active", "Use operator resolve after stopping the executor")
        if row["status"] != "needs_reconciliation":
            raise GovernanceError("reconciliation_not_required", row["status"])
        result = local.reconcile(self.workspace, OperationRequest.from_dict(row["request"]))
        if result["outcome"] == "unknown":
            return {**row, "reconciliation": result}
        return self.store.advance(run_id, row["revision"], result["outcome"], result=result,
                                  evidence={"source": "filesystem_observation", "observed": result})

    def resolve(self, run_id: str, expected_digest: str, outcome: str, note: str) -> dict:
        """Record an explicit local-operator recovery; never exposed as an agent tool."""
        with self.workspace_lock:
            return self._resolve_run(run_id, expected_digest, outcome, note)

    def _resolve_run(self, run_id: str, expected_digest: str, outcome: str, note: str) -> dict:
        row = self.store.get(run_id)
        if (row["request_digest"] != expected_digest or outcome not in {"succeeded", "failed"}
                or not isinstance(note, str) or not note.strip() or len(note) > 4096):
            raise GovernanceError("invalid_resolution", "Exact digest, final outcome and note are required")
        if row["status"] == "running":
            row = self.store.advance(run_id, row["revision"], "needs_reconciliation",
                                     evidence={"source": "local_operator", "note": note})
        if row["status"] != "needs_reconciliation":
            raise GovernanceError("reconciliation_not_required", row["status"])
        evidence = {"source": "local_operator", "actor": getpass.getuser(), "note": note,
                    "request_digest": expected_digest}
        result = {"schema_version": "1", "outcome": outcome, "evidence": [evidence],
                  "verification": {"kind": "operator_report", "independently_verified": False}}
        return self.store.advance(run_id, row["revision"], outcome, result=result, evidence=evidence)

    def prepare_task(self, payload: dict) -> dict:
        from aag.application.tasks import BoundedChange

        return BoundedChange(self).prepare(payload)

    def approve_task(self, task_id: str, proposal_revision: int, expected_digest: str) -> dict:
        from aag.application.tasks import BoundedChange

        return BoundedChange(self).approve(task_id, proposal_revision, expected_digest)

    def execute_task(self, task_id: str, proposal_revision: int) -> dict:
        from aag.application.tasks import BoundedChange

        return BoundedChange(self).execute(task_id, proposal_revision)

    def task_status(self, task_id: str, proposal_revision: int) -> dict:
        from aag.application.tasks import BoundedChange

        return BoundedChange(self).status(task_id, proposal_revision)

    def reconcile_task(self, task_id: str, proposal_revision: int) -> dict:
        from aag.application.tasks import BoundedChange

        return BoundedChange(self).reconcile(task_id, proposal_revision)
