"""JSON command-line interface; effects and state changes live in the application."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

from aag.application.service import (
    HOST_TARGETS,
    Ecosystem,
    GovernanceService,
    audit_skills,
    bind_legacy_state,
    curate_skill,
    diagnostics,
    doctor,
    import_seeds,
    import_skill,
    inconclusive_review,
    initialize_project,
    inspect_task,
    observation_sink,
    review_tests,
    skill_library,
    verify_skill_bundle,
    workspace_root,
)
from aag.contracts.capabilities import PLAN_STATUS_VIEWS
from aag.contracts.distribution import VERSION, identity, provenance
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.interfaces import documents, hosts, installation, modules, onboarding, parallel, work_items
from aag.interfaces.observations import Observation
from aag.interfaces.presentation import human


def _positive_revision(value: str) -> int:
    try:
        revision = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("revision must be a positive integer") from exc
    if revision < 1:
        raise argparse.ArgumentTypeError("revision must be a positive integer")
    return revision


def _output(parser, *, compact=False):
    parser.add_argument("--format", choices=("json", "human", "table"), default="json")
    if compact:
        parser.add_argument("--view", choices=("full", "compact"), default="full")
    return parser


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aag", description="Agnostic Agent Governance")
    parser.add_argument("--version", action="version", version=json.dumps({"version": VERSION}))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--workspace", type=Path)
    mode.add_argument("--ecosystem", help="Select a registered ecosystem instead of a single workspace")
    parser.add_argument("--project", help="Qualified reference from projects (ecosystem mode only)")
    parser.add_argument("--runtime-dir", type=Path)
    parser.add_argument("--config", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    if os.environ.get("AAG_LAB") != "off" and importlib.util.find_spec("aag.interfaces.lab"):
        from aag.interfaces.lab import add_commands

        add_commands(commands)
    parallel.add_commands(parser, commands, _output)
    installation.add_commands(commands)
    onboarding.add_commands(commands, HOST_TARGETS)
    modules.add_commands(commands, HOST_TARGETS)
    work_items.add_commands(commands)
    delegation = commands.add_parser("delegation", help="Share bounded advisory artifacts")
    actions = delegation.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify", "read", "consolidate", "record"):
        child = actions.add_parser(action)
        child.add_argument("artifact", type=Path)
        if action == "read":
            child.add_argument("detail", metavar="skill/ID|decision/INDEX|record/ID")
        if action == "consolidate":
            child.add_argument("reports", nargs="+", type=Path)
        if action == "record":
            child.add_argument("report", type=Path)
    distribution = commands.add_parser("distribution", help="Show local build and installation evidence")
    distribution.add_argument("--manager", choices=("uv", "pipx", "pip"),
                              help="Operator declaration for guidance only")
    documents.add_commands(commands)
    hosts.add_commands(commands)
    _output(commands.add_parser("projects", help="List registered projects and qualified references"))
    project = commands.add_parser("project").add_subparsers(dest="action", required=True)
    _output(project.add_parser("resolve")).add_argument("--path", required=True)
    _output(commands.add_parser("pending")).add_argument("--limit", type=int, default=10)
    tests = _output(commands.add_parser("self-test"))
    tests.add_argument("--offline", action="store_true", required=True)
    support = commands.add_parser("diagnostics").add_subparsers(dest="action", required=True)
    _output(support.add_parser("summary"))
    _output(support.add_parser("export")).add_argument("--output", type=Path, required=True)
    shared = commands.add_parser("ecosystem-plan", help="Inspect a host-owned composition of local plans")
    shared.add_subparsers(dest="action", required=True).add_parser("status").add_argument(
        "--file", type=Path, required=True,
    )
    init = commands.add_parser("init", help="Initialize project metadata without overwriting it")
    init.add_argument("--project-id")
    commands.add_parser("bind-legacy-state", help="Operator only: confirm --workspace owns the v1-v3 state")
    diagnostic = commands.add_parser("doctor", help="Inspect effective runtime paths and capabilities")
    diagnostic.add_argument("--probe", action="store_true", help="Probe runtime paths with temporary files")
    _output(diagnostic)
    diagnostic.add_argument("--host", choices=HOST_TARGETS)
    diagnostic.add_argument("--host-version", default="unknown")
    diagnostic.add_argument("--bundle", type=Path)
    diagnostic.add_argument("--executable", type=Path)
    diagnostic.add_argument("--skill", action="append", metavar="ID@DIGEST")
    diagnostic.add_argument("--mcp", action="store_true")
    contract = commands.add_parser("validate", help="Validate a public JSON contract")
    contract.add_argument("--kind", required=True)
    contract.add_argument("--file", type=Path, required=True)
    for name in ("evaluate", "prepare", "risk"):
        item = commands.add_parser(name)
        item.add_argument("--file", type=Path, required=True)
    review = commands.add_parser("review-tests", help="Compare two bounded test snapshots without execution")
    review.add_argument("--base", type=Path, required=True)
    review.add_argument("--candidate", type=Path, required=True)
    approval = commands.add_parser("approve", help="Operator only: approve the exact request digest")
    approval.add_argument("run_id")
    approval.add_argument("--digest", required=True)
    for name in ("execute", "status", "reconcile"):
        item = commands.add_parser(name)
        item.add_argument("run_id")
        if name == "status":
            _output(item, compact=True)
    consultation = commands.add_parser("consultation", help="Prepare or inspect governed external knowledge")
    consultation_commands = consultation.add_subparsers(dest="consultation_action", required=True)
    consultation_prepare = consultation_commands.add_parser("prepare", help="Prepare a bounded query for approval")
    consultation_prepare.add_argument("--file", type=Path, required=True)
    for name in ("status", "execute", "reconcile"):
        item = consultation_commands.add_parser(name)
        item.add_argument("run_id")
        if name == "status":
            _output(item, compact=True)
    consultation_verify = consultation_commands.add_parser(
        "verify", help="Verify proposed citation coordinates against an observed consultation",
    )
    consultation_verify.add_argument("run_id")
    consultation_verify.add_argument("--file", type=Path, required=True)
    resolution = commands.add_parser("resolve", help="Operator only: record a reviewed recovery")
    resolution.add_argument("run_id")
    resolution.add_argument("--digest", required=True)
    resolution.add_argument("--outcome", choices=("succeeded", "failed"), required=True)
    resolution.add_argument("--note", required=True)
    task = commands.add_parser("task", help="Prepare and run a bounded-change task")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    task_prepare = task_commands.add_parser("prepare", help="Freeze an explicit task proposal")
    task_prepare.add_argument("--file", type=Path, required=True)
    for name in ("approve", "decide", "status", "inspect", "execute", "reconcile"):
        item = task_commands.add_parser(name)
        item.add_argument("task_id")
        item.add_argument("--revision", type=_positive_revision, required=True)
        if name in {"status", "inspect"}:
            _output(item, compact=name == "status")
        if name == "approve":
            item.description = "Operator only: approve the exact task proposal digest"
            item.add_argument("--digest", required=True)
        if name == "decide":
            item.description = "Operator only: review and decide in a private terminal without executing"
    for name in ("next", "explain"):
        item = _output(commands.add_parser(name, help="Explain task eligibility and safe next actions"))
        item.add_argument("plan_id")
        item.add_argument("--plan-revision", "--revision", type=_positive_revision)
        item.add_argument("--task-id")
    plan = commands.add_parser("plan", help="Share plans and evidence without authorizing effects")
    actions = plan.add_subparsers(dest="plan_action", required=True)
    for name in ("register", "record"):
        actions.add_parser(name).add_argument("--file", type=Path, required=True)
    listing = _output(actions.add_parser("list"))
    listing.add_argument("--limit", type=int, default=10)
    listing.add_argument("--query", default="")
    listing.add_argument("--after")
    status = _output(actions.add_parser("status"))
    status.add_argument("--view", choices=PLAN_STATUS_VIEWS, default="full")
    status.add_argument("--handoff", type=Path, help="Revalidate a saved handoff reference")
    status.add_argument("--document-ref", type=Path, action="append",
                        help="Include an accepted document reference in the handoff")
    status.add_argument("plan_id")
    status.add_argument("--plan-revision", type=_positive_revision)
    status.add_argument("--task-id")
    status.add_argument("--record-id")
    status.add_argument("--export", choices=("json", "markdown"))
    _skill_commands(commands.add_parser("skills", help="Manage optional operator guidance"))
    server = commands.add_parser("mcp", help="Serve the optional MCP stdio transport")
    server.add_argument("--window", help="Bind this process to a configured workspace window")
    server.add_argument("--skill-scope", choices=("user", "project"), help="Use projected skill names")
    return parser


def _skill_commands(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="skill_action", required=True)
    acquire = actions.add_parser("import")
    acquire.add_argument("--source", choices=("filesystem", "github", "seed"), required=True)
    acquire.add_argument("--id", dest="skill_id")
    acquire.add_argument("--all", action="store_true", help="All six packaged candidates only")
    acquire.add_argument("--repository")
    acquire.add_argument("--ref")
    acquire.add_argument("--path")
    listing = actions.add_parser("list")
    listing.add_argument("--id", dest="skill_id")
    listing.add_argument("--offset", type=int, default=0)
    inspect, curate, approve, revoke = [
        actions.add_parser(name) for name in ("inspect", "curate", "approve", "revoke")
    ]
    for command in (inspect, curate, approve, revoke):
        command.add_argument("skill_id")
        command.add_argument("--digest", required=True)
    inspect.add_argument("--compare", metavar="PREVIOUS_DIGEST")
    curate.add_argument("--review", type=Path, required=True)
    curate.add_argument("--license", required=True)
    curate.add_argument("--attribution", required=True)
    curate.add_argument("--adapted", type=Path)
    approve.add_argument("--reviewed", action="store_true", help="Confirm review of all final bytes")
    approve.add_argument("--accept-risks", action="store_true", help="Accept recorded residual risks")
    revoke.add_argument("--reason", required=True)
    verify = actions.add_parser("verify-bundle")
    verify.add_argument("--host", choices=HOST_TARGETS)
    verify.add_argument("--bundle", required=True, type=Path)
    verify.add_argument("--skill", action="append", required=True, metavar="ID@DIGEST")
    audit = actions.add_parser("audit", help="Inspect local versions and optionally an inventoried installation")
    audit.add_argument("--host", choices=HOST_TARGETS)
    audit.add_argument("--destination", type=Path)
    audit.add_argument("--base", metavar="INVENTORY_DIGEST")
    audit.add_argument("--no-catalog", action="store_true", help="Check installed files without opening the library")


def _skills(args: argparse.Namespace, eco: Ecosystem | None) -> dict:
    if args.skill_action == "audit":
        return audit_skills(args.workspace, args.runtime_dir, args.config, ecosystem=eco, host=args.host,
                            destination=args.destination, base=args.base, no_catalog=args.no_catalog)
    library = skill_library(args.runtime_dir, args.config, args.workspace,
                            paths=eco.registry.paths if eco else None)
    action = args.skill_action
    if action == "import":
        if args.source == "seed":
            if (bool(args.skill_id) == args.all
                    or any(x is not None for x in (args.path, args.repository, args.ref))):
                raise GovernanceError("invalid_skill_seed", "Select --id or --all without a location")
            return import_seeds(library, args.skill_id)
        if args.all or not args.skill_id or not args.path:
            raise GovernanceError("invalid_skill_source", "Supply --id and --path for one source")
        return import_skill(library, args.skill_id, args.source, args.path, args.repository, args.ref)
    if action == "list":
        return library.list_versions(args.skill_id, args.offset)
    if action == "verify-bundle":
        return verify_skill_bundle(library, args.bundle, args.skill, args.host)
    if action == "inspect":
        return library.inspect(args.skill_id, args.digest, args.compare)
    if action == "curate":
        return curate_skill(library, args.skill_id, args.digest, args.review, args.license,
                            args.attribution, args.adapted)
    if action == "approve":
        return library.approve(args.skill_id, args.digest, reviewed=args.reviewed,
                               accept_risks=args.accept_risks)
    return library.revoke(args.skill_id, args.digest, args.reason)


def _load(path: Path) -> dict:
    if path.stat().st_size > 4_194_304:
        raise GovernanceError("request_too_large", "JSON input exceeds 4 MiB")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise GovernanceError("invalid_json", str(exc)) from exc
    if not isinstance(value, dict):
        raise GovernanceError("invalid_contract", "JSON input must be an object")
    return value


def _dispatch(args: argparse.Namespace) -> dict | None:
    if args.command == "onboard" and (args.work_context is None or args.action != "rollback"):
        return onboarding.dispatch(args)
    if args.work_context is not None:
        from aag.contracts.validation import validate as validate_context

        if args.project or args.command not in {
            "modules", "onboard", "delegation", "plan", "next", "explain", "pending", "task",
            "consultation", "evaluate", "risk", "work-item",
            "prepare", "approve", "execute", "reconcile", "resolve", "status",
        }:
            raise GovernanceError("ambiguous_workspace", "Use one work context for a project command")
        context = _load(args.work_context)
        validate_context("work_context" if "work_id" in context else "workspace_context", context)
        eco = Ecosystem(args.ecosystem, args.runtime_dir, args.config) if args.ecosystem else None
        instance = parallel.runtime(args, context["window"], eco)
        service = instance.route(context)
        if args.command == "onboard":
            return onboarding.dispatch(args, service=service)
        if args.command == "modules" and args.workspace and workspace_root(args.workspace) != service.workspace:
            raise GovernanceError("ambiguous_workspace", "Select the exact project of this work context")
        return _project_command(args, service)
    if args.ecosystem is None and (args.project is not None or args.command in {"projects", "project", "ecosystem-plan"}):
        raise GovernanceError("ecosystem_required", "Select --ecosystem explicitly")
    if args.project is not None and args.command in {
        "validate", "doctor", "projects", "ecosystem-plan", "render", "host", "mcp", "skills", "project",
        "diagnostics", "setup", "upgrade", "rollback", "uninstall", "self-test", "distribution",
    }:
        raise GovernanceError("unexpected_project", "This command does not select a project")
    if args.command in {"setup", "upgrade", "rollback", "uninstall"}:
        return installation.dispatch(args)
    if args.command == "distribution":
        if args.workspace or args.ecosystem or args.project:
            raise GovernanceError("invalid_selection", "Distribution identity is machine-local")
        return {**identity(), **provenance(), "source_authenticated": False,
                "installation": installation.installation_origin(declared=args.manager)}
    if args.command == "self-test":
        from aag.interfaces.self_test import self_test

        return self_test()
    if args.command == "review-tests":
        if args.project is not None or args.ecosystem is not None:
            raise GovernanceError("unexpected_project", "Pass only explicit snapshots for review")
        try:
            return review_tests(_load(args.base), _load(args.candidate))
        except (OSError, GovernanceError) as exc:
            return inconclusive_review(getattr(exc, "code", "snapshot_unreadable"))
    if args.command == "validate":
        validate(args.kind, _load(args.file))
        return {"status": "valid", "kind": args.kind}
    if args.command == "bind-legacy-state":
        if args.workspace is None:
            raise GovernanceError("workspace_required", "Explicitly select the original --workspace")
        return bind_legacy_state(args.workspace, args.runtime_dir, args.config)
    eco = Ecosystem(args.ecosystem, args.runtime_dir, args.config) if args.ecosystem is not None else None
    if args.command in {"workspace", "work", "worktree"}:
        return parallel.dispatch(args, eco, _load)
    if args.command == "doctor":
        report = doctor(args.runtime_dir, args.config, probe=args.probe, workspace=args.workspace,
                        ecosystem=eco, host=args.host, host_version=args.host_version, bundle=args.bundle,
                        executable=args.executable, skills=args.skill, mcp=args.mcp)
        if args.mcp and args.probe and report["status"] != "failed":
            from aag.interfaces.mcp import probe_transport

            probe_transport(report)
        return report
    if args.command == "diagnostics":
        return diagnostics(args.runtime_dir, args.config, args.workspace, eco, getattr(args, "output", None))
    if args.command in {"render", "host"}:
        return hosts.dispatch(args, eco)
    if args.command == "skills":
        return _skills(args, eco)
    if eco is not None:
        if args.command == "projects":
            return eco.projects()
        if args.command == "ecosystem-plan":
            return eco.plan_status(_load(args.file))
        if args.command == "project":
            return eco.project_resolve(args.path)
        if args.command == "mcp":
            from aag.interfaces.mcp import serve

            serve(ecosystem=eco, window=args.window, skill_scope=args.skill_scope)
            return None
        if args.project is None:
            raise GovernanceError("project_required", "Use --project with a reference from projects")
        if args.command == "init":
            result = initialize_project(eco.resolve(args.project), args.project_id)
        else:
            result = _project_command(args, eco.service(args.project))
        return eco.envelope(args.project, result)
    workspace = args.workspace or Path.cwd()
    if args.command == "init":
        return initialize_project(workspace, args.project_id)
    if args.command == "mcp":
        from aag.interfaces.mcp import serve

        if args.window is not None and args.workspace is None:
            raise GovernanceError("workspace_required", "Bind a window with --workspace or --ecosystem")
        serve(workspace_root(workspace), runtime_dir=args.runtime_dir, config_file=args.config,
              window=args.window, skill_scope=args.skill_scope)
        return None
    service = GovernanceService(workspace, runtime_dir=args.runtime_dir, config_file=args.config)
    result = _project_command(args, service)
    if args.command in documents.KINDS and getattr(args, "representation", "") == "markdown":
        print(result["markdown"])
        return None
    if args.command == "plan" and args.plan_action == "status" and args.export == "markdown":
        print(result["markdown"])
        return None
    return result


def _project_command(args: argparse.Namespace, service: GovernanceService) -> dict:
    if args.command == "work-item":
        return work_items.dispatch(args, service, _load)
    if args.command == "modules":
        return modules.dispatch(args, service)
    if args.command == "delegation":
        delegate = service.delegation()
        artifact = _load(args.artifact)
        if args.action == "prepare":
            return delegate.prepare(artifact)
        if args.action == "verify":
            return delegate.verify(artifact)
        if args.action == "read":
            return delegate.read(artifact, args.detail)
        if args.action == "consolidate":
            return delegate.consolidate(artifact, [_load(p) for p in args.reports])
        return delegate.submit(artifact, _load(args.report))
    if args.command in {"next", "explain"}:
        return service.plan_status(args.plan_id, args.plan_revision, args.task_id, view="guidance")
    if args.command in documents.KINDS:
        return documents.dispatch(args, service, _load)
    if args.command == "pending":
        return service.pending(args.limit)
    if args.command == "plan":
        if args.plan_action == "list":
            return service.plan_list(args.query, args.limit, args.after)
        if args.plan_action == "register":
            return service.register_plan(_load(args.file))
        if args.plan_action == "record":
            return service.record_plan(_load(args.file))
        handoff = _load(args.handoff) if args.handoff else None
        if handoff and set(handoff) == {"ecosystem_id", "project_ref", "result"}:
            if args.ecosystem != handoff["ecosystem_id"] or args.project != handoff["project_ref"]:
                raise GovernanceError("handoff_project_mismatch", "Select the original project reference")
            handoff = handoff["result"]
            if not isinstance(handoff, dict):
                raise GovernanceError("invalid_contract", "Expected a handoff reference")
        if args.document_ref and len(args.document_ref) > 8:
            raise GovernanceError("invalid_plan_selection", "Use at most eight document references")
        return service.plan_status(
            args.plan_id, args.plan_revision, args.task_id, args.record_id, args.export, view=args.view,
            handoff=handoff, document_refs=[_load(path) for path in args.document_ref] if args.document_ref else None,
        )
    if args.command == "consultation":
        if args.consultation_action == "prepare":
            return service.prepare_consultation(_load(args.file))
        if args.consultation_action == "verify":
            return service.verify_consultation_citations(args.run_id, _load(args.file))
        if args.consultation_action == "status" and args.view == "compact":
            return service.consultation_status(args.run_id, view=args.view)
        handler = {
            "status": service.consultation_status,
            "execute": service.execute_consultation,
            "reconcile": service.reconcile_consultation,
        }[args.consultation_action]
        return handler(args.run_id)
    if args.command == "task":
        if args.task_command == "prepare":
            return service.prepare_task(_load(args.file))
        if args.task_command == "approve":
            return service.approve_task(args.task_id, args.revision, args.digest)
        if args.task_command == "decide":
            from aag.interfaces.task_decision import decide

            return decide(service, args.task_id, args.revision)
        if args.task_command == "inspect":
            return inspect_task(service, args.task_id, args.revision)
        if args.task_command == "status" and args.view == "compact":
            return service.task_status(args.task_id, args.revision, view=args.view)
        action = {"status": service.task_status, "execute": service.execute_task,
                  "reconcile": service.reconcile_task}[args.task_command]
        return action(args.task_id, args.revision)
    if args.command == "evaluate":
        return service.evaluate_request(_load(args.file))
    if args.command == "risk":
        return service.request_risk(_load(args.file))
    if args.command == "prepare":
        return service.prepare(_load(args.file))
    if args.command == "approve":
        return work_items.decision_receipt(service.approve(args.run_id, args.digest))
    if args.command == "resolve":
        return work_items.decision_receipt(
            service.resolve(args.run_id, args.digest, args.outcome, args.note))
    if args.command == "status" and args.view == "compact":
        return service.status(args.run_id, view=args.view)
    return getattr(service, args.command)(args.run_id)


def parse_command(argv):
    return _parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Machine-readable output uses UTF-8 even when Windows' console locale differs.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_command(argv)
    if args.command == "lab":
        from aag.interfaces.lab import run_lab

        return run_lab(args)
    mode = getattr(args, "format", "json")
    action = next((getattr(args, field) for field in ("action", "task_command", "consultation_action",
                                                       "skill_action", "plan_action", "host_action") if hasattr(args, field)), "")
    trace = Observation("cli", ".".join(filter(None, (args.command, action))))
    if args.command not in {"doctor", "self-test", "diagnostics", "setup", "upgrade", "rollback", "uninstall", "onboard",
                            "distribution", "mcp", "validate", "review-tests", "init", "bind-legacy-state", "workspace"}:
        if getattr(args, "host_action", None) != "diff" and getattr(args, "skill_action", None) != "audit":
            trace.sink = observation_sink(args.runtime_dir, args.config, args.workspace, args.ecosystem)
    try:
        result = _dispatch(args)
        trace.finish(result)
        if result is not None:
            print(json.dumps(result, ensure_ascii=args.command in {"skills", "modules"}, sort_keys=True, allow_nan=False)
                  if mode == "json" else human(result, mode == "table"))
            if args.project is not None:
                result = result["result"]
            if result.get("status") in {
                "failed", "needs_reconciliation", "stale", "incomplete", "superseded",
            } or result.get("conflicts") or (args.command == "ecosystem-plan" and result["partial"]):
                return 1
            if args.command == "review-tests" and result.get("status") == "inconclusive":
                return 1
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        error = {"error": trace.error(exc)}
        print(json.dumps(error) if mode == "json" else human(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
