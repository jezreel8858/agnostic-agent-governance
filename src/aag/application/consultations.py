"""Bounded external knowledge through the existing policy, approval and run lifecycle."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from aag.adapters.evidence.sync import resolve_sources, verify_citations
from aag.adapters.knowledge.config import load_connection, public_connection
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY
from aag.domain.models import OperationRequest
from aag.domain.serialization import canonical_digest, canonical_json, json_copy

if TYPE_CHECKING:
    from aag.application.service import GovernanceService

_BOUND_FIELDS = {
    "consultation", "connection_digest", "source_resolution", "scope_digest",
    "conversation_id", "provider",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_resolution(resolution: dict) -> dict:
    return {key: value for key, value in resolution.items() if key != "observed_at"}


def _public_provenance(resolution: dict) -> dict:
    return {
        key: resolution.get(key)
        for key in ("mode", "notebook_id", "project_ids", "source_ids", "projects", "sources",
                    "publication", "diagnostics", "digest")
    }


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


class Consultations:
    """Compose an external operation, not an independent authorization/state machine.

    task_id/task_revision are correlation references. A consultation never owns
    a bounded-change task, supplies a check result, or grants an implementation
    permission. Provider/configuration details cannot arrive through model args.
    """

    def __init__(self, service: GovernanceService):
        self.service = service

    def _normalize(self, payload: dict, config: dict) -> dict:
        query = validate("consultation_request", payload)
        if set(query["target_revisions"]) != set(query["project_ids"]):
            raise GovernanceError("query_revision_scope_mismatch",
                                  "Provide exactly one revision for each selected project")
        query["project_ids"] = sorted(query["project_ids"])
        query["target_revisions"] = {
            key: value.lower() for key, value in sorted(query["target_revisions"].items())
        }
        query.setdefault("mode", "current")
        limits = config["limits"]
        if len(query["question"].encode("utf-8")) > limits["max_question_bytes"]:
            raise GovernanceError("query_question_budget_exceeded", "Question exceeds configured bytes")
        if "task_revision" in query and type(query["task_revision"]) is not int:
            raise GovernanceError("invalid_contract", "task_revision must be an integer")
        budget = {
            "timeout_seconds": min(180, limits["max_timeout_seconds"]),
            "max_output_bytes": limits["max_output_bytes"], "max_polls": limits["max_polls"],
            **query.get("budget", {}),
        }
        for name, value in budget.items():
            maximum = limits["max_timeout_seconds"] if name == "timeout_seconds" else limits[name]
            if type(value) is not int or value > maximum:
                raise GovernanceError("query_budget_exceeded", name)
        query["budget"] = budget
        return query

    def _compile(self, payload: dict) -> OperationRequest:
        validate("consultation_request", payload)
        config, connection_digest = load_connection(
            self.service.paths.config_file, payload["connection_id"],
        )
        query = self._normalize(payload, config)
        resolution = resolve_sources(config["sources"], query["project_ids"],
                                     query["target_revisions"], query["mode"])
        if not resolution["query_allowed"]:
            diagnostics = resolution.get("diagnostics", [])
            detail = "; ".join(
                f"{item.get('project_id') or 'publication'}:{item.get('code', 'unknown')}"
                for item in diagnostics
            )[:4096]
            raise GovernanceError("knowledge_sources_unavailable", detail or "Source scope is not ready")
        resolution = _stable_resolution(resolution)
        scope_digest = canonical_digest({
            "connection_id": query["connection_id"], "connection_digest": connection_digest,
            "source_digest": resolution["digest"], "task_id": query["task_id"],
            "task_revision": query.get("task_revision"), "mode": query["mode"],
        })
        conversation = self._conversation(query, scope_digest)
        return OperationRequest(
            request_id=query["request_id"], capability=KNOWLEDGE_CAPABILITY,
            effect="external_write", targets=(), remote={
                "connection_id": query["connection_id"], "notebook_id": resolution["notebook_id"],
                "source_ids": resolution["source_ids"],
            }, parameters={
                "consultation": query, "connection_digest": connection_digest,
                "source_resolution": resolution, "scope_digest": scope_digest,
                "conversation_id": conversation,
                "provider": public_connection(query["connection_id"], config),
            },
        )

    def _conversation(self, query: dict, scope_digest: str) -> str | None:
        previous_id = query.get("previous_run_id")
        if previous_id is None:
            return None
        previous = self.require_run(previous_id)
        params = previous["request"]["parameters"]
        verification = (previous.get("result") or {}).get("verification", {})
        analysis = verification.get("analysis") or {}
        conversation = analysis.get("conversation_id")
        if (previous["status"] != "succeeded"
                or verification.get("kind") != "knowledge_consultation"
                or verification.get("authority") != "consultative_only"
                or verification.get("scope_digest") != scope_digest
                or params.get("scope_digest") != scope_digest
                or not isinstance(conversation, str) or not conversation.strip()):
            raise GovernanceError("query_conversation_mismatch",
                                  "Follow-up requires an observed response for this task and source scope")
        return conversation

    def bind(self, request: OperationRequest) -> OperationRequest:
        params = request.parameters
        if set(params) not in ({"consultation"}, _BOUND_FIELDS):
            raise GovernanceError("invalid_consultation_parameters", "Use a consultation request")
        expected = self._compile(params["consultation"])
        if (request.request_id != expected.request_id or request.remote != expected.remote
                or request.effect != expected.effect or request.targets):
            raise GovernanceError("query_remote_scope_mismatch", "Use only the resolved configured sources")
        if set(params) == _BOUND_FIELDS and params != expected.parameters:
            raise GovernanceError("consultation_binding_changed", "Prepare against current configuration and sources")
        data = expected.to_dict()
        data["required_controls"] = list(request.required_controls)
        return OperationRequest.from_dict(data)

    def prepare(self, payload: dict) -> dict:
        request = self._compile(payload)
        run = self.service.prepare(request.to_dict())
        return self.report(run)

    def require_run(self, run_id: str) -> dict:
        row = self.service.store.get(run_id)
        if row["request"]["capability"] != KNOWLEDGE_CAPABILITY:
            raise GovernanceError("not_a_consultation", "The run is not a knowledge consultation")
        return row

    def check_current(self, row: dict, *, sources: bool = True) -> dict:
        request = OperationRequest.from_dict(row["request"])
        query = request.parameters["consultation"]
        config, digest = load_connection(self.service.paths.config_file, query["connection_id"])
        if digest != request.parameters["connection_digest"]:
            raise GovernanceError("knowledge_configuration_changed", "The approved connection changed")
        if sources:
            self.bind(request)
        return config

    def _freshness(self, row: dict, current_citations: list[dict] | None = None) -> dict:
        reasons = []
        try:
            self.check_current(row)
        except GovernanceError as exc:
            reasons.append(exc.code)
        if current_citations is not None:
            prior = (((row.get("result") or {}).get("verification") or {}).get("analysis") or {})
            old_citations = prior.get("citations", [])
            for before, current in zip(old_citations, current_citations, strict=True):
                if (before.get("verification", {}).get("status") == "verified_coordinates"
                        and current.get("verification", {}).get("status") != "verified_coordinates"):
                    reasons.append("cited_content_changed")
                    break
        return {"kind": "configured_sources_and_cited_files", "valid": not reasons,
                "reasons": sorted(set(reasons)), "observed_at": _now()}

    @staticmethod
    def _query(request: OperationRequest) -> dict:
        assert request.remote is not None
        params = request.parameters
        query = params["consultation"]
        return {
            "notebook_id": request.remote["notebook_id"], "source_ids": request.remote["source_ids"],
            "question": query["question"], "conversation_id": params["conversation_id"],
            **query["budget"],
        }

    @staticmethod
    def _checkpoint_result(request: OperationRequest, progress: dict) -> dict:
        return {
            "schema_version": "1", "outcome": "unknown", "verification": {
                "kind": "knowledge_consultation", "authority": "consultative_only",
                "scope_digest": request.parameters["scope_digest"],
                "adapter_progress": json_copy(progress), "analysis": None,
            },
        }

    def perform(self, row: dict, *, resume: bool = False) -> tuple[dict, dict]:
        """Persist every reservation/handle before further provider I/O.

        On recovery the original connection and authorization must still be valid,
        but publication churn does not prevent observing an already submitted ID.
        It is reported separately as provenance no longer current.
        """
        request = OperationRequest.from_dict(row["request"])
        config = self.check_current(row, sources=not resume)
        if self.service.knowledge_client_factory is None:
            from aag.adapters.knowledge.notebooklm import NotebookLMClient

            client = NotebookLMClient(config)
        else:
            client = self.service.knowledge_client_factory(config)
        current = row
        verification = (row.get("result") or {}).get("verification", {})
        progress = verification.get("adapter_progress") if resume else None
        if resume and not isinstance(progress, dict):
            raise GovernanceError("query_progress_missing", "No observed provider handle can be resumed")

        def checkpoint(value: dict) -> None:
            nonlocal current
            result = self._checkpoint_result(request, value)
            validate("operation_result", result)
            current = self.service.store.checkpoint(
                row["run_id"], current["revision"], result=result,
                evidence={"source": "knowledge_adapter", "phase": value.get("phase"),
                          "start_count": value.get("start_count"),
                          "poll_count": value.get("poll_count")},
            )

        response = client.run(self._query(request), progress=progress, checkpoint=checkpoint)
        if (not isinstance(response, dict)
                or response.get("outcome") not in {"succeeded", "failed", "unknown"}):
            raise GovernanceError("invalid_provider_result", "Adapter returned an invalid outcome")
        resolution = request.parameters["source_resolution"]
        citations = verify_citations(response.get("citations", []), resolution)
        gaps = list(response.get("gaps", []))
        if any(citation.get("verification", {}).get("status") != "verified_coordinates"
               for citation in citations):
            gaps.append("unconfirmed_citations")
        freshness = self._freshness(current)
        if not freshness["valid"]:
            gaps.extend(freshness["reasons"])
        analysis = _bounded_analysis({
            "answer": response.get("answer", ""), "citations": citations,
            "conversation_id": response.get("conversation_id"),
            "truncated": bool(response.get("truncated", False)), "gaps": sorted(set(gaps)),
            "metrics": response.get("metrics", {}), "provider": response.get("provider", {}),
            "semantic_support": "not_evaluated", "current_verification": freshness,
        }, request.parameters["consultation"]["budget"]["max_output_bytes"])
        result = {
            "schema_version": "1", "outcome": response["outcome"],
            "verification": {
                "kind": "knowledge_consultation", "authority": "consultative_only",
                "scope_digest": request.parameters["scope_digest"],
                "source_digest": resolution["digest"], "analysis": analysis,
                "adapter_progress": response.get("progress") or (
                    (current.get("result") or {}).get("verification", {}).get("adapter_progress")
                ),
            },
            "evidence": [{"source": "knowledge_adapter", "observed_at": _now(),
                          "request_digest": row["request_digest"],
                          "scope_digest": request.parameters["scope_digest"]}],
        }
        if response.get("error"):
            result["error"] = response["error"]
        validate("operation_result", result)
        return result, current

    def report(self, row: dict) -> dict:
        params = row["request"]["parameters"]
        query = params["consultation"]
        verification = (row.get("result") or {}).get("verification", {})
        analysis = (verification.get("analysis")
                    if verification.get("kind") == "knowledge_consultation" else None)
        current_citations = (verify_citations(analysis["citations"], params["source_resolution"])
                             if analysis else None)
        freshness = self._freshness(row, current_citations)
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
                "provenance": _public_provenance(params["source_resolution"]),
                "analysis": analysis, "current_verification": freshness,
                "authority": "consultative_only",
            },
        }
        validate("consultation_report", report)
        return report

    def status(self, run_id: str) -> dict:
        self.require_run(run_id)
        return self.report(self.service.status(run_id))

    def execute(self, run_id: str) -> dict:
        self.require_run(run_id)
        return self.report(self.service.execute(run_id))

    def reconcile(self, run_id: str) -> dict:
        self.require_run(run_id)
        return self.report(self.service.reconcile(run_id))

    def verify(self, run_id: str, proposals: dict) -> dict:
        """Read-only supplemental evidence; proposed spans do not rewrite provider history."""
        payload = validate("citation_proposals", proposals)
        if len(canonical_json(payload).encode("utf-8")) > 131_072:
            raise GovernanceError("citation_proposals_too_large", "Proposals exceed 128 KiB")
        row = self.require_run(run_id)
        if canonical_digest(row["request"]) != row["request_digest"]:
            raise GovernanceError("stored_request_mismatch", "Stored request digest differs")
        verification = (row.get("result") or {}).get("verification", {})
        analysis = verification.get("analysis")
        if (row["status"] != "succeeded" or verification.get("kind") != "knowledge_consultation"
                or not isinstance(analysis, dict)):
            raise GovernanceError("consultation_response_required", "An observed response is required")
        self.check_current(row, sources=False)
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
        checks = iter(verify_citations([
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
