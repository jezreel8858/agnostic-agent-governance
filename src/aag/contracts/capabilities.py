"""Closed MCP inventory shared by transports, projections and preflight."""

from typing import Literal, get_args

from aag.domain.errors import GovernanceError
from aag.domain.work_items import READ_FIELDS

PlanStatusView = Literal["full", "resume", "resume_with_reuse", "guidance", "handoff"]
PLAN_STATUS_VIEWS = get_args(PlanStatusView)
WORK_ITEM_FIELDS = tuple(sorted(READ_FIELDS))

GROUPS = {
    "modules": ("module_read",),
    "parallel": ("work_context", "workspace_inventory", "workspace_roots"),
    "documents": ("memory_query", "specification_query"),
    "operations": ("prepare", "run_status", "execute", "reconcile"),
    "tasks": ("task_prepare", "task_status", "task_execute", "task_reconcile"),
    "collaboration": ("plan_register", "plan_status", "plan_record", "plan_list"),
    "ecosystem": ("ecosystem_projects", "project_resolve"),
    "knowledge": ("consultation_prepare", "consultation_status", "consultation_execute",
                  "consultation_reconcile", "consultation_verify"),
    "work_items": ("work_item_capabilities", "work_item_read", "work_item_search", "work_item_resume"),
    "work_item_publication": ("work_item_prepare", "work_item_status", "work_item_execute",
                              "work_item_reconcile"),
}

# New groups require an operator decision. Keep the legacy inventory and order.
_DEFAULT = ("operations", "tasks", "collaboration", "ecosystem", "knowledge")


def groups(settings: dict) -> list[str]:
    if "mcp" not in settings:
        return list(_DEFAULT)
    value = settings["mcp"]
    if (not isinstance(value, dict) or set(value) != {"capabilities"}
            or not isinstance(value["capabilities"], list) or not value["capabilities"]
            or not all(isinstance(g, str) and g in GROUPS for g in value["capabilities"])
            or len(set(value["capabilities"])) != len(value["capabilities"])):
        raise GovernanceError("invalid_local_config", "Use distinct supported mcp.capabilities")
    return value["capabilities"]


def effective_groups(ecosystem: bool, settings: dict | None = None) -> set[str]:
    """Groups actually offered by this server mode, before any host-side restrictions."""
    enabled = set(groups(settings or {}))
    if ecosystem and "ecosystem" not in enabled:
        raise GovernanceError("invalid_mcp_capabilities", "Enable ecosystem for project routing")
    if not ecosystem:
        enabled.discard("ecosystem")
    if not enabled:
        raise GovernanceError("invalid_mcp_capabilities", "Enable a group for individual workspaces")
    return enabled


def tool_names(ecosystem: bool = False, settings: dict | None = None) -> list[str]:
    enabled = effective_groups(ecosystem, settings)
    tools = [name for group in GROUPS if group in enabled for name in GROUPS[group]]
    if {"ecosystem", "collaboration"} <= enabled:
        tools.append("ecosystem_plan_status")
    if enabled & {"operations", "tasks"}:
        tools.append("pending")
    return tools
