"""Safe structured failures and local human-readable views of the JSON facts."""

import json
import unicodedata

from aag.domain.errors import GovernanceError

RECOVERY = {
    "workspace_busy": "Wait for the owner, then inspect pending work. Never remove locks.",
    "workspace_identity_required": "Verify ownership before explicitly binding legacy state through the CLI.",
    "workspace_identity_mismatch": "Restore the original directory and check the registration. Do not adopt this database.",
    "workspace_unavailable": "Select an existing accessible workspace root.",
    "runtime_inside_workspace": "Check the selected paths and locate the original external runtime before retrying.",
    "invalid_local_config": "Check --config, permissions, UTF-8 and TOML settings.",
    "plan_not_found": "Check the project reference and use plan list to locate the plan.",
    "module_mcp_binding": "Verify the applied project onboarding run and active MCP file or use --portable.",
    "module_host_conflict": "Choose one compatible host for this file or use --portable.",
    "module_capability_missing": "Confirm required capabilities with the operator or use portable guidance.",
    "plan_superseded": "Inspect the latest plan revision and update the expected version.",
    "task_approval_required": "Inspect the exact proposal revision and digest with the local operator.",
    "approval_required": "Review the exact digest with the local operator.",
    "needs_reconciliation": "Inspect and reconcile the existing effect without executing it again.",
    "stale": "Inspect changed inputs and prepare a new revision if needed.",
    "optional_dependency_missing": "Use an installation with the requested optional extra.",
    "runtime_probe_failed": "Check permissions and available space on the selected runtime.",
    "mcp_probe_failed": "Check the active interpreter, MCP extra and local stdio permissions.",
    "mcp_probe_timeout": "Check process startup and stdio availability before repeating the synthetic probe.",
    "invalid_project_id": "Supply a nonblank project identifier of at most 128 characters.",
    "project_not_initialized": "Review the workspace and initialize its manifest explicitly.",
    "invalid_project_config": "Review .aag/project.yaml against the project contract.",
    "check_unavailable": "Check the executable or use an absolute path in the named check.",
    "invalid_mcp_capabilities": "Select compatible MCP groups for this server mode.",
}
# These adapters use operator guidance literals. Never echo arbitrary contract
# values, SDK exceptions, YAML, paths or snippets supplied by the caller.
_SAFE_MESSAGES = {
    "invalid_local_config", "invalid_project_id", "invalid_mcp_capabilities",
    "installation_conflict", "installation_failed", "installation_busy",
    "incompatible_installation", "installation_required", "invalid_wheel",
    "incompatible_state", "unsupported_python", "offline_source",
}


def failure(exc: GovernanceError, correlation_id: str) -> dict:
    code = exc.code
    category = "governance"
    if code.startswith(("invalid_", "unsupported_", "unknown_")):
        category = "validation"
    elif code.endswith(("_unavailable", "_missing", "_busy", "_not_found")):
        category = "availability"
    elif code.startswith("mcp_probe"):
        category = "transport"
    elif code.endswith(("_failed", "_error")):
        category = "execution"
    return {"code": code,
            "message": exc.message if code in _SAFE_MESSAGES else code.replace("_", " ").capitalize(),
            "component": category,
            "remediation": RECOVERY.get(code, "Inspect the selected context and request before continuing."),
            "retryable": code == "workspace_busy",
            "operator_action_required": code != "workspace_busy", "correlation_id": correlation_id}


def _text(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return "".join(c if not unicodedata.category(c).startswith("C") else ascii(c)[1:-1] for c in text)


def human(data: dict, table: bool = False) -> str:
    lines = []

    def display(value, depth):
        indent = "  " * depth
        if isinstance(value, dict) and value:
            for key, item in value.items():
                if isinstance(item, (list, dict)) and item:
                    lines.append(indent + _text(key))
                    display(item, depth + 1)
                elif key == "diff" and isinstance(item, str):
                    lines.extend(indent + _text(line) for line in item.split("\n"))
                else:
                    lines.append(f"{indent}{_text(key)}  {_text(item)}")
        elif isinstance(value, list) and value:
            if table and all(isinstance(row, dict) for row in value):
                columns = list(dict.fromkeys(key for row in value for key in row))
                cells = [list(map(_text, columns)), *[[_text(row.get(k, "")) for k in columns] for row in value]]
                widths = [max(map(len, col)) for col in zip(*cells)]
                lines.extend(indent + "  ".join(c.ljust(w) for c, w in zip(row, widths)) for row in cells)
            else:
                for item in value:
                    lines.append(indent + "-")
                    display(item, depth + 1)
        else:
            lines.append(indent + _text(value))

    display(data, 0)
    return "\n".join(lines)
