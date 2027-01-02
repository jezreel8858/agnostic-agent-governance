"""Translate stable failures into one safe next step. Never issue another call."""

from aag.contracts.validation import ContractError
from aag.domain.errors import GovernanceError
from aag.interfaces.mcp_contracts import CONTRACTS, documents_enabled, work_actions, work_fields
from aag.interfaces.presentation import failure

_STOP = {
    "ecosystem_changed": (
        "Stop. Confirm the current configuration with the operator. Reconnect only this MCP server "
        "once. In a fresh chat check its catalog and revalidate the window and project with a read. "
        "If still inconsistent, stop. Reconcile any uncertain effect. Never replay it."
    ),
    "window_mismatch": "Stop. Confirm the original server and window with the operator. Never switch windows.",
    "handoff_project_mismatch": "Stop. Confirm the original project and its matching context with the operator.",
    "invalid_project_ref": "Confirm the qualified project_ref with the operator. Never substitute a similar name.",
    "project_not_in_window": (
        "Stop. Project not in window. Do not retry or substitute another project_ref. "
        "Ask the operator to verify admission in the original window."
    ),
    "worktree_changed": "Stop. Recheck the same worktree and commit with the operator. Never switch checkouts.",
    "reservation_stale": "Stop. Verify the same session and reservation generation with the operator.",
    "operator_required": "Stop. Only the local operator may perform this action.",
    "unknown_tool": "Use the active catalog. Ask the operator if a required capability is unavailable.",
    "collaboration_disabled": "Plan access requires the operator to enable collaboration.",
    "documents_disabled": "Document references require the operator to enable documents.",
    "module_disabled": (
        "Stop. Do not retry, list more pages or continue locally. Report module_disabled to the operator. "
        "Confirm scope and enabled[].id. installed[].id identifies a library."
    ),
    "module_selection_changed": (
        "Stop. A selection_id mismatch alone does not prove a state change. "
        "Have the operator revalidate the project and connection and compare selection_id "
        "with the complete selection from that listing. Do not retry."
    ),
    "module_page": (
        "Stop. Ask the operator to check the listing, routing and connection. Only a next page uses "
        "a positive offset. It requires the returned next_offset and selection_id=selection. "
        "Omit resource entirely, even an empty string, and omit context. Do not retry."
    ),
    "plan_task_not_found": "Stop. Check the plan and task_id with the operator. Facts use record_id in full.",
    "invalid_plan_selection": "Stop. Check the view, selectors and document limits with the operator.",
}
_OMIT = "Omit unavailable fields. Follow the active variant in the catalog."
_EXTRA = {"additionalProperties", "propertyNames", "unevaluatedProperties"}
_MISSING = {"required", "dependentRequired"}


def is_read(tool: str, inputs: dict) -> bool:
    if tool == "work_context":
        request = inputs.get("request")
        return isinstance(request, dict) and request.get("action") in ("list", "readiness", "status", "integration")
    if tool == "workspace_inventory":
        return not inputs.get("refresh")
    return tool in {
        "module_read", "pending", "plan_list", "plan_status", "run_status", "task_status", "consultation_status",
        "memory_query", "specification_query", "ecosystem_projects", "project_resolve", "ecosystem_plan_status",
    }


def _inventory_hint(tool: str, inputs: dict, bound: bool) -> str | None:
    """Describe one consumer recovery, using argument names only. Never select a window here."""
    stop = "Stop on ambiguity, changed identity, another conflict or uncertain effects."
    if tool == "workspace_inventory":
        window = "omit window" if bound else "keep the original window, omit only if originally omitted"
        return ("If already recovering, stop. Otherwise retry workspace_inventory once "
                f"with the same arguments ({window}, no refresh). "
                f"Verify the original selection. {stop}")

    context = inputs.get("work_context")
    if context and "work_id" in context:
        window = "omit request.window" if bound else "set request.window=work_context.window"
        return ('Call work_context once with request.action="status", request.schema_version="1" and the same '
                f"work_id and session_ref ({window}). Match window, work_id, session_ref, project_ref, "
                "worktree_ref, revision and reservation generation exactly. Only inventory_generation may advance. "
                f"Retry the original read once with the unique matching targets[].context as work_context. {stop}")

    if bound:
        source = 'workspace_inventory(observe="auto") (omit window)'
    elif tool == "work_context":
        source = 'workspace_inventory(window=request.window, observe="auto")'
    elif context:
        source = 'workspace_inventory(window=work_context.window, observe="auto")'
    else:
        # An unbound, context-free read has no window identity to recover.
        return None

    if context:
        retry = ("Match the original window, project_ref and project_id. Only inventory_generation may advance. "
                 "Retry the original read once with that unique returned context as work_context.")
    elif tool == "work_context":
        retry = "Verify the original window and selection. Retry once with the same request unchanged."
    else:
        retry = "Verify the original selection. Retry the same read once with unchanged arguments."
    return f"Reread {source} once. {retry} {stop}"


def _contract_hint(exc: ContractError, tool: str, inputs: dict, enabled: set[str], bound: bool) -> str | None:
    field, rule, choices = exc.field, exc.rule, exc.expected
    if (bound and tool == "workspace_inventory" and exc.contract == "arguments"
            and field == "window" and is_read(tool, inputs)):
        # Some clients hide the offending argument in the card. Report only
        # its JSON kind, never the input, a nested key or a client type name.
        kind = {type(None): "null", int: "number", float: "number", bool: "boolean",
                list: "array", dict: "object", str: "string"}.get(type(inputs.get("window")))
        detail = f"Received {kind}. " if "window" in inputs and kind else ""
        return (f'{detail}Omit arguments.window entirely on this bound server, including null. '
                'For discovery use workspace_inventory(observe="auto"). '
                'Stop if the original window or project cannot be confirmed.')
    if exc.contract in {"workspace_context", "work_context"} or (
        exc.contract == "arguments" and field == "work_context"
    ):
        window = "omit window" if bound else "supply the original window explicitly"
        source = ("work_context status with the same work_id and session_ref" if exc.contract == "work_context"
                  else 'workspace_inventory with observe="auto" for the same project or status for the same worktree')
        hint = f"Invalid work_context ({field or 'fields'}, {rule}). Reuse the full context from {source} ({window})."
        if exc.contract == "workspace_context" and rule == "additionalProperties":
            hint += (" For main checkout copy only projects[].context."
                     " Keep inventory_generation without adding generation.")
        return hint
    if exc.contract == "work_request":
        key = "request"
        action = inputs["request"].get("action")
        if exc.code == "unsupported_schema_version":
            return f'Use request.schema_version "{choices[0]}".'
        if action not in work_actions(enabled):
            return "Use request.action from " + ", ".join(work_actions(enabled)) + ". Start with list."
        # A common property constraint can fail before the action discriminator.
        # Restrict the entire subtree, not just the fields named by required.
        active = work_fields(action, enabled)
        root = exc.location.partition(".")[0].removesuffix("[]")
        if root and root not in active:
            return _OMIT
        if not root and rule in _MISSING and not set(choices).issubset(active):
            return _OMIT
        if not root and rule in _EXTRA:
            choices = active
        if action == "status" and field == "work_id" and rule == "required":
            return "Status requires work_id. Discover it with list. An empty list is valid."
    elif exc.contract == "arguments":
        if tool == "module_read" and rule in _EXTRA and "tool_uses" in inputs:
            # The batch was rejected before dispatch. Never interpret its nested targets or routing.
            return ("Batch rejected. No nested call ran. Pass one direct argument object to module_read. "
                    "Keep other calls separate. Preserve the verified project and context. "
                    "Stop if the intended request or routing is unclear.")
        if tool == "module_read" and rule in _EXTRA and "{}" in inputs:
            return ("Braces are not a field name. To list guidance, pass only required project routing. "
                    "For an individual checkout without routing, send an empty object with zero fields.")
        key = "arguments"
        if bound and tool in {"workspace_inventory", "workspace_roots"} and rule in _EXTRA:
            choices = tuple(k for k in choices if k != "window")
    else:
        key = next((k for k, kind in CONTRACTS.get(tool, {}).items() if kind == exc.contract), None)
        if key is None:
            # A failing output or internal contract is not an invitation to amend inputs.
            return None
        if key == "document_refs":
            key += "[]"
    target = f"{key}.{exc.location}" if exc.location else key
    if not documents_enabled(enabled) and tool in {"work_context", "plan_status"}:
        # A returned handoff still requires its empty array. Never suggest
        # editing that evidence or supplying a reference the profile rejects.
        if "handoff.document_refs" in target or (
            target.endswith("handoff") and rule in _MISSING and "document_refs" in choices
        ):
            return "Reuse a complete returned handoff without document references. Follow the active catalog."
        if target.startswith(("document_refs[]", "arguments.document_refs")):
            return _OMIT
        if rule in _EXTRA:
            choices = tuple(k for k in choices if k != "document_refs")
    if exc.code == "unsupported_schema_version":
        return f'Use {target} "{choices[0]}".'
    names = ", ".join(choices[:12])
    if rule in _MISSING and names:
        return "Include " + ", ".join(f"{target}.{name}" for name in choices[:12]) + "."
    if rule in _EXTRA:
        return f"Use only these fields in {target}: {names}." if names and len(choices) <= 12 else (
            f"Remove extra fields in {target}. Follow the catalog for this variant."
        )
    if rule in {"enum", "type", "const"} and names:
        return f"Use {names} for {target}."
    if rule == "maxItems" and names:
        return f"Supply at most {names} items in {target}."
    return f"Check {target} against the catalog ({rule})."


def recovery(
    exc: Exception, correlation_id: str, tool: str, inputs: dict, enabled: set[str], *, bound: bool = False,
) -> dict:
    if not isinstance(exc, GovernanceError):
        exc = GovernanceError("operation_error", "Operation failed")
    code = exc.code
    # CLI-only operator messages may contain local detail. Use only fixed text on MCP.
    error = failure(GovernanceError(code, code.replace("_", " ").capitalize()), correlation_id)
    hint = None
    if (isinstance(exc, ContractError) and exc.contract == "delegation_context"
            and tool == "module_read" and inputs.get("context") is not None):
        message = ("Stop. Report the invalid delegation context to the operator. "
                   "Do not construct or edit context. It is not an inventory request or project route.")
        error.update(message=message, remediation=message, retryable=False, operator_action_required=True)
    elif isinstance(exc, ContractError):
        hint = _contract_hint(exc, tool, inputs, enabled, bound)
    elif tool == "module_read" and code == "module_parameters":
        if (inputs.get("parameters") == {} and inputs.get("resource") is None
                and inputs.get("context") is None and inputs.get("detail") is None
                and inputs.get("selection_id") is None and inputs.get("offset", 0) == 0):
            hint = ("For the first listing omit parameters, even {}. Use only the same project routing "
                    "fields. Supply parameters only to render a prompt.")
        else:
            message = ("Stop. Do not retry with changed or removed parameters. Report module_parameters "
                       "to the operator. Only prompt rendering accepts parameters.")
            error.update(message=message, remediation=message)
    elif tool == "module_read" and inputs.get("context") is None and (
            code == "module_selection_required" or
            (code == "module_disabled" and isinstance(inputs.get("resource"), str)
             and "/" in inputs["resource"])):
        hint = ("List module_read in the same context and connection. Use resource=enabled[].id, "
                "never reference, and selection_id=selection. Stop on mismatch or ambiguity.")
    elif tool == "plan_status" and code == "invalid_plan_selection" and (
            inputs.get("handoff") is None and inputs.get("document_refs") is None):
        if inputs.get("view") in ("resume", "resume_with_reuse") and any(
                inputs.get(k) is not None for k in ("task_id", "record_id", "export")):
            hint = ("Omit selectors and export for resume or resume_with_reuse. In full use task_id "
                    "for a task or record_id for a fact. Stop if the intended selection is unclear.")
        elif inputs.get("export") is not None and (
                inputs.get("view", "full") != "full" or inputs.get("task_id") is not None
                or inputs.get("record_id") is not None):
            hint = "Export only in full without task_id or record_id. Stop if the requested scope is unclear."
        elif inputs.get("record_id") is not None and inputs.get("view", "full") != "full":
            hint = "Use record_id only in full. Stop if the intended view is unclear."
    elif code == "work_context_required" and "workspace_inventory" in enabled:
        window = "omit window" if bound else "supply the original window explicitly"
        hint = (f'Select the intended project context from workspace_inventory with observe="auto" ({window}) '
                'as work_context. If ambiguous ask once with eligible aliases and Cancel. '
                'For a worktree use status with the same work_id and session_ref.')
    elif code == "invalid_observation":
        hint = 'Observe with observe="auto" and omit refresh. Do not publish changes.'
    elif code == "inventory_conflict" and is_read(tool, inputs) and "workspace_inventory" in enabled:
        hint = _inventory_hint(tool, inputs, bound)
    elif code == "workspace_busy" and is_read(tool, inputs):
        hint = "Wait for the owner. Retry this read once in the same context, then stop. Never remove locks."
    if hint:
        error.update(message=hint, remediation=hint, operator_action_required=False)
    elif code in _STOP:
        error.update(remediation=_STOP[code])
        # Some clients summarize only message. Keep the stop and the field
        # visible there too, without relaxing the operator requirement.
        if (code in {"project_not_in_window", "ecosystem_changed"}
                or tool == "plan_status" and code in {"plan_task_not_found", "invalid_plan_selection"}
                or tool == "module_read" and code in {"module_disabled", "module_selection_changed", "module_page"}):
            error["message"] = error["remediation"]
    elif code in {"inventory_conflict", "workspace_busy", "needs_reconciliation", "operation_error"}:
        error.update(retryable=False, operator_action_required=True,
                     remediation="Stop. Inspect the original state with the operator and reconcile any uncertain "
                     "effect before continuing. Never replay it.")
    return error
