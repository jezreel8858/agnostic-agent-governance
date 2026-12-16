"""Advice from an observed plan. No authority, transition or new choice of dependencies."""

from __future__ import annotations

from aag.domain.plans import dependency_state, resume_state
from aag.domain.risk import plan_risk
from aag.domain.serialization import canonical_digest

# Role, safe next step, and explanation. Codes are stable across CLI and MCP.
_ACTIONS = {
    "protected_target": ("planning", "revise_scope", "O escopo inclui um alvo protegido pela política."),
    "operation_denied": ("operator", "inspect_read_controls", "A leitura do escopo não está autorizada."),
    "observation_unavailable": ("operator", "inspect_target", "Não foi possível observar o escopo declarado."),
    "planned_creation": ("implementation", "review_creation", "O escopo inclui arquivo novo em diretório válido."),
    "control_unavailable": ("operator", "restore_controls", "Falta um controle obrigatório para a operação."),
    "implementation_pending": ("implementation", "implement_within_scope", "A implementação está pendente."),
    "pending": ("implementation", "inspect_progress", "Há pendências no último relato de progresso."),
    "review_pending": ("review", "review_current_implementation", "A implementação atual exige revisão."),
    "changes_requested": ("implementation", "address_findings", "O parecer atual pede correções."),
    "inconclusive": ("review", "resolve_review_gaps", "O parecer atual é inconclusivo."),
    "pending_approval": ("operator", "inspect_proposal", "Falta aprovação local da proposta exata."),
    "ready": ("implementation", "check_preconditions", "Proposta aprovada. Revalide antes de agir."),
    "incomplete": ("operator", "inspect_run_history", "A conclusão não está comprovada."),
    "stale": ("implementation", "revalidate_inputs", "A evidência não corresponde ao estado atual."),
    "superseded": ("operator", "inspect_current_proposal", "Outra revisão substituiu esta proposta."),
    "dependency_unsatisfied": ("planning", "inspect_dependencies", "Há pré-requisitos sem evidência atual."),
    "running": ("operator", "confirm_executor_state", "Uma operação pode estar em execução. Não a repita."),
    "failed": ("implementation", "inspect_failure", "Uma operação falhou. Examine o resultado histórico."),
    "needs_reconciliation": ("operator", "reconcile_explicitly", "Há efeito incerto. Não o repita."),
    "plan_superseded": ("planning", "inspect_current_revision", "Outra revisão substituiu o plano."),
    "inconsistent": ("operator", "inspect_bindings", "Os vínculos são inconsistentes ou indisponíveis."),
    "reported": ("review", "inspect_report", "Conclusão relatada no plano. Confira a cobertura."),
    "governed_verified": ("review", "inspect_verified_checks", "Checks válidos para a proposta exata."),
    "record_implementation": ("implementation", "record_verified_result", "Falta vincular a conclusão ao plano."),
    "no_eligible_task": ("planning", "inspect_plan", "Nenhuma tarefa elegível foi identificada."),
}
_BLOCKING = frozenset({
    "pending_approval", "incomplete", "stale", "superseded", "running", "failed", "needs_reconciliation",
})


def _ancestors(task_id: str, dependencies: dict) -> set:
    ancestors = set()
    pending = list(dependencies[task_id])
    while pending:
        key = pending.pop()
        if key not in ancestors:
            ancestors.add(key)
            pending.extend(dependencies[key])
    return ancestors


def _entry(summary: dict, details: dict, current: bool, blocker: str | None,
           missing: list, complete: bool) -> dict:
    state = summary["state"]
    bounded = summary.get("bounded_status")
    reuse = details.get("reuse", {})
    reusable = reuse.get("reusable", False)
    blocked = []
    if not current:
        blocked.append("plan_superseded")
    if blocker:
        blocked.append(blocker)
    if "control_unavailable" in reuse.get("invalidations", ()):
        blocked.append("control_unavailable")
    if "unavailable" in summary and not blocker:
        failure = summary["unavailable"]
        if failure in {"protected_target", "operation_denied"}:
            blocked.append(failure)
        elif summary["mode"] == "guided" and failure != "review_binding_mismatch":
            blocked.append("observation_unavailable")
        else:
            blocked.append("inconsistent")
    if missing:
        blocked.append("dependency_unsatisfied")
    if bounded in _BLOCKING and bounded not in blocked:
        blocked.append(bounded)
    if (state == "stale" or (bounded == "completed" and not reusable)) and "stale" not in blocked:
        blocked.append("stale")
    reason = state
    if blocked:
        reason = blocked[0]
    elif complete and reusable:
        reason = "governed_verified"
    elif state == "implementation_pending":
        if details.get("planned_creation"):
            reason = "planned_creation"
        elif reusable:
            reason = "record_implementation"
        elif bounded == "ready":
            reason = "ready"
    return {
        "task_id": summary["task_id"], "state": state, "reason_code": reason,
        "available": not blocked and not complete, "blocked_by": blocked,
        "prerequisites_met": not missing, "unsatisfied_dependencies": missing,
        "completion_verified": reusable, "bounded_status": bounded,
        "unavailable": summary.get("unavailable"),
    }


def guidance(plan: dict, status: dict, focus: str | None, observations: dict,
             blocker: str | None) -> dict:
    """Explain all prerequisites in plan order, including those outside the selector."""
    dependencies, complete = dependency_state(plan["tasks"], status["tasks"])
    ancestors = {k: _ancestors(k, dependencies) for k in dependencies}
    entries = []
    for summary in status["tasks"]:
        key = summary["task_id"]
        upstream = [k for k in dependencies if k in ancestors[key]]
        missing = [k for k in upstream if k not in complete]
        entry = _entry(summary, observations.get(key, {}), status["is_current"],
                       blocker, missing, key in complete)
        entries.append({**entry, "dependencies": dependencies[key], "transitive_dependencies": upstream})
    available = [t["task_id"] for t in entries if t["available"]]
    selected = focus or (available[0] if available else status["next_task_id"])
    if not selected and len(entries) == 1:
        selected = entries[0]["task_id"]
    selected_entry = next((t for t in entries if t["task_id"] == selected), None)
    state = resume_state(status)
    if selected_entry:
        reason = selected_entry["reason_code"]
    elif not status["is_current"]:
        reason = "plan_superseded"
    elif blocker:
        reason = blocker
    elif entries and all(t["completion_verified"] for t in entries) and state == "reported":
        reason = "governed_verified"
    else:
        reason = state if state in _ACTIONS else "no_eligible_task"
    role, action, explanation = _ACTIONS[reason]
    observed = observations.get(selected, {})
    selected_task = next((t for t in plan["tasks"] if t["task_id"] == selected), None)
    evidence = next((s for s in status["tasks"] if s["task_id"] == selected), None)
    scope = selected_task["scope"] if selected_task else plan["scope"]
    risk = plan_risk(plan, scope, reason, observed.get("risk"))
    return {
        "schema_version": "1", "authority": "guidance_only",
        **{k: status[k] for k in ("plan_id", "plan_revision", "plan_digest", "version",
                                  "is_current", "next_task_id")},
        "resume_state": state, "selected_task_id": selected,
        "available_task_ids": available, "workspace_blocker": blocker,
        "independent_task_ids": [
            key for key in dependencies if selected and key != selected
            and key not in ancestors[selected] and selected not in ancestors[key]
        ],
        "tasks": [t for t in entries if not focus or t["task_id"] == focus or t["task_id"] in ancestors[focus]],
        "recommendation": {"reason_code": reason, "role": role, "action": action, "explanation": explanation},
        "risk": risk, "reuse": observed.get("reuse"), "evidence": evidence,
        "limitations": ["no_execution", "no_parallel_authority", "revalidate_before_effect"],
        "details": {"operation": "plan_status", "view": "full", "task_id": selected},
    }


def handoff_reference(plan: dict, status: dict, advice: dict, project: str, observations: dict,
                      project_digest: str, documents: list[dict]) -> dict:
    """No free-form reports, path names, approval payloads or model conversations."""
    evidence = advice["evidence"] or {}
    ids = [evidence.get(key) for key in ("implementation_id", "progress_id")]
    ids.append(evidence.get("review", {}).get("record_id"))
    digest = canonical_digest({
        "project_digest": project_digest, "tasks": status["tasks"], "observations": observations,
        "workspace_blocker": advice["workspace_blocker"],
    })
    return {
        "schema_version": "1", "authority": "guidance_only",
        "project_binding": project, "observation_digest": digest,
        **{k: status[k] for k in ("plan_id", "plan_revision", "plan_digest", "version")},
        "task_id": advice["selected_task_id"],
        "record_ids": [key for key in ids if key],
        "check_run_ids": (advice["reuse"] or {}).get("run_ids", []),
        "decisions": [key for key in ("decisions", "open_decisions") if plan.get(key)],
        "document_refs": documents,
        "pending": sorted({entry["reason_code"] for entry in advice["tasks"]
                           if entry["task_id"] == advice["selected_task_id"]
                           and (entry["blocked_by"] or entry["available"])}),
        "limitations": ["revalidate_on_resume", "explicit_inputs_only"],
    }


def handoff_check(previous: dict, current: dict, advice: dict) -> dict:
    causes = {
        "plan_revision": "plan_superseded", "plan_digest": "plan_digest_changed",
        "version": "facts_changed", "observation_digest": "observations_changed",
        "document_refs": "document_changed",
    }
    changes = [reason for key, reason in causes.items() if previous[key] != current[key]]
    if current != previous and not changes:
        changes.append("reference_changed")
    if advice["workspace_blocker"] or any(t["unavailable"] for t in advice["tasks"]):
        changes.append("observation_unavailable")
    return {
        "schema_version": "1", "authority": "guidance_only",
        "status": "changed" if changes else "current", "changes": changes,
        "reference": current, "guidance": advice,
    }
