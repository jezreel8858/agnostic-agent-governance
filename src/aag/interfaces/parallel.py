"""CLI arguments for the optional shared work index."""

from pathlib import Path
from uuid import uuid4

from aag.application.service import parallel_runtime
from aag.domain.errors import GovernanceError

_WORK = {
    "create": "?request_id ?reference",
    "list": "?reference ?limit ?after",
    "join": "work_id ?request_id role ?correlation",
    "readiness": "project_ref",
    "status": "work_id ?session_ref ?project_ref",
    "sessions": "work_id",
    "pause": "work_id", "resume": "work_id", "close": "work_id",
    "link": "work_id project_ref ?worktree_ref ?plan_id ?revision ?task_id ?proposal_revision "
            "?resources ?dependencies",
    "integration": "work_id ?compare",
    "import": "work_id project_ref worktree_ref plan_id revision ?remap",
    "handoff": "work_id project_ref worktree_ref plan_id ?revision ?task_id ?previous ?document_refs",
}
for _action in ("claim", "renew", "transfer", "recover", "release"):
    _WORK[_action] = "work_id project_ref worktree_ref session_ref generation"
_WORK["claim"] += " ?task_id ?plan_id ?revision ?expected_version"
_WORK["transfer"] += " to_session"
_FILES = {"previous", "remap", "document_refs"}


def add_commands(parser, commands, output):
    parser.add_argument("--work-context", type=Path, help="Exact work_context v1 file for a local operation")
    workspace = commands.add_parser("workspace").add_subparsers(dest="action", required=True)
    work = commands.add_parser("work").add_subparsers(dest="action", required=True)
    tree = commands.add_parser("worktree").add_subparsers(dest="action", required=True)

    def command(group, action):
        child = output(group.add_parser(action))
        child.add_argument("--window", default="default")
        return child

    setup = command(workspace, "setup")
    setup.add_argument("--anchor", type=Path)
    setup.add_argument("--descriptor", type=Path)
    setup.add_argument("--dry-run", action="store_true")
    sync = command(workspace, "sync")
    sync.add_argument("--source", choices=("registry", "inventory", "code-workspace", "jetbrains", "roots"))
    sync.add_argument("--root", action="append", type=Path,
                      help="Repeat for each absolute folder reviewed with --source roots (partial)")
    sync.add_argument("--inventory", type=Path)
    sync.add_argument("--dry-run", action="store_true")
    decision = sync.add_mutually_exclusive_group()
    decision.add_argument("--admit", metavar="DIGEST")
    decision.add_argument("--confirm", metavar="DIGEST", help="Confirm a preview without new admissions")
    command(workspace, "status")
    for action in ("create", "adopt", "revalidate"):
        child = command(tree, action)
        child.add_argument("work_id")
        child.add_argument("--project-ref", required=True)
        if action == "create":
            child.add_argument("--branch", required=True)
        elif action == "adopt":
            child.add_argument("--path", required=True, type=Path)
            child.add_argument("--allow-dirty", action="store_true")
        else:
            child.add_argument("--worktree-ref", required=True)
    for action, names in _WORK.items():
        child = command(work, action)
        if action == "status":
            child.add_argument("--context-only", action="store_true",
                               help="Emit the selected target context for --work-context")
        for name in names.split():
            if name == "work_id":
                child.add_argument(name)
                continue
            key = name.lstrip("?")
            opts = {"required": key == name}
            if key in {"revision", "limit", "generation", "expected_version", "proposal_revision"}:
                opts["type"] = int
            if key in _FILES:
                opts["type"] = Path
            if key in {"resources", "dependencies", "compare", "document_refs"}:
                opts["action"] = "append"
            child.add_argument("--" + key.replace("_", "-"), **opts)


def runtime(args, window, ecosystem):
    return parallel_runtime(window, args.runtime_dir, args.config, ecosystem=ecosystem,
                            workspace=args.workspace)


def dispatch(args, ecosystem, load):
    if args.project or args.work_context:
        raise GovernanceError("ambiguous_workspace", "Select the work project explicitly")
    service = runtime(args, args.window, ecosystem)
    if args.command == "workspace":
        windows = service.windows
        if args.action == "setup":
            if ecosystem and not args.anchor:
                raise GovernanceError("anchor_required", "Supply the primary directory with --anchor")
            anchor = args.anchor or args.workspace or Path.cwd()
            return windows.setup(anchor, descriptor=args.descriptor, dry_run=args.dry_run)
        if args.action == "sync":
            return windows.sync(source=args.source, inventory=args.inventory, folders=args.root,
                                dry_run=args.dry_run, admit=args.admit, confirm=args.confirm)
        return windows.inventory(windows.selected())
    if args.command == "worktree":
        options = {k: vars(args)[k] for k in ("branch", "path", "allow_dirty", "worktree_ref")
                   if k in vars(args)}
        return service.worktree(args.action, args.work_id, args.project_ref, **options)
    request = {"schema_version": "1", "window": args.window, "action": args.action}
    for name in _WORK[args.action].split():
        key = name.lstrip("?")
        value = getattr(args, key)
        if value is None:
            if key == "request_id":
                request[key] = uuid4().hex
            continue
        if key == "document_refs":
            value = [load(file) for file in value]
        elif key in _FILES:
            value = load(value)
        request[key] = value
    context_only = getattr(args, "context_only", False)
    if context_only:
        if args.format != "json":
            raise GovernanceError("invalid_format", "Use JSON for --context-only")
        if not args.project_ref or not args.session_ref:
            raise GovernanceError("work_context_required", "Supply --project-ref and --session-ref")
    result = service.request(request)
    if context_only:
        targets = result["targets"]
        if len(targets) != 1 or "context" not in targets[0]:
            raise GovernanceError("work_context_required",
                                  "Check work status with --project-ref and --session-ref first")
        return targets[0]["context"]
    return result
