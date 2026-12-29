"""One scoped operation at a time. Connections are supplied by trusted composition."""
from __future__ import annotations

import difflib
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from uuid import uuid4

from aag.application.operations import Operations
from aag.domain.errors import GovernanceError
from aag.domain.models import OperationRequest
from aag.domain.serialization import canonical_digest, canonical_json, json_copy
from aag.domain.work_items import (
    READS,
    WRITES,
    MutationReceipt,
    TargetState,
    WorkItemChange,
    WorkItemError,
    WorkItemPolicy,
    WorkItemProvider,
    check,
    identifier,
    parse_change,
    parse_query,
    validate_scope,
)

_VALIDITY_SECONDS = 900


def capabilities(mode: str, policy: WorkItemPolicy | None) -> dict:
    possible = ("read", "search") if mode in ("draft", "read", "publish") else ()
    if mode == "publish":
        possible += ("create", "update", "comment")
    allowed = [op for op in possible if policy and op in policy.operations]
    return {
        "mode": mode, "operations": allowed,
        "limitation": ("A conexão e as garantias de cada destino serão verificadas no uso."
                       if allowed else "Sem acesso remoto configurado para esta seleção."),
    }


def _fault(error: Exception) -> str:
    if isinstance(error, GovernanceError) and error.code in {
        "work_items_unavailable", "work_items_disabled", "item_configuration_changed", "item_not_allowed",
    }:
        return error.code
    # Adapters own the wire format. Do not forward server diagnostics or exception chains.
    if isinstance(error, WorkItemError):
        code = str(error)
        if code in {
            "access_denied", "authentication_failed", "rate_limited", "timeout",
            "incompatible_server", "unavailable", "unsupported_visibility",
            "conditional_update_required", "unsupported_format", "invalid_metadata",
            "permission_denied", "invalid_parent", "invalid_fields", "invalid_type",
            "provider_unavailable", "provider_disabled", "provider_credentials_missing",
            "incompatible_tool_set", "incompatible_tool_arguments", "connections_not_isolated",
            "field_unavailable", "outside_item_scope", "outside_field_scope",
            "invalid_search_terms", "call_limit", "volume_limit", "item_limit",
            "invalid_pagination", "unknown_item_type", "missing_required_fields",
            "invalid_parent_type", "unsafe_item_format", "incomplete_item_fields",
            "permission_unverified", "audience_unverified", "tool_schema_changed",
            "missing_target_revision", "unsupported_response", "invalid_provider_response",
            "connection_disabled", "mcp_extra_missing",
        }:
            return code
    if isinstance(error, TimeoutError):
        return "timeout"
    return "item_provider_unavailable"


def _state(state: TargetState) -> dict:
    # Only the previous text that will actually be replaced belongs in the private preview.
    return {"fields": state.fields, "revision": state.revision, "atomic": state.atomic,
            "metadata": {"digest": canonical_digest(state.metadata)}}


def _result(outcome: str, reason: str, **verification) -> dict:
    return {"schema_version": "1", "outcome": outcome, "reason": reason,
            "verification": {"kind": "work_item", **verification}}


def _summary(row: dict) -> dict:
    result = {k: row[k] for k in ("run_id", "request_id", "status", "request_digest")}
    if row["result"]:
        observation = row["result"]
        result["reason"] = observation.get("reason", observation["outcome"])
        verification = observation.get("verification", {})
        if verification.get("kind") == "operator_report":
            result.update(reason="OPERATOR_REPORT", independently_verified=False)
        if "receipt" in verification:
            result["receipt"] = verification["receipt"]
        if row["status"] in ("running", "needs_reconciliation"):
            result["recovery"] = ("Reconciliar por leitura. Sem identidade, conferir no destino "
                                  "e usar resolução local por digest. Nunca reenviar.")
    return {"schema_version": "1", **result}


def _preview(row: dict) -> dict:
    params = row["request"]["parameters"]
    change = params["change"]
    diff = {}
    for field, old in params["before"]["fields"].items():
        diff[field] = list(difflib.unified_diff(
            old.splitlines(keepends=True), change["fields"][field].splitlines(keepends=True),
            fromfile=f"antes/{field}", tofile=f"depois/{field}",
        ))
    return {**_summary(row), "preview": {**params, "diff": diff,
            "policy_digest": row["policy_digest"], "project_digest": row["project_digest"]}}


@dataclass(frozen=True)
class WorkItems:
    """A short-lived effect adapter for Operations, scoped to one service call."""
    operations: Operations
    connect: Callable[[], tuple[str, WorkItemProvider]]
    clock: Callable[[], float] = time.time
    criterion_groups: tuple[dict, ...] = ()

    def _binding(self, policy_digest: str, project_digest: str) -> str:
        return canonical_digest({"workspace": self.operations.store.evidence_scope(),
                                 "policy": policy_digest, "project": project_digest})

    def recover_read(self, run_id: str) -> dict:
        """Close a stopped collection under the operator lock, even with the module off."""
        store = self.operations.store
        row = store.get(run_id)
        request = row["request"]
        check(row["status"] in {"running", "needs_reconciliation"}
              and request.get("capability") in READS and request.get("effect") == "read"
              and request.get("request_id") == row["request_id"] and request.get("targets") == []
              and "remote" not in request and store.task_for_run(run_id) is None,
              "read_recovery_not_allowed")
        check(row["request_digest"] == canonical_digest(request)
              and row["policy_digest"] == canonical_digest(row["policy"]),
              "stored_request_mismatch")
        self.bind(OperationRequest.from_dict(request))
        check(request["parameters"]["binding"] == self._binding(row["policy_digest"], row["project_digest"]),
              "item_binding_changed")
        return _summary(store.advance(
            run_id, row["revision"], "failed", result=_result("failed", "READ_INTERRUPTED"),
            evidence={"source": "local_operator", "decision": "read_interrupted",
                      "request_digest": row["request_digest"]},
        ))

    def _scope(self, policy: WorkItemPolicy, mode: str, action: str) -> dict:
        capability = "work_item." + action
        context = self.operations.context(capability)
        connection = policy.reader_id if capability in READS and policy.reader_id else policy.connection_id
        return {
            "instance": policy.instance, "connection_id": connection,
            "configuration": canonical_digest({
                "fingerprint": policy.fingerprint, "mode": mode, "projects": list(policy.projects),
                "item_types": list(policy.item_types), "operations": list(policy.operations),
                "fields": list(policy.fields),
            }),
            "binding": self._binding(context.policy_digest, context.project_digest),
        }

    def _allowed(self, action: str, project: str, mode: str, policy: WorkItemPolicy,
                 change: WorkItemChange | None = None) -> None:
        check(action in capabilities(mode, policy)["operations"] and project in policy.projects,
              "item_not_allowed")
        if change:
            check(set(change.fields) <= set(policy.fields)
                  and (not change.item_type or change.item_type in policy.item_types),
                  "item_not_allowed")

    def bind(self, request: OperationRequest) -> OperationRequest:
        validate_scope(request.capability, request.parameters)
        if request.capability in WRITES:
            check(self.clock() < request.parameters["expires_at"], "item_proposal_expired")
        return request

    def _provider(self, params: dict, action: str) -> WorkItemProvider:
        mode, provider = self.connect()
        current = self._scope(provider.policy, mode, action)
        check(all(params[k] == v for k, v in current.items()), "item_configuration_changed")
        change = parse_change(params["change"]) if "change" in params else None
        project = change.project if change else params["query"]["project"]
        self._allowed(action, project, mode, provider.policy, change)
        return provider

    def check_current(self, row: dict) -> None:
        check(row["request_digest"] == canonical_digest(row["request"]), "stored_request_mismatch")
        params = row["request"]["parameters"]
        self._provider(params, params["change"]["action"])

    def dispatch(self, request: dict) -> dict:
        check(type(request) is dict and request.get("schema_version") == "1")
        data = json_copy(request)
        del data["schema_version"]
        action = data.pop("action", None)
        ops = replace(self.operations, items=self)
        if action in ("read", "search", "resume"):
            return self._read(ops, action, data)
        request_id = identifier(data.get("request_id"))
        row = ops.store.by_request(request_id)
        if row:
            check(row["request"]["capability"] in WRITES and row["request"]["request_id"] == request_id
                  and row["request_digest"] == canonical_digest(row["request"]), "idempotency_conflict")
        if action == "prepare":
            check(data.keys() == {"request_id", "change"})
            change = parse_change(data["change"])
            if row:
                params = row["request"]["parameters"]
                check(params["change"] == asdict(change), "idempotency_conflict")
                self._provider(params, change.action)
                return _preview(row)
            return _preview(self._prepare(ops, request_id, change))
        check(data.keys() == {"request_id"} and action in ("status", "execute", "reconcile"))
        check(row, "work_item_not_found")
        if action == "status" or row["status"] in ("failed", "succeeded"):
            return _summary(row)
        if action == "execute":
            return _summary(ops.execute(row["run_id"]))
        self.check_current(row)
        return _summary(ops.reconcile(row["run_id"]))

    def _prepare(self, ops: Operations, request_id: str, change: WorkItemChange) -> dict:
        mode, provider = self.connect()
        self._allowed(change.action, change.project, mode, provider.policy, change)
        scope = self._scope(provider.policy, mode, change.action)
        try:
            state = provider.inspect(change)
        except Exception as error:
            raise GovernanceError(_fault(error), "Prévia indisponível. Nenhum envio.") from None
        request = OperationRequest(request_id, "work_item." + change.action, "external_write", (), {
            **scope, "change": asdict(change), "before": _state(state),
            "expires_at": int(self.clock()) + _VALIDITY_SECONDS,
        }, required_controls=("single_attempt",))
        return ops.prepare(request.to_dict())

    def _read(self, ops: Operations, action: str, data: dict) -> dict:
        mode, provider = self.connect()
        policy = provider.policy
        scope = self._scope(policy, mode, "read" if action == "resume" else action)
        criteria = data.pop("criteria", [])
        reuse = data.pop("reuse", False)
        check(type(reuse) is bool)
        if action == "resume":
            check(data.keys() == {"project", "key"} and not reuse and not criteria)
        operation = "read" if action == "resume" else action
        query = parse_query(data, operation)
        self._allowed(operation, query.project, mode, policy)
        previous = []
        if query.key:
            previous = [row for row in ops.store.item_history(policy.instance, query.project, query.key)
                        if all(row["request"]["parameters"][k] == v for k, v in scope.items())
                        and row["request_digest"] == canonical_digest(row["request"])
                        and row["result"].get("verification", {}).get("collection", {}).get("items")]
        groups, baseline = _observations(previous)
        if action == "resume":
            check(previous, "item_reference_unavailable")
            last = previous[0]["request"]["parameters"]["query"]
            selected = set(last.get("fields") or ["summary"])
            selected.update(field for _, field in baseline)
            data = {**last, "fields": sorted(selected)}
            # This is one aggregate read, not a declaration that all criteria depend
            # on all fields. Carry the original groups in the private observation.
            ops = replace(ops, items=replace(self, criterion_groups=tuple(groups)))
        params = {**scope, "query": data, "criteria": criteria}
        request = OperationRequest(str(uuid4()), "work_item." + operation, "read", (), params)
        self.bind(request)
        if reuse and previous and previous[0]["request"]["parameters"] == params:
            prior = previous[0]["result"]["verification"]
            if 0 <= self.clock() - prior["observed_at"] < 60:
                return {**prior["collection"], **_summary(previous[0]), "reused": True,
                        "instance": policy.instance, "observed_at": prior["observed_at"],
                        "validity": "historical", "affected_criteria": []}
        row = ops.execute(ops.prepare(request.to_dict())["run_id"])
        observed = (row["result"] or {}).get("verification", {})
        collection = observed.get("collection", {"items": []})
        impact = _impact(baseline, collection, data.get("fields") or ["summary"])
        refs = sorted({criterion for criterion, _ in baseline}) if action == "resume" else criteria
        return {**collection, **_summary(row), "observed_at": observed.get("observed_at"),
                "reused": False, "instance": policy.instance, "criteria_refs": refs, **impact,
                "previous_run": previous[0]["run_id"] if previous else None}

    def perform(self, row: dict, checkpoint: Callable, *, resume: bool) -> dict:
        request = OperationRequest.from_dict(row["request"])
        params = request.parameters
        action = request.capability.split(".")[1]
        if request.capability in READS:
            try:
                provider = self._provider(params, action)
                query = parse_query(params["query"], action)
                result = provider.collect(query)
                links = {"criterion_groups": list(self.criterion_groups)} if self.criterion_groups else {}
                size = len(canonical_json(result).encode())
                if links:
                    size += len(canonical_json(links).encode())
                check(size <= 262144, "item_limit")
                check(type(result["items"]) is list and len(result["items"]) <= query.limit)
                for item in result["items"]:
                    identifier(item["key"])
                    check(not query.key or query.key == item["key"])
                return _result("succeeded", "OBSERVED", collection=result, observed_at=int(self.clock()),
                               **links)
            except Exception as error:
                return _result("failed", _fault(error))
        provider = self._provider(params, action)
        change = parse_change(params["change"])
        if resume:
            last = (row["result"] or {}).get("verification", {})
            if "receipt" not in last:
                return _result("unknown", "IDENTITY_REQUIRED")
            check(any(
                event["kind"] == "checkpoint"
                and event["payload"].get("phase") == "returned"
                and event["payload"].get("receipt_digest") == canonical_digest(last["receipt"])
                for event in self.operations.store.events(row["run_id"])
            ), "invalid_item_receipt")
            receipt = MutationReceipt(**last["receipt"])
            return self._verify(provider, change, receipt)
        try:
            current = provider.inspect(change)
            self.bind(request)
            if change.action == "update" and current.fields == change.fields:
                return _result("succeeded", "NO_CHANGE")
            if _state(current) != params["before"]:
                return _result("failed", "STALE")
            self._provider(params, action)
        except GovernanceError as error:
            return _result("failed", "EXPIRED" if error.code == "item_proposal_expired" else "STALE")
        except Exception as error:
            return _result("failed", _fault(error))
        checkpoint(_result("unknown", "RESERVED"), {"source": "work_item", "phase": "reserved"})
        # Only this live execution knows the reserved call has not yet started.
        if self.clock() >= params["expires_at"]:
            return _result("failed", "EXPIRED")
        try:
            receipt = provider.mutate(change, current)
            identifier(receipt.key)
            check(not change.key or receipt.key == change.key)
            if change.action == "comment":
                identifier(receipt.comment_id)
            else:
                check(receipt.comment_id == "")
        except Exception:
            return _result("unknown", "IDENTITY_REQUIRED")
        progress = _result("unknown", "VERIFY", receipt=asdict(receipt))
        checkpoint(progress, {"source": "work_item", "phase": "returned",
                              "receipt_digest": canonical_digest(asdict(receipt))})
        return self._verify(provider, change, receipt)

    @staticmethod
    def _verify(provider, change, receipt):
        try:
            if provider.verify(change, receipt) is True:
                return _result("succeeded", "CONFIRMED", receipt=asdict(receipt))
        except Exception:
            pass
        return _result("unknown", "VERIFICATION_REQUIRED", receipt=asdict(receipt))


def _projection(collection: dict) -> dict:
    item = collection["items"][0] if collection["items"] else {}
    if collection.get("coverage") == "partial" and "coverage" not in item:
        return {**item, "coverage": {}}
    return item


def _observations(previous: list[dict]) -> tuple[list[dict], dict]:
    """Read newest first. One bounded snapshot replaces earlier groups, never their history."""
    groups, baseline = [], {}
    for row in previous:
        params = row["request"]["parameters"]
        fields = params["query"].get("fields") or ["summary"]
        observation = row["result"]["verification"]
        item = _projection(observation["collection"])
        # Ordinary reads and legacy v1 records declare one group in the sealed request.
        saved = observation.get("criterion_groups")
        for group in saved or [{"criteria": params["criteria"], "fields": fields}]:
            if not group["criteria"] or group in groups:
                continue
            check(set(group["fields"]) <= set(fields) and len(group["criteria"]) <= 32,
                  "invalid_item_receipt")
            groups.append(group)
            for criterion in group["criteria"]:
                for field in group["fields"]:
                    baseline.setdefault((criterion, field), item)
            if len(groups) == 20:
                return groups, baseline
        if saved is not None:
            break
    return groups, baseline


def _impact(baseline: dict, collection: dict, fields: list[str]) -> dict:
    """Report observed changes separately from gaps affecting only the requested fields."""
    from aag.domain.evidence import compare_field

    fresh = _projection(collection)
    changed, affected, revalidate = set(), set(), set()
    for (criterion, field), old in baseline.items():
        if field not in fields:
            continue
        comparison = compare_field(old, fresh, field)
        if comparison == "changed":
            changed.add(field)
            affected.add(criterion)
        elif comparison == "revalidate":
            revalidate.add(criterion)
    return {"affected_criteria": sorted(affected | revalidate), "changed_fields": sorted(changed),
            "revalidation_criteria": sorted(revalidate)}
