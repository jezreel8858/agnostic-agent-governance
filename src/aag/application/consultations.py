"""Bounded external knowledge through the existing policy, approval and run lifecycle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_EFFECT
from aag.domain.models import OperationRequest
from aag.domain.serialization import canonical_digest, canonical_json, json_copy

_BOUND_FIELDS = {
    "consultation", "connection_digest", "source_resolution", "scope_digest",
    "continuation_ref", "provider", "catalog",
}


class KnowledgeProvider(Protocol):
    identity: dict
    config_digest: str
    reference_kind: str
    capabilities: frozenset[str]

    def validate_scope(self, remote: dict, budget: dict) -> None: ...
    def query(self, query: dict, *, progress: dict | None, checkpoint: Callable[[dict], None]) -> dict: ...


class SourceCatalog(Protocol):
    identity: dict
    config_digest: str
    reference_kind: str
    capabilities: frozenset[str]

    def resolve(self, project_ids: list[str], target_revisions: dict, mode: str) -> dict: ...
    def verify(self, citations: list[dict], selection: dict) -> list[dict]: ...


@dataclass(frozen=True)
class Connection:
    destination_id: str
    limits: dict
    provider: KnowledgeProvider
    catalog: SourceCatalog

    def __post_init__(self) -> None:
        if (not self.catalog.reference_kind or self.provider.reference_kind != self.catalog.reference_kind
                or not {"explicit_sources", "isolated"} <= self.provider.capabilities
                or not {"revisions", "provenance", "verify"} <= self.catalog.capabilities):
            raise GovernanceError("incompatible_knowledge_adapters", "Incompatible references or missing controls")

    @property
    def digest(self) -> str:
        return canonical_digest({
            "destination": self.destination_id, "limits": self.limits,
            "references": self.catalog.reference_kind,
            "provider": [self.provider.identity, self.provider.config_digest, sorted(self.provider.capabilities)],
            "catalog": [self.catalog.identity, self.catalog.config_digest, sorted(self.catalog.capabilities)],
        })


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _bounded_analysis(analysis: dict, budget: int) -> dict:
    """Budget the answer/citations after adding local verification metadata.

    Provenance, lifecycle and metrics have their own structural bounds. This is
    an accepted output budget, not a bound on the SDK's wire buffers or memory.
    """
    result = json_copy(analysis)
    citations, answer = result["citations"], result["answer"]

    def size(text: str) -> int:
        return len(canonical_json({"answer": text, "citations": citations}).encode("utf-8"))

    omitted = 0
    while citations and size("") > budget:
        citations.pop()
        omitted += 1
    if size(answer) > budget:
        low, high = 0, len(answer)
        while low < high:
            middle = (low + high + 1) // 2
            if size(answer[:middle]) <= budget:
                low = middle
            else:
                high = middle - 1
        result["answer"] = answer[:low]
        result["truncated"] = True
        result["gaps"].append("normalized_output_truncated")
    if omitted:
        result["truncated"] = True
        result["gaps"].append("citation_details_omitted")
    result["gaps"] = sorted(set(result["gaps"]))
    result["metrics"] = {**result["metrics"], "output_bytes": size(result["answer"]),
                         "citation_details_omitted": (
                             result["metrics"].get("citation_details_omitted", 0) + omitted
                         )}
    return result


@dataclass(frozen=True)
class Consultations:
    """Compose an external operation, not an independent authorization/state machine.

    task_id/task_revision are correlation references. A consultation never owns
    a bounded-change task, supplies a check result, or grants an implementation
    permission. Provider/configuration details cannot arrive through model args.
    """

    connect: Callable[[str], Connection]
    get_run: Callable[[str], dict]

    def _normalize(self, payload: dict, limits: dict) -> dict:
        query = validate("consultation_request", payload)
        if set(query["target_revisions"]) != set(query["project_ids"]):
            raise GovernanceError("query_revision_scope_mismatch",
                                  "Provide exactly one revision for each selected project")
        query["project_ids"] = sorted(query["project_ids"])
        query["target_revisions"] = {
            key: value.lower() for key, value in sorted(query["target_revisions"].items())
        }
        query.setdefault("mode", "current")
        if len(query["question"].encode("utf-8")) > limits["max_question_bytes"]:
            raise GovernanceError("query_question_budget_exceeded", "Question exceeds configured bytes")
        if "task_revision" in query and type(query["task_revision"]) is not int:
            raise GovernanceError("invalid_contract", "task_revision must be an integer")
        budget = {
            "timeout_seconds": min(180, limits["max_timeout_seconds"]),
            "max_output_bytes": limits["max_output_bytes"], "max_calls": limits["max_calls"],
            **query.get("budget", {}),
        }
        for name, value in budget.items():
            maximum = limits["max_timeout_seconds"] if name == "timeout_seconds" else limits[name]
            if type(value) is not int or value > maximum:
                raise GovernanceError("query_budget_exceeded", name)
        query["budget"] = budget
        return query

    def compile(self, payload: dict, connection: Connection | None = None) -> OperationRequest:
        validate("consultation_request", payload)
        connection = connection or self.connect(payload["connection_id"])
        query = self._normalize(payload, connection.limits)
        try:
            resolution = connection.catalog.resolve(
                list(query["project_ids"]), dict(query["target_revisions"]), query["mode"],
            )
        except GovernanceError:
            raise
        except Exception as exc:
            raise GovernanceError("knowledge_sources_unavailable", "Source catalog failed") from exc
        if not isinstance(resolution, dict):
            raise GovernanceError("invalid_source_resolution", "Source selection required")
        if resolution.get("query_allowed") is not True:
            diagnostics = resolution.get("diagnostics")
            detail = "; ".join(
                f"{item.get('project_id') or 'catalog'}:{item.get('code', 'unknown')}"
                for item in diagnostics if isinstance(item, dict)
            )[:4096] if isinstance(diagnostics, list) else ""
            raise GovernanceError("knowledge_sources_unavailable", detail or "Source scope is not ready")
        self._validate_selection(resolution, query)
        scope_digest = canonical_digest({
            "connection_id": query["connection_id"], "connection_digest": connection.digest,
            "selection": resolution, "task_id": query["task_id"], "task_revision": query.get("task_revision"),
            "project_ids": query["project_ids"], "targets": query["target_revisions"], "mode": query["mode"],
        })
        if "previous_run_id" in query and "continuation" not in connection.provider.capabilities:
            raise GovernanceError("continuation_unavailable", "Provider does not support continuation")
        request = OperationRequest(
            request_id=query["request_id"], capability=KNOWLEDGE_CAPABILITY,
            effect=KNOWLEDGE_EFFECT, targets=(), remote={
                "connection_id": query["connection_id"], "destination_id": connection.destination_id,
                "collection_ref": resolution["collection_ref"], "source_ids": resolution["source_ids"],
            }, parameters={
                "consultation": query, "connection_digest": connection.digest,
                "source_resolution": resolution, "scope_digest": scope_digest,
                "continuation_ref": self._continuation(query, scope_digest),
                "provider": connection.provider.identity, "catalog": connection.catalog.identity,
            },
        )
        try:
            connection.provider.validate_scope(json_copy(request.remote), dict(query["budget"]))
        except GovernanceError:
            raise
        except Exception as exc:
            raise GovernanceError("incompatible_knowledge_scope", "Unsupported provider scope") from exc
        return request

    @staticmethod
    def _validate_selection(selection: dict, query: dict) -> None:
        try:
            projects = {p["project_id"]: p for p in selection["projects"]}
            sources = selection["sources"]
            if (selection["mode"] == query["mode"] and selection["project_ids"] == query["project_ids"]
                    and len(projects) == len(selection["projects"])
                    and {key: p["observed_revision"] for key, p in projects.items()} == query["target_revisions"]
                    and all(p["target_revision"] == p["observed_revision"] and p["revision_match"] is True
                            and p["repo_identity"] and p["coverage"]["status"] for p in projects.values())
                    and {s["project_id"] for s in sources} == set(projects)
                    and all(s[k] == projects[s["project_id"]][k] for s in sources
                            for k in ("repo_identity", "observed_revision"))
                    and sorted(s["source_id"] for s in sources) == sorted(selection["source_ids"])
                    and selection["collection_ref"] and isinstance(selection["digest"], str)
                    and len(selection["digest"]) == 64
                    and all(c in "0123456789abcdef" for c in selection["digest"])):
                return
        except (KeyError, TypeError):
            pass
        raise GovernanceError("invalid_source_resolution", "Missing or inconsistent sources or revisions")

    def _continuation(self, query: dict, scope_digest: str) -> str | None:
        previous_id = query.get("previous_run_id")
        if previous_id is None:
            return None
        previous = self.require_run(previous_id)
        params = previous["request"]["parameters"]
        verification = (previous.get("result") or {}).get("verification", {})
        analysis = verification.get("analysis") or {}
        conversation = analysis.get("continuation_ref")
        if (previous["status"] != "succeeded"
                or verification.get("kind") != "knowledge_consultation"
                or verification.get("authority") != "consultative_only"
                or verification.get("scope_digest") != scope_digest
                or params.get("scope_digest") != scope_digest
                or not isinstance(conversation, str) or not conversation.strip()):
            raise GovernanceError("query_conversation_mismatch",
                                  "Follow-up requires an observed response for this task and source scope")
        return conversation

    def bind(self, request: OperationRequest, connection: Connection | None = None) -> OperationRequest:
        params = request.parameters
        if set(params) not in ({"consultation"}, _BOUND_FIELDS):
            raise GovernanceError("invalid_consultation_parameters", "Use a consultation request")
        expected = self.compile(params["consultation"], connection)
        if (request.request_id != expected.request_id or request.remote != expected.remote
                or request.effect != expected.effect or request.targets):
            raise GovernanceError("query_remote_scope_mismatch", "Use only the resolved configured sources")
        if set(params) == _BOUND_FIELDS and params != expected.parameters:
            raise GovernanceError("consultation_binding_changed", "Prepare against current configuration and sources")
        data = expected.to_dict()
        data["required_controls"] = list(request.required_controls)
        return OperationRequest.from_dict(data)

    def require_run(self, run_id: str) -> dict:
        row = self.get_run(run_id)
        if row["request"]["capability"] != KNOWLEDGE_CAPABILITY:
            raise GovernanceError("not_a_consultation", "The run is not a knowledge consultation")
        if set(row["request"]["parameters"]) != _BOUND_FIELDS:
            raise GovernanceError("legacy_knowledge_run", "Experimental record is historical only")
        if canonical_digest(row["request"]) != row["request_digest"]:
            raise GovernanceError("stored_request_mismatch", "Stored request digest differs")
        return row

    def _current(self, request: OperationRequest, *, sources: bool = True) -> Connection:
        connection = self.connect(request.parameters["consultation"]["connection_id"])
        if connection.digest != request.parameters["connection_digest"]:
            raise GovernanceError("knowledge_configuration_changed", "The approved connection changed")
        if sources:
            self.bind(request, connection)
        return connection

    @staticmethod
    def _checked(catalog: SourceCatalog, citations: list[dict], selection: dict) -> list[dict]:
        if not citations:
            return []
        try:
            checked = catalog.verify([json_copy(c) for c in citations], json_copy(selection))
            if not isinstance(checked, list) or len(checked) != len(citations):
                raise ValueError
            for original, item in zip(citations, checked, strict=True):
                facts = item["verification"]
                if (any(item.get(k) != v for k, v in original.items() if k not in {"provenance", "verification"})
                        or facts["status"] not in ("verified_coordinates", "unconfirmed")
                        or facts["semantic_support"] != "not_evaluated"
                        or (facts["status"] == "verified_coordinates"
                            and not {"path", "start_line", "end_line", "quoted_text"} <= item.keys())):
                    raise ValueError
            return checked
        except Exception as exc:
            raise GovernanceError("invalid_citation_evidence", "Incomplete reference verification") from exc

    def _observe(self, row: dict, citations: list[dict]) -> tuple[dict, list[dict]]:
        request = OperationRequest.from_dict(row["request"])
        reasons = []
        try:
            connection = self._current(request)
            checked = self._checked(connection.catalog, citations, request.parameters["source_resolution"])
        except (GovernanceError, OSError) as exc:
            reasons.append(getattr(exc, "code", "citation_evidence_unavailable"))
            checked = [{**citation, "verification": {"status": "unconfirmed", "reasons": reasons,
                        "semantic_support": "not_evaluated", "observed_at": _now()}} for citation in citations]
        if any(before.get("verification", {}).get("status") == "verified_coordinates"
               and current.get("verification", {}).get("status") != "verified_coordinates"
               for before, current in zip(citations, checked, strict=True)):
            reasons.append("cited_content_changed")
        return {"kind": "configured_sources_and_cited_files", "valid": not reasons,
                "reasons": reasons, "observed_at": _now()}, checked

    @staticmethod
    def _checkpoint_result(request: OperationRequest, progress: dict) -> dict:
        return {
            "schema_version": "1", "outcome": "unknown", "verification": {
                "kind": "knowledge_consultation", "authority": "consultative_only",
                "scope_digest": request.parameters["scope_digest"],
                "adapter_progress": json_copy(progress), "analysis": None,
            },
        }

    def perform(self, row: dict, checkpoint: Callable[[dict, dict], None], *, resume: bool) -> dict:
        request = OperationRequest.from_dict(row["request"])
        connection = self._current(request, sources=not resume)
        provider = connection.provider
        params = request.parameters
        query = params["consultation"]
        budget = query["budget"]
        verification = (row["result"] or {}).get("verification", {})
        progress = verification.get("adapter_progress") if resume else None
        if resume:
            if (not {"observe", "recover"} <= provider.capabilities or not isinstance(progress, dict)
                    or verification.get("scope_digest") != params["scope_digest"]
                    or progress.get("request_digest") != row["request_digest"]
                    or not isinstance(progress.get("handle"), str) or not progress["handle"].strip()):
                raise GovernanceError("query_progress_missing", "No recoverable, identified observation")
            try:
                deadline = datetime.fromisoformat(progress["deadline"])
                if (not deadline.tzinfo or type(progress["call_count"]) is not int
                        or progress["call_count"] < 1 or len(progress["handle"]) > 512):
                    raise ValueError
            except (KeyError, TypeError, ValueError) as exc:
                raise GovernanceError("invalid_query_checkpoint", "Invalid observation reservation") from exc
            if deadline <= datetime.now(UTC) or progress["call_count"] >= budget["max_calls"]:
                raise GovernanceError("query_budget_exhausted", "No time or calls left for observation")
        else:
            deadline = datetime.now(UTC) + timedelta(seconds=budget["timeout_seconds"])

        def reserve(value: dict) -> None:
            nonlocal progress
            count = value.get("call_count")
            previous = progress["call_count"] if progress else 0
            handle = value.get("handle")
            if (not isinstance(value.get("phase"), str) or type(count) is not int or not 1 <= count <= budget["max_calls"]
                    or not previous <= count <= previous + 1
                    or (handle is not None and (not isinstance(handle, str) or not 1 <= len(handle) <= 512))
                    or (progress and progress.get("handle") and progress["handle"] != handle)
                    or (count > 1 and not handle)
                    or (count > previous and datetime.now(UTC) >= deadline)
                    or len(canonical_json(value).encode()) > 16_384):
                raise GovernanceError("invalid_query_checkpoint", "Invalid progress or exhausted call budget")
            saved = {**json_copy(value), "deadline": deadline.isoformat(), "request_digest": row["request_digest"]}
            result = self._checkpoint_result(request, saved)
            validate("operation_result", result)
            checkpoint(result, {"source": "knowledge_adapter", "phase": value["phase"], "call_count": count})
            progress = saved

        # Charge the first call of this invocation even if the provider disconnects
        # before it can issue another callback. It receives the last observed state.
        prior = json_copy(progress) if resume else None
        if resume:
            reserve({**prior, "phase": "observing", "call_count": prior["call_count"] + 1})
        else:
            reserve({"phase": "reserved", "call_count": 1, "handle": None})
        outbound = {"collection_ref": request.remote["collection_ref"], "source_ids": request.remote["source_ids"],
                    "question": query["question"], "continuation_ref": params["continuation_ref"],
                    "scope_digest": params["scope_digest"], "deadline": deadline.isoformat(), **budget}
        try:
            response = provider.query(outbound, progress=prior, checkpoint=reserve)
        except Exception as exc:
            # A provider exception may contain credentials and does not prove cancellation.
            raise GovernanceError("query_interrupted", "Provider observation interrupted") from exc
        self._validate_response(response, request)
        if "continuation" not in provider.capabilities:
            response = {**response, "continuation_ref": None}
        if response["outcome"] == "succeeded" and datetime.now(UTC) > deadline:
            raise GovernanceError("query_budget_exhausted", "Response after deadline")
        return self._result(row, request, progress, response)

    @staticmethod
    def _validate_response(response: dict, request: OperationRequest) -> None:
        if (not isinstance(response, dict) or response.get("outcome") not in ("succeeded", "failed", "unknown")
                or not isinstance(response.get("answer", ""), str)
                or (response["outcome"] == "succeeded" and not response.get("answer", "").strip())
                or not isinstance(response.get("metrics", {}), dict)
                or type(response.get("metrics", {}).get("citation_details_omitted", 0)) is not int
                or not isinstance(response.get("provider", {}), dict)
                or not isinstance(response.get("gaps", []), list)
                or any(not isinstance(gap, str) for gap in response.get("gaps", []))
                or (response.get("continuation_ref") is not None
                    and (not isinstance(response["continuation_ref"], str)
                         or not 1 <= len(response["continuation_ref"]) <= 512))
                or (response["outcome"] == "succeeded" and request.parameters["continuation_ref"]
                    and response.get("continuation_ref") != request.parameters["continuation_ref"])
                or not isinstance(response.get("citations", []), list)
                or len(response.get("citations", [])) > 64
                or any(not isinstance(c, dict) or c.get("source_id") not in request.remote["source_ids"]
                       for c in response.get("citations", []))):
            raise GovernanceError("invalid_provider_result", "Invalid or incomplete observation")

    def _result(self, row: dict, request: OperationRequest, progress: dict, response: dict) -> dict:
        freshness, citations = self._observe(row, response.get("citations", []))
        gaps = list(response.get("gaps", []))
        if not citations and response["outcome"] == "succeeded":
            gaps.append("citations_missing")
        if any(citation.get("verification", {}).get("status") != "verified_coordinates"
               for citation in citations):
            gaps.append("unconfirmed_citations")
        if not freshness["valid"]:
            gaps.extend(freshness["reasons"])
        analysis = _bounded_analysis({
            "answer": response.get("answer", ""), "citations": citations,
            "continuation_ref": response.get("continuation_ref"),
            "truncated": bool(response.get("truncated", False)), "gaps": sorted(set(gaps)),
            "metrics": {**response.get("metrics", {}), "call_count": progress["call_count"]},
            "provider": response.get("provider", {}),
            "semantic_support": "not_evaluated", "current_verification": freshness,
        }, request.parameters["consultation"]["budget"]["max_output_bytes"])
        result = {
            "schema_version": "1", "outcome": response["outcome"],
            "verification": {
                "kind": "knowledge_consultation", "authority": "consultative_only",
                "scope_digest": request.parameters["scope_digest"],
                "source_digest": request.parameters["source_resolution"]["digest"], "analysis": analysis,
                "adapter_progress": progress,
            },
            "evidence": [{"source": "knowledge_adapter", "observed_at": _now(),
                          "request_digest": row["request_digest"],
                          "scope_digest": request.parameters["scope_digest"]}],
        }
        if response.get("error"):
            result["error"] = response["error"]
        validate("operation_result", result)
        return result

    def report(self, row: dict) -> dict:
        params = row["request"]["parameters"]
        query = params["consultation"]
        verification = (row.get("result") or {}).get("verification", {})
        analysis = (verification.get("analysis")
                    if verification.get("kind") == "knowledge_consultation" else None)
        freshness, current_citations = self._observe(row, analysis["citations"] if analysis else [])
        if analysis is not None:
            analysis = _bounded_analysis({
                **analysis, "citations": current_citations, "current_verification": freshness,
                "gaps": sorted(set(analysis["gaps"]) | set(freshness["reasons"])),
            }, query["budget"]["max_output_bytes"])
        report = {
            "schema_version": "1", "status": row["status"], "run": row,
            "consultation": {
                "task_id": query["task_id"], "task_revision": query.get("task_revision"),
                "question_digest": canonical_digest({"question": query["question"]}),
                "scope_digest": params["scope_digest"], "provider": params["provider"],
                "catalog": params["catalog"], "provenance": params["source_resolution"],
                "analysis": analysis, "current_verification": freshness,
                "authority": "consultative_only",
            },
        }
        validate("consultation_report", report)
        return report

    def verify(self, run_id: str, proposals: dict) -> dict:
        """Read-only supplemental evidence; proposed spans do not rewrite provider history."""
        payload = validate("citation_proposals", proposals)
        if len(canonical_json(payload).encode("utf-8")) > 131_072:
            raise GovernanceError("citation_proposals_too_large", "Proposals exceed 128 KiB")
        row = self.require_run(run_id)
        verification = (row.get("result") or {}).get("verification", {})
        analysis = verification.get("analysis")
        if (row["status"] != "succeeded" or verification.get("kind") != "knowledge_consultation"
                or not isinstance(analysis, dict)):
            raise GovernanceError("consultation_response_required", "An observed response is required")
        connection = self._current(OperationRequest.from_dict(row["request"]))
        references = analysis["citations"]
        resolution = row["request"]["parameters"]["source_resolution"]
        observed = [
            any(
                reference["source_id"] == citation["source_id"]
                and ("citation_number" not in citation
                     or reference.get("citation_number") == citation["citation_number"])
                for reference in references
            )
            for citation in payload["citations"]
        ]
        checks = iter(self._checked(connection.catalog, [
            citation for citation, allowed in zip(payload["citations"], observed, strict=True) if allowed
        ], resolution))
        verified = []
        for citation, allowed in zip(payload["citations"], observed, strict=True):
            if allowed:
                result = next(checks)
            else:
                result = {**citation, "verification": {
                    "status": "unconfirmed", "reasons": ["citation_not_observed"],
                    "semantic_support": "not_evaluated", "observed_at": _now(),
                }}
            verified.append({**result, "coordinate_origin": "caller_proposal"})
        bounded = _bounded_analysis({
            "answer": "", "citations": verified, "truncated": False, "gaps": [], "metrics": {},
        }, row["request"]["parameters"]["consultation"]["budget"]["max_output_bytes"])
        report = {
            "schema_version": "1", "run_id": run_id, "request_digest": row["request_digest"],
            "proposal_digest": canonical_digest(payload), "authority": "consultative_only",
            "semantic_support": "not_evaluated", "citations": bounded["citations"],
            "observed_at": _now(), "truncated": bounded["truncated"],
            "citations_omitted": bounded["metrics"]["citation_details_omitted"],
        }
        validate("citation_report", report)
        return report
