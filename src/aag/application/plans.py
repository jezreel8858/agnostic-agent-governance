"""One local, append-only handoff across sessions. No agent or effect lifecycle."""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aag.application.operations import Operations
from aag.contracts.capabilities import PLAN_STATUS_VIEWS
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.guidance import guidance, handoff_check, handoff_reference
from aag.domain.plans import (
    check_identity,
    check_local_binding,
    check_page,
    check_plan,
    check_size,
    implementation_binding,
    latest,
    matches_implementation,
    next_task,
    pending_work,
    plan_reference,
    progress,
    resume_state,
)
from aag.domain.scope import is_protected_target
from aag.domain.serialization import canonical_digest

if TYPE_CHECKING:
    from aag.adapters.storage.sqlite import RunStore


def _markdown(plan: dict) -> str:
    """Render only the portable source. Escape embedded links, HTML and headings."""
    labels = {
        "scope": "Arquivos", "requirements": "Requisitos", "evidence": "Evidências",
        "decisions": "Decisões", "depends_on": "Dependências", "acceptance_criteria": "Aceite",
        "validation": "Validação", "risks": "Riscos", "compatibility": "Compatibilidade",
        "migration": "Migração", "rollback": "Reversão", "open_decisions": "Em aberto",
        "assumptions": "Premissas", "limitations": "Limitações",
    }

    def literal(text: str) -> str:
        return re.sub(r"([^\w\s])", r"\\\1", " ".join(text.split()))

    def section(item: dict) -> list[str]:
        lines = ["", literal(item["objective"])]
        for key, label in labels.items():
            if item.get(key):
                lines.extend(["", f"**{label}**", ""])
                lines.extend("- " + literal(value) for value in item[key])
        return lines

    baseline = plan["baseline"]
    lines = [f"# {plan['plan_id']} · revisão {plan['plan_revision']}", "",
             f"{literal(baseline['repository'])} @ {literal(baseline['revision'])}", "",
             f"SHA-256 `{canonical_digest(plan)}`", "",
             "Visão derivada do JSON do plano. Não autoriza efeitos.", *section(plan)]
    for task in plan["tasks"]:
        lines += ["", f"## {task['task_id']}", *section(task)]
        if "review_requirement" in task:
            lines += ["", "Revisão independente com procedência corroborada obrigatória."]
        elif task.get("review_required"):
            lines += ["", "Revisão solicitada antes de prosseguir."]
        if link := task.get("bounded_change"):
            lines += ["", f"bounded-change {literal(link['task_id'])} · {link['proposal_revision']} "
                      f"· `{link['proposal_digest']}`"]
    return "\n".join(lines)


def _task(plan: dict, task_id: str) -> dict:
    for task in plan["tasks"]:
        if task["task_id"] == task_id:
            return task
    raise GovernanceError("plan_task_not_found", task_id)


def _resume(plan: dict, status: dict, records: list[dict]) -> dict:
    """Reduce an already observed status. Keep exceptions, even outside the selected task."""
    selected = status["next_task_id"]
    summaries = status["tasks"]
    task = dict(_task(plan, selected)) if selected else None
    if task and task.pop("review_requirement", None):
        # Original v1 consumers reject extra task fields. The canonical plan and
        # its digest retain the independent review requirement.
        task["review_required"] = True
    result = {
        "schema_version": "1", **{k: v for k, v in status.items() if k != "tasks"},
        "resume_state": resume_state(status), "task_count": len(summaries),
        "reported_count": sum(t["state"] == "reported" for t in summaries),
        "decisions": plan["decisions"], "open_decisions": plan.get("open_decisions", []),
        "limitations": plan.get("limitations", []), "authority": "guidance_only",
        "task": task,
        "evidence": next((t for t in summaries if t["task_id"] == selected), None),
        "attention": [], "pending": [], "review_refs": [],
        "omitted": ["other_tasks", "full_plan", "record_details"],
        "details": {"operation": "plan_status", "view": "full",
                    "selectors": ["task_id", "record_id"], "export": "json"},
    }
    facts = {r["record_id"]: r for r in records}
    for summary in summaries:
        if summary["task_id"] != selected and (
            summary["state"] not in {"implementation_pending", "reported"}
            or "unavailable" in summary or "bounded_status" in summary
        ):
            result["attention"].append(summary)
        if selected == summary["task_id"]:
            note = facts.get(summary.get("progress_id"))
            implementation = facts.get(summary.get("implementation_id"))
            result["pending"] = pending_work(note, implementation)
            for record in (note, implementation):
                if record and record.get("limitations"):
                    result["limitations"] = [*result["limitations"], *record["limitations"]]
        if review := summary.get("review"):
            record = facts[review["record_id"]]
            if record["findings"] or record["limitations"] or not review["current"]:
                result["review_refs"].append({
                    "task_id": summary["task_id"], **review,
                    "findings": len(record["findings"]), "limitations": len(record["limitations"]),
                })
    return result


@dataclass(kw_only=True)
class Plans:
    store: RunStore
    operations: Operations
    task_status: Callable[[str, int], dict]
    task_risk: Callable[[dict], dict]
    task_reuse: Callable[[dict], dict]
    document_current: Callable[[dict], bool]
    namespace: str
    validate_submission: Callable[[dict, dict], dict]
    confirmations: Callable[[], dict] = dict
    checkout: Callable[[], dict | None] = lambda: None

    def _governed(self, task: dict) -> dict:
        link = task["bounded_change"]
        report = self.task_status(link["task_id"], link["proposal_revision"])
        if report["proposal_digest"] != link["proposal_digest"]:
            raise GovernanceError("task_binding_conflict", "Expected the exact proposal digest")
        return report

    def register(self, payload: dict, *, imported: bool = False) -> dict:
        check_size(payload, 262_144)
        plan = validate("plan", payload)
        check_plan(plan)
        with self.operations.lock if imported else nullcontext():
            if imported:
                # Observe the whole declared scope, including files outside the
                # individual tasks. A missing prospective file is not evidence.
                cache = {}
                for offset in range(0, len(plan["scope"]), 32):
                    self._observe({"task_id": "import", "scope": plan["scope"][offset:offset + 32]},
                                  allow_missing=True, cache=cache)
            for task in plan["tasks"]:
                if "bounded_change" not in task:
                    continue
                report = self._governed(task)
                if imported and report["status"] not in {"pending_approval", "ready", "completed"}:
                    raise GovernanceError("task_binding_conflict", "Review the current local proposal")
                paths = {item["path"] for item in report["proposal"]["expected_manifest"]["files"]}
                paths.discard(self.operations.context().project_file)
                if set(task["scope"]) != paths:
                    raise GovernanceError("plan_scope_mismatch", task["task_id"])
            self.store.register_plan(plan)
        return plan_reference(plan)

    def _observe(self, task: dict, detail: dict | None = None, *, risk: bool = False,
                 allow_missing: bool = False, cache: dict | None = None) -> tuple[dict | None, dict]:
        if "bounded_change" in task:
            report = self._governed(task)
            valid = report["current_verification"]["valid"]
            if detail is not None:
                detail["reuse"] = self.task_reuse(report)
                detail["manifest_digest"] = canonical_digest({"manifest": report["current_verification"]["manifest"]})
                if risk:
                    detail["risk"] = self.task_risk(report)
            checks = [entry["run"]["run_id"] for entry in report["runs"]
                      if entry["role"] == "verify" and valid]
            return (report["current_verification"]["manifest"] if valid else None,
                    {"bounded_status": report["status"], "observed_check_runs": checks})
        # This cache lives for one locked plan read only. Recording evidence
        # uses an independent, strict observation with no prospective targets.
        if cache is None:
            cache = {}
        if "blocker" not in cache:
            cache["blocker"] = self.store.local_blocker()
        if cache["blocker"] is not None:
            raise GovernanceError("workspace_busy", cache["blocker"])
        if "context" not in cache:
            cache["context"] = self.operations.context()
        context = cache["context"]
        if any(is_protected_target(path, context.policy.protected_paths) for path in task["scope"]):
            raise GovernanceError("protected_target", "Use unprotected project files for guided evidence")
        _, decision = self.operations.plan({
            "schema_version": "1", "request_id": "plan:" + task["task_id"],
            "capability": "workspace.read", "effect": "read", "targets": task["scope"], "parameters": {},
        }, context, prospective_targets=frozenset(task["scope"]) if allow_missing else frozenset())
        if decision.status != "allow":
            raise GovernanceError("operation_denied", "Guided observation requires permitted reads")
        files = cache.setdefault("files", {})
        scope = sorted(task["scope"])
        remaining = [path for path in scope if path not in files]
        if remaining:
            observed = self.operations.observe(remaining)
            files.update({item["path"]: item for item in observed["files"]})
        manifest = {"schema_version": "1", "files": [files[path] for path in scope]}
        if not allow_missing and not all(item["exists"] for item in manifest["files"]):
            raise GovernanceError("target_missing", "A file disappeared during observation")
        return manifest, {"observed_check_runs": []}

    def delegation_scope(self, scope):
        cache = {}
        manifest, _ = self._observe({"scope": scope, "task_id": "delegation"}, cache=cache)
        context = cache["context"]
        return {"project_digest": context.project_digest, "policy_digest": context.policy_digest,
                "scope_digest": canonical_digest(manifest)}

    def record(self, payload: dict) -> dict:
        check_size(payload, 16_384)
        return self._append(validate("plan_record", payload))

    def record_result(self, context: dict, result: dict) -> dict:
        """Only the bound submission validator can derive provenance from the two artifacts."""
        with self.operations.lock:
            fact = self.validate_submission(context, result)
            check_size(fact, 16_384)
            provenance = fact.pop("delegation")
            record = validate("plan_record", fact)
            return self._append({**record, "delegation": provenance})

    def _append(self, record: dict) -> dict:
        check_identity(record["plan_id"], record["plan_revision"])
        identity = record["plan_id"], record["plan_revision"]
        plan = self.store.get_plan(*identity)
        task = _task(plan, record["task_id"])
        reference = plan_reference(plan)
        receipt = {**reference, "record_id": record["record_id"], "task_id": task["task_id"]}
        if record["kind"] == "progress":
            return {**receipt, "position": self.store.append_plan_record(record, None)}
        # A racing replay must return the original binding, even if files have since changed.
        with self.operations.lock:
            _, facts = self.store.plan_history(*identity, task["task_id"])
            existing = next((r for r in facts if r["record_id"] == record["record_id"]), None)
            if existing:
                observation = existing["observation"]
            else:
                observation = self._evidence(task, record, reference, facts)
            position = self.store.append_plan_record(record, observation)
        return {**receipt, "position": position, "binding_digest": observation["binding_digest"]}

    def _review_scope(self):
        context = self.operations.context()
        return canonical_digest({"project": context.project_digest, "policy": context.policy_digest,
                                 "checkout": self.checkout(), "database": self.store.evidence_scope()})

    def _evidence(self, task: dict, record: dict, reference: dict, facts: list[dict]) -> dict:
        if record["kind"] == "review":
            implementation = latest(facts, "implementation")
            if not implementation or not matches_implementation(record, implementation):
                raise GovernanceError("review_binding_mismatch", "Review the latest exact task implementation")
            check_local_binding(self.namespace, reference, implementation)
            observation = implementation["observation"]
            manifest, _ = self._observe(task)
            if (manifest != observation["manifest"] or "review_requirement" in task
                    and observation.get("review_scope") != self._review_scope()):
                raise GovernanceError("stale_implementation", "Reconfirm the current implementation")
            return {"binding_digest": observation["binding_digest"], "independence": "unverified"}
        manifest, verification = self._observe(task)
        if manifest is None:
            raise GovernanceError("task_not_verified", "Current bounded-change completion required")
        if "review_requirement" in task:
            verification["review_scope"] = self._review_scope()
        binding = implementation_binding(self.namespace, reference, record, manifest,
                                         review_scope=verification.get("review_scope"))
        return {"manifest": manifest, "binding_digest": binding, **verification}

    def _summary(self, task: dict, facts: list[dict], reference: dict, is_current: bool,
                 cache: dict, detail: dict | None, *, advisory: bool) -> dict:
        implementation = latest(facts, "implementation")
        manifest = None
        verified = {"observed_check_runs": []}
        if is_current and (advisory or implementation or "bounded_change" in task):
            try:
                if implementation:
                    check_local_binding(self.namespace, reference, implementation)
                    if "review_requirement" in task:
                        if "review_scope" not in cache:
                            cache["review_scope"] = self._review_scope()
                        if implementation["observation"].get("review_scope") != cache["review_scope"]:
                            raise GovernanceError("review_binding_mismatch", "Reconfirm branch, project and inputs")
                # Every governed task still revalidates its own proposal, runs and inputs.
                if "bounded_change" in task:
                    manifest, verified = self._observe(task, detail, risk=advisory)
                    if advisory and manifest:
                        # Guided scopes still pass read policy before using these observations.
                        files = cache.setdefault("files", {})
                        for item in manifest["files"]:
                            files.setdefault(item["path"], item)
                else:
                    scope = (tuple(sorted(task["scope"])), implementation is None)
                    if scope not in cache:
                        cache[scope] = self._observe(task, allow_missing=implementation is None, cache=cache)
                    manifest, verified = cache[scope]
                    if detail is not None:
                        detail["manifest_digest"] = canonical_digest(manifest)
                        if any(not item["exists"] for item in manifest["files"]):
                            detail["planned_creation"] = True
            except GovernanceError as exc:
                verified["unavailable"] = exc.code
            except OSError:
                verified["unavailable"] = "target_unavailable"
        current = bool(implementation and manifest and manifest == implementation["observation"]["manifest"])
        if "review_requirement" in task and "confirmations" not in cache:
            cache["confirmations"] = self.confirmations()
        return progress(task, facts, current=current, verified=verified,
                        confirmations=cache.get("confirmations"))

    def list_plans(self, query: str, limit: int, after: str | None) -> dict:
        check_page(limit, query, after)
        items = self.store.plan_page(query, limit + 1, after)
        return validate("plan_list", {
            "schema_version": "1", "plans": items[:limit],
            "next_after": items[limit - 1]["plan_id"] if len(items) > limit else None,
        })

    def _handoff(self, plan: dict, status: dict, advice: dict, observations: dict,
                 handoff: dict | None, documents: list[dict], project_digest: str) -> dict:
        active = [ref for ref in documents if self.document_current(ref)]
        if handoff is None and active != documents:
            raise GovernanceError("document_not_current", "Use only accepted current document references")
        current = validate("plan_handoff", handoff_reference(
            plan, status, advice, self.store.evidence_scope(), observations,
            project_digest, active,
        ))
        if handoff is None:
            return current
        return validate("handoff_check", handoff_check(handoff, current, advice))

    def status(self, plan_id: str, revision: int | None, task_id: str | None,
               record_id: str | None, export: str | None, view: str = "full",
               handoff: dict | None = None, document_refs: list[dict] | None = None) -> dict:
        advisory = view in ("guidance", "handoff")
        if (view not in PLAN_STATUS_VIEWS
                or view != "full" and (record_id is not None or export is not None)
                or view in ("resume", "resume_with_reuse") and task_id is not None
                or view != "handoff" and (handoff is not None or document_refs is not None)):
            raise GovernanceError("invalid_plan_selection", "Use full for records, exports and focal detail")
        check_identity(plan_id, revision, task_id, record_id)
        if handoff is not None:
            check_size(handoff, 16_384)
            handoff = validate("plan_handoff", handoff)
            if (revision is not None or document_refs is not None or task_id is not None
                    or plan_id != handoff["plan_id"]):
                raise GovernanceError("invalid_plan_selection", "Revalidate only by plan ID and reference")
            if handoff["project_binding"] != self.store.evidence_scope():
                raise GovernanceError("handoff_project_mismatch", "Select the original workspace and runtime")
            document_refs = handoff["document_refs"]
        if document_refs is not None:
            if not isinstance(document_refs, list) or len(document_refs) > 8:
                raise GovernanceError("invalid_plan_selection", "Use at most eight document references")
            document_refs = [validate("reviewed_document_ref", ref) for ref in document_refs]
            if len({canonical_digest(ref) for ref in document_refs}) != len(document_refs):
                raise GovernanceError("invalid_plan_selection", "Supply distinct document references")
        plan = self.store.get_plan(plan_id, revision)
        if export is not None:
            if export not in ("json", "markdown") or task_id or record_id:
                raise GovernanceError("invalid_plan_selection", "Export the plan without selectors")
            return plan if export == "json" else {"markdown": _markdown(plan)}
        is_current = revision is None or revision == self.store.get_plan(plan_id)["plan_revision"]
        focus = None
        if advisory:
            focus, task_id = task_id, None
            if handoff and handoff["plan_revision"] == plan["plan_revision"]:
                focus = handoff["task_id"]
            if focus:
                _task(plan, focus)
            if view == "handoff" and not is_current:
                raise GovernanceError("plan_superseded", "Create a reference for the current revision")
        version, records = self.store.plan_history(plan_id, plan["plan_revision"], task_id, record_id)
        reference = plan_reference(plan)
        result = {**reference, "version": version, "is_current": is_current}
        if record_id:
            record = next(r for r in records if r["record_id"] == record_id)
            task_id = record["task_id"]
            result["record"] = record
            if "git_revision" in record:
                result["git_revision_source"] = "declared"
        tasks = [_task(plan, task_id)] if task_id else plan["tasks"]
        observe = is_current and (any("bounded_change" in task for task in tasks)
                                  or any(r["kind"] == "implementation" for r in records))
        # Cooperating effects cannot interleave the observations. Plan revisions and
        # progress can still advance independently, so validate both before returning.
        with self.operations.lock if observe or advisory else nullcontext():
            summaries, cache, observations = [], {}, {}
            by_task = {}
            for fact in records:
                by_task.setdefault(fact["task_id"], []).append(fact)
            for task in tasks:
                key = task["task_id"]
                detail = observations.setdefault(key, {}) if advisory or view == "resume_with_reuse" else None
                summaries.append(self._summary(task, by_task.get(key, []), reference, is_current,
                                               cache, detail, advisory=advisory))
            result.update(tasks=summaries, baseline=plan["baseline"])
            if not task_id:
                result.update(objective=plan["objective"],
                              next_task_id=next_task(tasks, summaries) if is_current else None)
            if advisory:
                run = cache["blocker"] if "blocker" in cache else self.store.local_blocker()
                blocker = self.store.get(run)["status"] if run else None
                advice = validate("plan_guidance", guidance(plan, result, focus, observations, blocker))
                if view == "handoff":
                    context = cache.get("context") or self.operations.context()
                    result = self._handoff(plan, result, advice, observations, handoff, document_refs or [],
                                           context.project_digest)
                else:
                    result = advice
            if is_current:
                self.store.check_plan_version(plan_id, plan["plan_revision"], version)
        if task_id:
            result["task"] = tasks[0]
            if record_id:
                summary = summaries[0]
                if record["kind"] == "progress":
                    result["record_current"] = is_current and summary["last_record_id"] == record_id
                elif record["kind"] == "implementation":
                    result["record_current"] = (summary["implementation_current"]
                                                and summary["implementation_id"] == record_id)
                else:
                    review = summary["review"]
                    result["record_current"] = review["current"] and review["record_id"] == record_id
                    from aag.domain.plans import review_provenance

                    result["review_provenance"] = validate("review_provenance", review_provenance(
                        record, cache["confirmations"] if "confirmations" in cache else self.confirmations(),
                        result["record_current"]))
            else:
                result["record_ids"] = [r["record_id"] for r in records]
            return result
        if view == "resume":
            return validate("plan_resume", _resume(plan, result, records))
        if view == "resume_with_reuse":
            selected = result["next_task_id"]
            return validate("plan_resume_with_reuse", {
                "schema_version": "1", "resume": _resume(plan, result, records),
                "reuse": observations.get(selected, {}).get("reuse"),
            })
        return result
