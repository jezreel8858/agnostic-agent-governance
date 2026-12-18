"""Portable slices for native agents, other sessions and human reviewers."""

from dataclasses import dataclass
from typing import Callable

from aag.contracts.validation import validate
from aag.domain.delegation import consolidate, plan_fact, plan_reference
from aag.domain.errors import GovernanceError
from aag.domain.plans import check_size
from aag.domain.serialization import canonical_digest
from aag.domain.work import require


@dataclass(kw_only=True)
class Delegation:
    identity: Callable
    route: Callable
    observe: Callable
    checkout: Callable
    skill: Callable
    status: Callable
    submit: Callable
    lock: object

    def prepare(self, request):
        check_size(request, 12288)
        request = validate("delegation_request", request)
        with self.lock:
            route = self.route()
            context = dict(schema_version="1", authority="guidance_only", request=request,
                           project_binding=self.identity())
            if route:
                context["route"] = route
            git = self.checkout()
            if git:
                context["git"] = git
            if plan := request.get("plan"):
                args = plan["plan_id"], plan["plan_revision"], plan["task_id"]
                status = self.status(*args)
                require(status["is_current"] and request["scope"] == status["task"]["scope"],
                        "delegation_scope", "Use the current plan and exact task scope")
                evidence = status["tasks"][0]
                if request["role"] == "review":
                    require(evidence["implementation_current"], "delegation_implementation",
                            "Record an implementation of the current content first")
                if evidence["implementation_current"]:
                    context["implementation"] = {"record_id": evidence["implementation_id"],
                                                 "binding_digest": evidence["binding_digest"]}
                handoff = self.status(*args, view="handoff")
                require(status["version"] == handoff["version"] and handoff["task_id"] == plan["task_id"],
                        "revision_conflict", "Prepare again from a stable plan")
                if route and "work_id" in route:
                    require(git and git["branch"] and git["head"], "delegation_checkout",
                            "Revalidate the worktree branch and HEAD")
                    handoff = validate("work_handoff", {
                        "schema_version": "1", "authority": "guidance_only", "status": "created",
                        "changes": [], "branch": git["branch"], "head": git["head"], "handoff": handoff,
                        **{k: route[k] for k in ("work_id", "project_ref", "worktree_ref")},
                    })
                context["handoff"] = handoff
            context.update(self.observe(request["scope"]))
            context["skill_digests"] = {
                key: canonical_digest({"text": self.skill(key)}) for key in request["skills"]}
            context["context_digest"] = canonical_digest(context)
            check_size(context, 24576)
            return validate("delegation_context", context)

    def _identity(self, context):
        check_size(context, 24576)
        context = validate("delegation_context", context)
        require(context["context_digest"] == canonical_digest(
            {k: v for k, v in context.items() if k != "context_digest"}),
            "delegation_integrity", "Recover the original delegation artifact")
        require(self.identity() == context["project_binding"] and self.route() == context.get("route"),
                "delegation_project", "Refresh the original project, window, generation and worktree")
        return context

    def verify(self, context):
        context = self._identity(context)
        require(self.prepare(context["request"]) == context, "delegation_stale",
                "Refresh branch, HEAD, project, plan, evidence and skills before resuming")
        return {"schema_version": "1", "status": "current", "authority": "guidance_only",
                "context_digest": context["context_digest"], "source": "runtime_observation"}

    def read(self, context, detail):
        """No arbitrary paths, logs, attachments, tool credentials or raw run payloads."""
        response = self.verify(context)
        if not detail:
            return response
        kind, _, key = detail.partition("/")
        ref = plan_reference(context)
        if kind == "skill" and key in context["skill_digests"]:
            data = {"text": self.skill(key)}
            require(canonical_digest(data) == context["skill_digests"][key],
                    "delegation_stale", "Refresh the canonical skill")
        elif kind == "record" and key in ref.get("record_ids", []):
            fact = self.status(ref["plan_id"], ref["plan_revision"], ref["task_id"], key)["record"]
            data = {k: fact[k] for k in ("record_id", "summary", "kind", "origin", "verdict",
                                         "findings", "limitations", "declared_tests") if k in fact}
            response["source"] = "agent_report"
        elif kind == "decision" and key.isascii() and key.isdecimal() and len(key) <= 2 and ref:
            decisions = self.status(ref["plan_id"], ref["plan_revision"], export="json")["decisions"]
            require(int(key) < len(decisions), "delegation_reference", "Select an existing decision")
            data = {"decision": decisions[int(key)]}
            response["source"] = "plan"
        else:
            raise GovernanceError("delegation_reference", "Select a referenced skill, decision or record")
        self.verify(context)
        check_size(data, 16384)
        return {**response, "detail": detail, "data": data, "digest": canonical_digest(data)}

    def consolidate(self, context, reports):
        require(1 <= len(reports) <= 8, "delegation_limit", "Compare one to eight compact results")
        self.verify(context)
        for result in reports:
            check_size(result, 12288)
        return consolidate(context, [validate("delegation_result", r) for r in reports])

    def validate_submission(self, context, result):
        """Build the internal fact under the writer's lock, including replay checks."""
        context = self._identity(context)
        check_size(result, 12288)
        fact = plan_fact(context, validate("delegation_result", result))
        with self.lock:
            try:
                prior = self.status(fact["plan_id"], fact["plan_revision"], fact["task_id"],
                                    fact["record_id"])
            except GovernanceError as exc:
                if exc.code != "plan_record_not_found":
                    raise
                self.verify(context)
            else:
                require({k: v for k, v in prior["record"].items() if k != "observation"} == fact,
                        "idempotency_conflict", "Keep both reports for consolidation under distinct IDs")
            return fact
