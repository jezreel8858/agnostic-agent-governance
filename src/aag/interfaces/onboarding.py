"""CLI-only operator decisions. The agent can convey, never grant, authorization."""

from pathlib import Path

from aag.application.service import onboard
from aag.domain.errors import GovernanceError
from aag.interfaces.modules import jira_selection


def add_commands(commands, hosts):
    actions = commands.add_parser("onboard", help="Prepare a governed host").add_subparsers(
        dest="action", required=True)
    for action in ("windows", "inspect", "plan", "apply", "verify", "rollback"):
        child = actions.add_parser(action)
        child.add_argument("--format", choices=("json", "human"), default="json")
        child.add_argument("--host", required=True, choices=hosts)
        child.add_argument("--scope", choices=("user", "project"), default="user")
        child.add_argument("--profile", default="default")
        if action not in {"windows", "rollback"}:
            jira_selection(child)
            child.add_argument("--module-profile", choices=("essential", "development", "specialists",
                                                           "engineering", "custom"))
            child.add_argument("--module", action="append", metavar="MODULE[/RESOURCE]")
        child.add_argument("--window", default="default")
        for name in ("home", "user-home", "anchor", "inventory", "executable",
                     "skills-dir", "instructions-file", "mcp-file"):
            child.add_argument("--" + name, type=Path)
        child.add_argument("--mcp-surface", choices=("copilot-global", "vscode-local"),
                           help="VS Code MCP surface confirmed in the editor. Local edits are assisted.")
        if action in {"plan", "apply"}:
            child.add_argument("--renew-mcp-receipt", action="store_true",
                               help="Renew an unchanged project MCP entry without module or Jira selectors")
        if action not in {"rollback", "windows"}:
            child.add_argument("--intent", choices=("query", "parallel"),
                               help="Preview minimum inventory access or parallel planning and tasks")
            child.add_argument("--check", help="Named project check to inspect for --intent parallel")
            child.add_argument("--worktree-dir", type=Path, metavar="ABS",
                               help="Preview a private parallel.worktree_dir without creating worktrees")
        child.add_argument("--source", choices=("registry", "inventory", "code-workspace", "jetbrains", "roots"))
        child.add_argument("--allow", type=Path, action="append", default=[])
        child.add_argument("--root", type=Path, action="append", default=[],
                           help="Repeat for the complete reviewed selection including the anchor")
        child.add_argument("--alias", action="append", metavar="NAME=PATH", default=[])
        child.add_argument("--skill", action="append", metavar="ID@DIGEST")
        if action == "verify":
            child.add_argument("--probe", action="store_true", help="Test stdio with the invoking installation")
            child.add_argument("--client-tools", help="Comma-separated tools observed for this server in chat")
            child.add_argument("--client-version", help="Observed client and plugin version")
        if action in {"apply", "rollback"}:
            child.add_argument("--authorize", action="store_true", help="Operator decision for these changes")
        if action == "apply":
            child.add_argument("--plan-digest", required=True)
            child.add_argument("--admit", action="store_true", help="Separate operator decision for reviewed inventory")
        if action == "rollback":
            child.add_argument("--run-id", required=True)


def dispatch(args, *, service=None):
    if getattr(args, "check", None) is not None and (not args.check or args.intent != "parallel"):
        raise GovernanceError("invalid_intent", "Specify --intent parallel and a nonempty check name")
    if getattr(args, "intent", None) == "query" and args.worktree_dir:
        raise GovernanceError("invalid_intent", "Omit worktree setup for a query")
    if args.project or (args.work_context and not service) or (args.workspace and args.anchor):
        raise GovernanceError("ambiguous_workspace", "Select a workspace or an ecosystem and anchor")
    if args.ecosystem and not args.anchor and not service:
        raise GovernanceError("anchor_required", "Choose an explicit ecosystem anchor")
    options = dict(vars(args), anchor=args.anchor or args.workspace or Path.cwd())
    if service:
        if args.action != "rollback" or args.scope != "project":
            raise GovernanceError("ambiguous_workspace", "Select project rollback for this work context")
        # An explicit --anchor identifies an ecosystem onboarding. Without it
        # the ecosystem only routes the writer to an adopted standalone project.
        if not args.anchor:
            options.update(anchor=args.workspace or service.workspace, ecosystem=None)
    aliases = {}
    for value in args.alias:
        name, sep, raw = value.partition("=")
        path = Path(raw)
        if not sep or not name or path in aliases:
            raise GovernanceError("workspace_alias_conflict", "Use one NAME=absolute-path per root")
        aliases[path] = name
    options["aliases"] = aliases
    probe = None
    if getattr(args, "probe", False):
        from aag.interfaces.mcp import probe_window

        probe = probe_window
    return onboard(options, probe=probe, service=service)
