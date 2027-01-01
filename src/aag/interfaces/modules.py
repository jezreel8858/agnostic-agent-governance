"""Local operator controls. MCP only receives the separate reading capability."""

from pathlib import Path

from aag.domain.errors import GovernanceError


def jira_selection(parser):
    parser.add_argument("--jira-mode", choices=("off", "read", "draft", "publish"),
                        help="Restrict the operator's private configuration. Never grants an approval.")
    parser.add_argument("--jira-agent", action="append", choices=("reader", "publisher"),
                        help="Repeat with --jira-mode to select optional advisory specialists.")


def add_commands(commands, hosts):
    parser = commands.add_parser("modules", help="Preview or change optional guidance")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "doctor", "inspect", "enable", "disable", "import", "update", "approve",
                 "revoke", "remove", "rollback"):
        child = actions.add_parser(name)
        reading = name in {"list", "doctor", "inspect"}
        child.add_argument("--scope", choices=("user", "project"), required=not reading)
        if not reading:
            child.add_argument("--confirm", metavar="PLAN_DIGEST", help="Apply this exact local preview")
        if name == "inspect":
            child.add_argument("resource")
            child.add_argument("--param", action="append", metavar="KEY=VALUE")
        if name in {"enable", "disable"}:
            child.add_argument("selectors", nargs="*" if name == "enable" else "+")
        if name == "enable":
            jira_selection(child)
            child.add_argument("--module-profile", dest="profile",
                               choices=("essential", "development", "specialists", "engineering", "custom"))
            child.add_argument("--replace", metavar="MODULE/RESOURCE")
            child.add_argument("--host", choices=hosts, action="append")
            child.add_argument("--mcp-run", help="Applied Copilot project run for JetBrains or VS Code Global")
            child.add_argument("--portable", action="store_true", help="Withdraw managed native agents")
        if name in {"import", "update"}:
            child.add_argument("--source", type=Path, required=True)
        if name in {"approve", "revoke", "remove"}:
            child.add_argument("module")
        if name == "approve":
            child.add_argument("--digest", required=True)
        if name == "rollback":
            child.add_argument("--run-id", required=True)


def dispatch(args, service):
    library = service.modules(args.scope)
    if args.action in {"list", "doctor"}:
        return library.read(doctor=args.action == "doctor")
    if args.action == "inspect":
        values = {}
        for entry in args.param or ():
            key, sep, value = entry.partition("=")
            if not sep or key in values:
                raise GovernanceError("module_parameters", "Use distinct name=value pairs")
            values[key] = value
        return library.read(args.resource, values or None)
    options = {k: v for k, v in vars(args).items()
               if k in {"confirm", "run_id", "profile", "selectors", "replace", "host", "mcp_run",
                        "source", "module", "digest", "jira_mode", "jira_agent"}}
    if getattr(args, "portable", False):
        if args.host or args.mcp_run:
            raise GovernanceError("module_scope", "Choose portable or explicit hosts")
        options["host"] = []
    return library.change(args.action, **options)
