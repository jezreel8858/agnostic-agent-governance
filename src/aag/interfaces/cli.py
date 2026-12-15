"""JSON command-line interface; effects and state changes live in the application."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aag.application.service import (
    HOST_TARGETS,
    Ecosystem,
    GovernanceService,
    bind_legacy_state,
    doctor,
    initialize_project,
    render_bundle,
    workspace_root,
)
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError


def _positive_revision(value: str) -> int:
    try:
        revision = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("revision must be a positive integer") from exc
    if revision < 1:
        raise argparse.ArgumentTypeError("revision must be a positive integer")
    return revision


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aag", description="Agnostic Agent Governance")
    parser.add_argument("--version", action="version", version='{"version": "0.1.0"}')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--workspace", type=Path)
    mode.add_argument("--ecosystem", help="Select a registered ecosystem instead of a single workspace")
    parser.add_argument("--project", help="Qualified reference from projects (ecosystem mode only)")
    parser.add_argument("--runtime-dir", type=Path)
    parser.add_argument("--config", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("projects", help="List registered projects and qualified references")
    shared = commands.add_parser("ecosystem-plan", help="Inspect a host-owned composition of local plans")
    shared.add_subparsers(dest="action", required=True).add_parser("status").add_argument(
        "--file", type=Path, required=True,
    )
    init = commands.add_parser("init", help="Initialize project metadata without overwriting it")
    init.add_argument("--project-id")
    commands.add_parser("bind-legacy-state", help="Operator only: confirm --workspace owns the v1-v3 state")
    diagnostic = commands.add_parser("doctor", help="Inspect effective runtime paths and capabilities")
    diagnostic.add_argument("--probe", action="store_true", help="Probe runtime paths with temporary files")
    contract = commands.add_parser("validate", help="Validate a public JSON contract")
    contract.add_argument("--kind", required=True)
    contract.add_argument("--file", type=Path, required=True)
    for name in ("evaluate", "prepare"):
        item = commands.add_parser(name)
        item.add_argument("--file", type=Path, required=True)
    approval = commands.add_parser("approve", help="Operator only: approve the exact request digest")
    approval.add_argument("run_id")
    approval.add_argument("--digest", required=True)
    for name in ("execute", "status", "reconcile"):
        item = commands.add_parser(name)
        item.add_argument("run_id")
    consultation = commands.add_parser("consultation", help="Prepare or inspect governed external knowledge")
    consultation_commands = consultation.add_subparsers(dest="consultation_action", required=True)
    consultation_prepare = consultation_commands.add_parser("prepare", help="Prepare a bounded query for approval")
    consultation_prepare.add_argument("--file", type=Path, required=True)
    for name in ("status", "execute", "reconcile"):
        item = consultation_commands.add_parser(name)
        item.add_argument("run_id")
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
    for name in ("approve", "status", "execute", "reconcile"):
        item = task_commands.add_parser(name)
        item.add_argument("task_id")
        item.add_argument("--revision", type=_positive_revision, required=True)
        if name == "approve":
            item.description = "Operator only: approve the exact task proposal digest"
            item.add_argument("--digest", required=True)
    plan = commands.add_parser("plan", help="Share plans and evidence without authorizing effects")
    actions = plan.add_subparsers(dest="plan_action", required=True)
    for name in ("register", "record"):
        actions.add_parser(name).add_argument("--file", type=Path, required=True)
    status = actions.add_parser("status")
    status.add_argument("plan_id")
    status.add_argument("--plan-revision", type=_positive_revision)
    status.add_argument("--task-id")
    status.add_argument("--record-id")
    status.add_argument("--export", choices=("json", "markdown"))
    projection = commands.add_parser("render", help="Generate a reviewable host bundle")
    projection.add_argument("--host", required=True,
                            choices=HOST_TARGETS)
    projection.add_argument("--output", type=Path, required=True)
    projection.add_argument("--host-version", default="unknown")
    commands.add_parser("mcp", help="Serve the optional MCP stdio transport")
    return parser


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
    if args.ecosystem is None and (args.project is not None or args.command in {"projects", "ecosystem-plan"}):
        raise GovernanceError("ecosystem_required", "Select --ecosystem explicitly")
    if args.project is not None and args.command in {
        "validate", "doctor", "projects", "ecosystem-plan", "render", "mcp",
    }:
        raise GovernanceError("unexpected_project", "This command does not select a project")
    if args.command == "validate":
        validate(args.kind, _load(args.file))
        return {"status": "valid", "kind": args.kind}
    if args.command == "bind-legacy-state":
        if args.workspace is None:
            raise GovernanceError("workspace_required", "Explicitly select the original --workspace")
        return bind_legacy_state(args.workspace, args.runtime_dir, args.config)
    eco = Ecosystem(args.ecosystem, args.runtime_dir, args.config) if args.ecosystem is not None else None
    if eco is not None:
        if args.command == "projects":
            return eco.projects()
        if args.command == "ecosystem-plan":
            return eco.plan_status(_load(args.file))
        if args.command == "render":
            return eco.render(args.host, args.output, args.host_version)
        if args.command == "mcp":
            from aag.interfaces.mcp import serve

            serve(ecosystem=eco)
            return None
        if args.command != "doctor":
            if args.project is None:
                raise GovernanceError("project_required", "Use --project with a reference from projects")
            if args.command == "init":
                result = initialize_project(eco.resolve(args.project), args.project_id)
            else:
                result = _project_command(args, eco.service(args.project))
            return eco.envelope(args.project, result)
    if args.command == "doctor":
        return doctor(args.runtime_dir, args.config, probe=args.probe)
    workspace = args.workspace or Path.cwd()
    if args.command == "init":
        return initialize_project(workspace, args.project_id)
    if args.command == "render":
        return render_bundle(workspace, args.host, args.output, host_version=args.host_version,
                             runtime_dir=args.runtime_dir, config_file=args.config)
    if args.command == "mcp":
        from aag.interfaces.mcp import serve

        serve(workspace_root(workspace), runtime_dir=args.runtime_dir, config_file=args.config)
        return None
    service = GovernanceService(workspace, runtime_dir=args.runtime_dir, config_file=args.config)
    result = _project_command(args, service)
    if args.command == "plan" and args.plan_action == "status" and args.export == "markdown":
        print(result["markdown"])
        return None
    return result


def _project_command(args: argparse.Namespace, service: GovernanceService) -> dict:
    if args.command == "plan":
        if args.plan_action == "register":
            return service.register_plan(_load(args.file))
        if args.plan_action == "record":
            return service.record_plan(_load(args.file))
        return service.plan_status(args.plan_id, args.plan_revision, args.task_id, args.record_id, args.export)
    if args.command == "consultation":
        if args.consultation_action == "prepare":
            return service.prepare_consultation(_load(args.file))
        if args.consultation_action == "verify":
            return service.verify_consultation_citations(args.run_id, _load(args.file))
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
        action = {"status": service.task_status, "execute": service.execute_task,
                  "reconcile": service.reconcile_task}[args.task_command]
        return action(args.task_id, args.revision)
    if args.command == "evaluate":
        return service.evaluate_request(_load(args.file))
    if args.command == "prepare":
        return service.prepare(_load(args.file))
    if args.command == "approve":
        return service.approve(args.run_id, args.digest)
    if args.command == "resolve":
        return service.resolve(args.run_id, args.digest, args.outcome, args.note)
    return getattr(service, args.command)(args.run_id)


def main(argv: list[str] | None = None) -> int:
    # Machine-readable output uses UTF-8 even when Windows' console locale differs.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    try:
        result = _dispatch(args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))
            if args.project is not None:
                result = result["result"]
            if result.get("status") in {
                "failed", "needs_reconciliation", "stale", "incomplete", "superseded",
            } or result.get("conflicts") or (args.command == "ecosystem-plan" and result["partial"]):
                return 1
        return 0
    except GovernanceError as exc:
        print(json.dumps({"error": {"code": exc.code, "message": str(exc)}}, ensure_ascii=False),
              file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": {"code": "operation_error", "message": str(exc)}},
                         ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
