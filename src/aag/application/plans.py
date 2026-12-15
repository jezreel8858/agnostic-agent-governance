"""One local, append-only handoff across sessions. No agent or effect lifecycle."""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aag.application.operations import Operations
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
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
        if task.get("review_required"):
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
    result = {
        "schema_version": "1", **{k: v for k, v in status.items() if k != "tasks"},
        "resume_state": resume_state(status), "task_count": len(summaries),
        "reported_count": sum(t["state"] == "reported" for t in summaries),
        "decisions": plan["decisions"], "open_decisions": plan.get("open_decisions", []),
        "limitations": plan.get("limitations", []), "authority": "guidance_only",
        "task": _task(plan, selected) if selected else None,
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
    return validate("plan_resume", result)


@dataclass(kw_only=True)
class Plans:
    store: RunStore
    operations: Operations
    task_status: Callable[[str, int], dict]
    namespace: str

    def _governed(self, task: dict) -> dict:
        link = task["bounded_change"]
        report = self.task_status(link["task_id"], link["proposal_revision"])
        if report["proposal_digest"] != link["proposal_digest"]:
            raise GovernanceError("task_binding_conflict", "Expected the exact proposal digest")
        return report

    def register(self, payload: dict) -> dict:
        check_size(payload, 262_144)
        plan = validate("plan", payload)
        check_plan(plan)
        for task in plan["tasks"]:
            if "bounded_change" in task:
                report = self._governed(task)
                paths = {item["path"] for item in report["proposal"]["expected_manifest"]["files"]}
                paths.discard(self.operations.context().project_file)
                if set(task["scope"]) != paths:
                    raise GovernanceError("plan_scope_mismatch", task["task_id"])
        self.store.register_plan(plan)
        return plan_reference(plan)

    def _observe(self, task: dict) -> tuple[dict | None, dict]:
        if "bounded_change" in task:
            report = self._governed(task)
            valid = report["status"] == "completed" and report["current_verification"]["valid"]
            checks = [entry["run"]["run_id"] for entry in report["runs"]
                      if entry["role"] == "verify" and valid]
            return (report["current_verification"]["manifest"] if valid else None,
                    {"bounded_status": report["status"], "observed_check_runs": checks})
        blocker = self.store.local_blocker()
        if blocker is not None:
            raise GovernanceError("workspace_busy", blocker)
        context = self.operations.context()
        if any(is_protected_target(path, context.policy.protected_paths) for path in task["scope"]):
            raise GovernanceError("protected_target", "Use unprotected project files for guided evidence")
        _, decision = self.operations.plan({
            "schema_version": "1", "request_id": "plan:" + task["task_id"],
            "capability": "workspace.read", "effect": "read", "targets": task["scope"], "parameters": {},
        }, context)
        if decision.status != "allow":
            raise GovernanceError("operation_denied", "Guided observation requires permitted reads")
        manifest = self.operations.observe(task["scope"])
        if not all(item["exists"] for item in manifest["files"]):
            raise GovernanceError("target_missing", "A file disappeared during observation")
        return manifest, {"observed_check_runs": []}

    def record(self, payload: dict) -> dict:
        check_size(payload, 16_384)
        record = validate("plan_record", payload)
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

    def _evidence(self, task: dict, record: dict, reference: dict, facts: list[dict]) -> dict:
        if record["kind"] == "review":
            implementation = latest(facts, "implementation")
            if not implementation or not matches_implementation(record, implementation):
                raise GovernanceError("review_binding_mismatch", "Review the latest exact task implementation")
            check_local_binding(self.namespace, reference, implementation)
            observation = implementation["observation"]
            manifest, _ = self._observe(task)
            if manifest != observation["manifest"]:
                raise GovernanceError("stale_implementation", "Reconfirm the current implementation")
            return {"binding_digest": observation["binding_digest"], "independence": "unverified"}
        manifest, verification = self._observe(task)
        if manifest is None:
            raise GovernanceError("task_not_verified", "Current bounded-change completion required")
        binding = implementation_binding(self.namespace, reference, record, manifest)
        return {"manifest": manifest, "binding_digest": binding, **verification}

    def _summary(self, task: dict, facts: list[dict], reference: dict, is_current: bool) -> dict:
        implementation = latest(facts, "implementation")
        manifest = None
        verified = {"observed_check_runs": []}
        if is_current and (implementation or "bounded_change" in task):
            try:
                if implementation:
                    check_local_binding(self.namespace, reference, implementation)
                manifest, verified = self._observe(task)
            except GovernanceError as exc:
                verified["unavailable"] = exc.code
        current = bool(implementation and manifest and manifest == implementation["observation"]["manifest"])
        return progress(task, facts, current=current, verified=verified)

    def list_plans(self, query: str, limit: int, after: str | None) -> dict:
        check_page(limit, query, after)
        items = self.store.plan_page(query, limit + 1, after)
        return validate("plan_list", {
            "schema_version": "1", "plans": items[:limit],
            "next_after": items[limit - 1]["plan_id"] if len(items) > limit else None,
        })

    def status(self, plan_id: str, revision: int | None, task_id: str | None,
               record_id: str | None, export: str | None, view: str = "full") -> dict:
        if view not in ("full", "resume") or (
            view == "resume" and any(v is not None for v in (task_id, record_id, export))
        ):
            raise GovernanceError("invalid_plan_selection", "Resume accepts only a plan and optional revision")
        check_identity(plan_id, revision, task_id, record_id)
        plan = self.store.get_plan(plan_id, revision)
        if export is not None:
            if export not in ("json", "markdown") or task_id or record_id:
                raise GovernanceError("invalid_plan_selection", "Export the plan without selectors")
            return plan if export == "json" else {"markdown": _markdown(plan)}
        is_current = revision is None or revision == self.store.get_plan(plan_id)["plan_revision"]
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
        with self.operations.lock if observe else nullcontext():
            summaries = []
            for task in tasks:
                facts = records if task_id else [r for r in records if r["task_id"] == task["task_id"]]
                summaries.append(self._summary(task, facts, reference, is_current))
            if is_current:
                self.store.check_plan_version(plan_id, plan["plan_revision"], version)
        result.update(tasks=summaries, baseline=plan["baseline"])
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
            else:
                result["record_ids"] = [r["record_id"] for r in records]
            return result
        result.update(objective=plan["objective"],
                      next_task_id=next_task(tasks, summaries) if is_current else None)
        return _resume(plan, result, records) if view == "resume" else result
