"""Translate stable failures into one safe next step. Never issue another call."""

from aag.contracts.validation import ContractError
from aag.domain.errors import GovernanceError
from aag.interfaces.mcp_contracts import CONTRACTS, work_actions, work_fields
from aag.interfaces.presentation import failure

_STOP = {
    "window_mismatch": "Stop. Confirm the original server and window with the operator. Never switch windows.",
    "handoff_project_mismatch": "Stop. Confirm the original project and its matching context with the operator.",
    "invalid_project_ref": "Confirm the qualified project_ref with the operator. Never substitute a similar name.",
    "project_not_in_window": "Stop. Ask the operator to verify admission in the original window.",
    "worktree_changed": "Stop. Recheck the same worktree and commit with the operator. Never switch checkouts.",
    "reservation_stale": "Stop. Verify the same session and reservation generation with the operator.",
    "operator_required": "Stop. Only the local operator may perform this action.",
    "unknown_tool": "Use the active catalog. Ask the operator if a required capability is unavailable.",
    "collaboration_disabled": "Plan access requires the operator to enable collaboration.",
    "documents_disabled": "Document references require the operator to enable documents.",
}


def _reading(tool: str, inputs: dict) -> bool:
    if tool == "work_context":
        request = inputs.get("request")
        return isinstance(request, dict) and request.get("action") in ("list", "status", "integration")
    if tool == "workspace_inventory":
        return not inputs.get("refresh")
    return tool in {
        "pending", "plan_list", "plan_status", "run_status", "task_status", "consultation_status",
        "memory_query", "specification_query", "ecosystem_projects", "project_resolve", "ecosystem_plan_status",
    }


def _contract_hint(exc: ContractError, tool: str, inputs: dict, enabled: set[str]) -> str | None:
    field, rule, choices = exc.field, exc.rule, exc.expected
    if exc.contract in {"workspace_context", "work_context"} or (
        exc.contract == "arguments" and field == "work_context"
    ):
        source = "work_context status with the same work_id and session_ref" if (
            exc.contract == "work_context"
        ) else 'workspace_inventory(observe="auto") for the intended project or status for the same worktree'
        return f"Invalid work_context ({field or 'fields'}, {rule}). Reuse the full context from {source}."
    if exc.contract == "work_request":
        key = "request"
        action = inputs["request"].get("action")
        if field != "schema_version" and action not in work_actions(enabled):
            return "Use request.action from " + ", ".join(work_actions(enabled)) + ". Start with list."
        if action == "status" and field == "work_id" and rule == "required":
            return "Status requires work_id. Discover it with list. An empty list is valid."
        if rule in {"propertyNames", "additionalProperties"} and field is None:
            choices = work_fields(action, enabled)
        if rule == "dependentRequired" and not set(choices).issubset(work_fields(action, enabled)):
            return "Omit fields for disabled capabilities. Follow the active action in the catalog."
    elif exc.contract == "arguments":
        key = "arguments"
    else:
        key = next((k for k, kind in CONTRACTS.get(tool, {}).items() if kind == exc.contract), None)
        if key is None:
            # A failing output or internal contract is not an invitation to amend inputs.
            return None
    if exc.code == "unsupported_schema_version":
        return f'Use schema_version "{choices[0]}" in {key}.'
    names = ", ".join(choices[:12])
    if rule in {"required", "dependentRequired"} and names:
        return f"Include {names} in {key}."
    if rule in {"additionalProperties", "propertyNames", "unevaluatedProperties"}:
        return f"Use only these fields in {field or key}: {names}." if names and len(choices) <= 12 else (
            f"Remove extra fields in {field or key}. Follow the catalog for this variant."
        )
    if rule in {"enum", "type", "const"} and names:
        return f"Use {names} for {field or key}."
    if rule == "maxItems" and names:
        return f"Supply at most {names} items in {field}."
    return f"Check {field or key} against the catalog ({rule})."


def recovery(exc: Exception, correlation_id: str, tool: str, inputs: dict, enabled: set[str]) -> dict:
    if not isinstance(exc, GovernanceError):
        exc = GovernanceError("operation_error", "Operation failed")
    code = exc.code
    # CLI-only operator messages may contain local detail. Use only fixed text on MCP.
    error = failure(GovernanceError(code, code.replace("_", " ").capitalize()), correlation_id)
    hint = None
    if isinstance(exc, ContractError):
        hint = _contract_hint(exc, tool, inputs, enabled)
    elif code == "work_context_required" and "workspace_inventory" in enabled:
        hint = ('Select the intended project context from workspace_inventory(observe="auto") as work_context. '
                'For a worktree use status with the same work_id and session_ref.')
    elif code == "invalid_observation":
        hint = 'Observe with observe="auto" and omit refresh. Do not publish changes.'
    elif code == "inventory_conflict" and _reading(tool, inputs) and "workspace_inventory" in enabled:
        context = inputs.get("work_context") or {}
        source = ("work_context status with the same work_id and session_ref. Verify worktree_ref, revision "
                  "and generation" if "work_id" in context else 'workspace_inventory(observe="auto")')
        hint = (f"Reread {source} once. Match the exact window and project_ref. Reuse only the returned "
                "context for the same read. Stop on ambiguity, changed identity or another conflict.")
    elif code == "workspace_busy" and _reading(tool, inputs):
        hint = "Wait for the owner. Retry this read once in the same context, then stop. Never remove locks."
    if hint:
        error.update(message=hint, remediation=hint, operator_action_required=False)
    elif code in _STOP:
        error.update(remediation=_STOP[code])
    elif code in {"inventory_conflict", "workspace_busy", "needs_reconciliation", "operation_error"}:
        error.update(retryable=False, operator_action_required=True,
                     remediation="Stop. Inspect the original state with the operator and reconcile any uncertain "
                     "effect before continuing. Never replay it.")
    return error
