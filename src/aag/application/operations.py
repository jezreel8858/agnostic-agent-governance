"""Admission and lifecycle of a run, whether standalone or part of a proposal."""

from __future__ import annotations

import getpass
import json
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY
from aag.domain.lifecycle import TERMINAL_STATES
from aag.domain.models import Authorization, Decision, HostCapabilities, OperationRequest, Policy
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest

if TYPE_CHECKING:
    from aag.adapters.storage.sqlite import RunStore


class Executor(Protocol):
    EXECUTION_SOURCE: str
    RECONCILIATION_SOURCE: str

    def validate_operation(self, root: Path, request: OperationRequest, *,
                           prospective_targets: frozenset[str]) -> None: ...
    def execute(self, root: Path, request: OperationRequest, temporary: Path) -> dict: ...
    def reconcile(self, root: Path, request: OperationRequest) -> dict: ...


class QueryEffect(Protocol):
    """A remote operation can checkpoint between reservation and final observation."""

    def bind(self, request: OperationRequest) -> OperationRequest: ...
    def perform(self, row: dict, checkpoint: Callable[[dict, dict], None], *, resume: bool) -> dict: ...


@dataclass(frozen=True)
class OperationContext:
    """One reviewed configuration for all requests in a single proposal."""

    project_file: str
    project_digest: str
    policy: Policy
    resolve_check: Callable[[str], dict]

    @property
    def policy_digest(self) -> str:
        return canonical_digest(self.policy.to_dict())

    def changes(self, snapshot: dict) -> list[str]:
        reasons = []
        if self.project_digest != snapshot["project_digest"]:
            reasons.append("project_changed")
        if self.policy_digest != snapshot["policy_digest"]:
            reasons.append("policy_changed")
        return reasons

    def bind(self, request: OperationRequest) -> OperationRequest:
        if request.capability != "process.execute":
            return request
        params = request.parameters
        if set(params) not in ({"check"}, {"check", "argv", "timeout_seconds", "configuration_digest"}):
            raise GovernanceError("invalid_operation_parameters", "Provide a named check")
        name = params["check"]
        if not isinstance(name, str):
            raise GovernanceError("invalid_operation_parameters", "check must be a string")
        bound = self.resolve_check(name)
        if set(params) != {"check"} and params != bound:
            raise GovernanceError("check_configuration_mismatch", name)
        return replace(request, parameters=bound)


def _require_decision(decision: Decision, *, pending_allowed: bool = False) -> None:
    if decision.status == "allow" or (pending_allowed and decision.status == "require_approval"):
        return
    raise GovernanceError("operation_denied", ", ".join(decision.reasons))


@dataclass(kw_only=True)
class Operations:
    store: RunStore
    lock: AbstractContextManager
    workspace: Path
    temporary: Path
    host: HostCapabilities
    executor: Executor
    context: Callable[..., OperationContext]
    observe: Callable[[list[str]], dict]
    query: QueryEffect | None = None
    query_host: HostCapabilities | None = None

    def _host(self, request: OperationRequest) -> HostCapabilities:
        # A local command allowlist cannot attest to a remote control, or vice versa.
        if request.capability == KNOWLEDGE_CAPABILITY and self.query_host is not None:
            return self.query_host
        return self.host

    def _query(self) -> QueryEffect:
        if self.query is None:
            raise GovernanceError("knowledge_unavailable", "No consultation support")
        return self.query

    def _context(self, payload: dict) -> OperationContext:
        if payload["capability"] == KNOWLEDGE_CAPABILITY:
            return self.context(KNOWLEDGE_CAPABILITY)
        return self.context()

    def _request(self, payload: dict, context: OperationContext | None,
                 prospective_targets: frozenset[str] = frozenset()) -> tuple[OperationRequest, OperationContext]:
        validate("request", payload)
        if context is None:
            context = self._context(payload)
        request = context.bind(OperationRequest.from_dict(payload))
        if request.capability == KNOWLEDGE_CAPABILITY:
            request = self._query().bind(request)
        if len(json.dumps(request.to_dict(), ensure_ascii=False).encode("utf-8")) > 4_194_304:
            raise GovernanceError("request_too_large", "Maximum normalized request size is 4 MiB")
        if request.capability != KNOWLEDGE_CAPABILITY:
            self.executor.validate_operation(self.workspace, request, prospective_targets=prospective_targets)
        return request, context

    def _assess(self, payload: dict, context: OperationContext | None,
                prospective_targets: frozenset[str]) -> tuple[dict, Decision]:
        request, context = self._request(payload, context, prospective_targets)
        host = self._host(request)
        decision = evaluate(request, context.policy, host)
        normalized = request.to_dict()
        return {"request": normalized, "request_digest": canonical_digest(normalized),
                "policy_digest": context.policy_digest, "project_digest": context.project_digest,
                "policy": context.policy.to_dict(), "host": host.to_dict()}, decision

    def evaluate_request(self, payload: dict) -> dict:
        snapshot, decision = self._assess(payload, None, frozenset())
        del snapshot["policy"]
        return {**snapshot, "decision": decision.to_dict(), "diagnostic_only": True}

    def plan(self, payload: dict, context: OperationContext | None = None, *,
             prospective_targets: frozenset[str] = frozenset()) -> tuple[dict, Decision]:
        """Build the exact store input without persisting a child outside its transaction."""
        snapshot, decision = self._assess(payload, context, prospective_targets)
        _require_decision(decision, pending_allowed=True)
        status = "ready" if decision.status == "allow" else "pending_approval"
        return {**snapshot, "status": status}, decision

    def prepare(self, request: dict) -> dict:
        snapshot, decision = self.plan(request)
        return {**self.store.prepare(**snapshot), "decision": decision.to_dict()}

    def status(self, run_id: str) -> dict:
        return {**self.store.get(run_id), "events": self.store.events(run_id)}

    def _current(self, row: dict) -> OperationContext:
        context = self._context(row["request"])
        changes = context.changes(row)
        if "project_changed" in changes:
            raise GovernanceError("project_changed", "Prepare a new request after reviewing project changes")
        if "policy_changed" in changes:
            raise GovernanceError("policy_changed", "Prepare a new request against the current policy")
        if canonical_digest(row["policy"]) != row["policy_digest"]:
            raise GovernanceError("stored_policy_mismatch", "Stored policy digest differs")
        if canonical_digest(row["request"]) != row["request_digest"]:
            raise GovernanceError("stored_request_mismatch", "Stored request digest differs")
        return context

    def _review(self, row: dict, *, bind: bool = True) -> tuple[OperationRequest, OperationContext]:
        context = self._current(row)
        request = OperationRequest.from_dict(row["request"])
        if bind and request.capability == KNOWLEDGE_CAPABILITY:
            request = self._query().bind(request)
        return request, context

    def check_approval(self, row: dict, authorization: Authorization | None = None) -> None:
        """Revalidate a prepared run before an individual or atomic group approval."""
        request, context = self._review(row)
        decision = evaluate(request, context.policy, self._host(request), authorization)
        _require_decision(decision, pending_allowed=authorization is None)

    def approve(self, run_id: str, expected_digest: str) -> dict:
        with self.lock:
            if self.store.task_for_run(run_id) is not None:
                raise GovernanceError("task_operation_managed", "Approve the complete task proposal")
            row = self.store.get(run_id)
            if row["request_digest"] != expected_digest:
                raise GovernanceError("approval_digest_mismatch", "Review the exact prepared request")
            if row["status"] != "pending_approval":
                self._review(row)
                if row["status"] == "ready":
                    return row
                raise GovernanceError("approval_not_pending", row["status"])
            authorization = Authorization(str(uuid.uuid4()), expected_digest, getpass.getuser(), "local_operator")
            self.check_approval(row, authorization)
            return self.store.advance(run_id, row["revision"], "ready",
                                      authorization=authorization.to_dict(),
                                      evidence={"source": "local_operator", "request_digest": expected_digest})

    def execute(self, run_id: str, *, owner: tuple[str, int] | None = None,
                task_inputs: dict | None = None) -> dict:
        """A task keeps the same reentrant lock across every effect and final observation."""
        with self.lock:
            link = self.store.task_for_run(run_id)
            actual = (link["task_id"], link["proposal_revision"]) if link else None
            if actual != owner:
                raise GovernanceError("task_operation_managed", "Execute through the owning task")
            row = self.store.get(run_id)
            if row["status"] in TERMINAL_STATES:
                return row
            if row["status"] != "ready":
                raise GovernanceError("run_not_ready", row["status"])
            request, context = self._request(row["request"], self._current(row))
            self._authorize_effect(row, request, context)
            return self._perform(row, request, task_inputs)

    def _authorize_effect(self, row: dict, request: OperationRequest, context: OperationContext) -> None:
        auth = Authorization.from_dict(row["authorization"]) if row["authorization"] else None
        _require_decision(evaluate(request, context.policy, self._host(request), auth))

    def _perform(self, row: dict, request: OperationRequest, task_inputs: dict | None) -> dict:
        if task_inputs is not None:
            before = self.observe(task_inputs["paths"])
            if before != task_inputs["expected"]:
                raise GovernanceError("task_inputs_changed", "Check inputs differ from the approved proposal")
        run_id = row["run_id"]
        running = self.store.advance(run_id, row["revision"], "running")
        if request.capability == KNOWLEDGE_CAPABILITY:
            return self._observe_query(running, resume=False)
        try:
            result = self.executor.execute(self.workspace, request, self.temporary)
            if task_inputs is not None:
                result["verification"]["task_inputs"] = {
                    "binding": task_inputs["binding"], "before": before,
                    "workspace_binding": task_inputs["workspace_binding"],
                    "after": self.observe(task_inputs["paths"]),
                }
        except (GovernanceError, OSError, ValueError) as exc:
            # The durable running marker precedes effects; unknown writes/commands cannot replay.
            code = getattr(exc, "code", "execution_error")
            result = {"schema_version": "1", "outcome": "unknown", "error": {"code": code, "message": str(exc)}}
            state = "failed" if request.effect == "read" else "needs_reconciliation"
            return self.store.advance(run_id, running["revision"], state, result=result)
        evidence = {"source": self.executor.EXECUTION_SOURCE, "verification": result["verification"]}
        return self.store.advance(run_id, running["revision"], result["outcome"],
                                  result=result, evidence=evidence)

    def _observe_query(self, row: dict, *, resume: bool) -> dict:
        # The worker may be on a different thread. The caller already owns the workspace
        # lock. Only acquire a short SQLite transaction in the synchronous callback.
        run_id = row["run_id"]

        def checkpoint(result: dict, evidence: dict) -> None:
            nonlocal row
            row = self.store.checkpoint(run_id, row["revision"], result=result, evidence=evidence)

        try:
            result = self._query().perform(row, checkpoint, resume=resume)
        except GovernanceError as exc:
            if resume:
                raise
            result = {**(row["result"] or {}), "schema_version": "1", "outcome": "unknown",
                      "error": {"code": exc.code, "message": "Observation interrupted"}}
        evidence = {"source": "knowledge_adapter", "verification": result.get("verification", {})}
        if resume and result["outcome"] == "unknown":
            checkpoint(result, evidence)
            return {**row, "reconciliation": result}
        state = "needs_reconciliation" if result["outcome"] == "unknown" else result["outcome"]
        return self.store.advance(run_id, row["revision"], state, result=result, evidence=evidence)

    def reconcile(self, run_id: str) -> dict:
        with self.lock:
            row = self.store.get(run_id)
            if row["status"] in TERMINAL_STATES:
                return row
            if row["status"] == "running":
                raise GovernanceError("execution_may_be_active", "Use operator resolve after stopping the executor")
            if row["status"] != "needs_reconciliation":
                raise GovernanceError("reconciliation_not_required", row["status"])
            if row["request"]["capability"] == KNOWLEDGE_CAPABILITY:
                request, context = self._review(row, bind=False)
                self._authorize_effect(row, request, context)
                return self._observe_query(row, resume=True)
            result = self.executor.reconcile(self.workspace, OperationRequest.from_dict(row["request"]))
            if result["outcome"] == "unknown":
                return {**row, "reconciliation": result}
            evidence = {"source": self.executor.RECONCILIATION_SOURCE, "observed": result}
            return self.store.advance(run_id, row["revision"], result["outcome"],
                                      result=result, evidence=evidence)

    def resolve(self, run_id: str, expected_digest: str, outcome: str, note: str) -> dict:
        """Record an explicit local-operator recovery; never exposed as an agent tool."""
        with self.lock:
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
