"""Stable actions for reported onboarding problems. No prompt grants permission."""

_ACTIONS = {
    "tasks_missing": "Review the tasks capability in the proposed profile. Execution needs separate approval.",
    "focal_check_missing": "Select --check NAME from the anchor's .aag/project.yaml or have the owner "
                           "configure it. Do not infer a command or run it during setup.",
    "client_catalog_mismatch": "Check the active profile and tool filter. Reconnect this server once and "
                               "verify a read in a new chat. Never replay effects.",
    "worktree_dir_missing": "Keep query-only access or authorize an external writable parallel.worktree_dir "
                            "in the operator TOML. Restart the server and verify again before editing.",
    "worktree_dir_invalid": "Check parallel.worktree_dir, permissions and checkout boundaries. Preserve "
                            "the configured value until the operator authorizes a change.",
    "git_unavailable": "Check Git on the host PATH before preparing worktrees. Queries do not require a tree.",
    "shell_path_differs": "Use the approved absolute launcher and compare the IDE process environment.",
    "executable_mismatch": "Launch onboard from that installation and check distribution first.",
    "executable_missing": "Locate a trusted installed executable or follow the approved installation guide.",
    "runtime_unwritable": "Select a private writable runtime outside checkouts. Check operator permissions.",
    "configuration_missing": "Review creation of the operator TOML. Confirm runtime and capabilities.",
    "mcp_extra_missing": "Confirm the MCP extra in the approved installation before testing stdio.",
    "mcp_capabilities_missing": "Review the proposed operator capabilities. parallel exposes three tools.",
    "mcp_restart_required": "After applying, restart the MCP process in the selected client.",
    "mcp_surface_required": "Confirm the active MCP surface in the editor before choosing a file. "
                            "Repeat with --mcp-surface.",
    "mcp_editor_required": "Confirm the AAG entry in the official editor and repeat with the same --mcp-file. "
                           "This does not establish connection status.",
    "roots_coverage_unknown": "Review the exact selection. For a confirmed complete list repeat --root "
                              "including the anchor, without --source roots. --allow grants inspection only.",
    "worktree_destination_blocked": "Choose an external writable directory or omit --worktree-dir for queries.",
    "mcp_probe_timeout": "Check client startup time and availability of the registered project paths.",
    "mcp_probe_failed": "Check doctor --mcp --probe, the absolute executable and the selected window.",
    "mcp_scope_conflict": "Resolve competing project and personal MCP entries in the official editor.",
    "mcp_invalid_arguments": "Use an absolute command and a list of strings. Remove null arguments.",
    "window_missing": "Review setup of this window for the selected anchor before admission.",
    "project_suspended": "Restore original project and database bindings. Inspect workspace status.",
    "module_recovery_required": "Inspect modules doctor for the original run_id and scope. "
                                "Reconcile its files with the indicated rollback before retrying.",
    "inventory_incomplete": "Confirm each alias and path, then select all reviewed roots explicitly.",
    "skill_location_confirmation_required": "Enable the selected skills directory in the client.",
    "additional_instruction_source": "Check active instruction sources for conflicting guidance.",
    "instructions_destination_required": "Compare Global with the legacy default. Confirm one absolute "
                                         "--instructions-file or cancel. Existing files do not prove loading.",
    "instructions_destination_differs": "Check the confirmed Global file against the legacy default. "
                                        "Only the selected file is targeted. Client loading is unverified.",
    "instructions_unreadable": "Check read access to the selected instructions file before continuing.",
}


def selection_summary(report, active, anchor_windows, bound):
    """Coverage concerns the declared selection, never completeness of the IDE."""
    rows = report["projects"]
    recognized = [row for row in rows if row["status"] != "pending"]
    complete = (report["source"] in {"inventory", "code-workspace"} and not report["issues"]
                and len(rows) == len(recognized))
    return {
        "anchor_windows": anchor_windows, "window_bound": bound,
        "selected": len(rows), "recognized": len(recognized), "pending": len(rows) - len(recognized),
        "to_admit": sum(row["path"] not in active for row in recognized),
        "coverage": "complete" if complete else "unknown",
    }


def remediation(codes):
    actions = {}
    for code in sorted(set(codes)):
        if code in _ACTIONS:
            actions[code] = _ACTIONS[code]
        elif code.endswith(("_missing", "_update")):
            actions[code] = "Review the exact target and digest before applying the proposed change."
        elif code.startswith(("skill", "reference")):
            actions[code] = "Check the skill origin and local edits. Resolve collisions without overwriting."
        elif code.startswith(("mcp", "instructions", "existing_aag")):
            actions[code] = "Inspect existing entries in the official host editor. Merge only the reviewed section."
        else:
            actions[code] = "Review discovery coverage and select an explicit bounded inventory."
    return actions
