"""Offline installation checks using only disposable projects and the public facade."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from aag.application.service import (
    HOST_TARGETS,
    Ecosystem,
    GovernanceService,
    doctor,
    import_seeds,
    initialize_project,
    render_bundle,
    skill_library,
)
from aag.domain.errors import GovernanceError


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("Unexpected offline result")


def _check_report(report: dict) -> None:
    if report["status"] == "failed":
        code = next((row["code"] for row in report["items"] if row["status"] == "failed"), "doctor_failed")
        raise GovernanceError(code, "The offline diagnostic failed.")


def _denied(code, operation, *args, **kwargs):
    try:
        operation(*args, **kwargs)
    except GovernanceError as exc:
        if exc.code == code:
            return
        raise
    raise ValueError("Expected refusal")


def _resume(service, root, runtime, config):
    work = {"objective": "Update sample", "scope": ["sample.txt"],
            "acceptance_criteria": ["New value"], "validation": ["local"]}
    receipt = service.register_plan({
        "schema_version": "1", "plan_id": "demo", "plan_revision": 1,
        "baseline": {"repository": "synthetic", "revision": "initial"}, "decisions": [],
        **work, "tasks": [{**work, "task_id": "update", "review_required": True}],
    })
    _require(service.plan_list()["plans"][0]["plan_id"] == "demo")
    # Use this installation in a new interpreter. Forward no AAG settings or secrets.
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
    env.update(dict.fromkeys(("TMP", "TEMP", "TMPDIR"), str(runtime / "tmp")))
    child = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "aag", "--workspace", str(root),
         "--runtime-dir", str(runtime), "--config", str(config),
         "plan", "status", "demo", "--view", "resume"],
        cwd=root.parent, env=env, capture_output=True, timeout=30, check=True,
    )
    result = json.loads(child.stdout)
    _require(result["plan_digest"] == receipt["plan_digest"] and result["next_task_id"] == "update"
             and result["authority"] == "guidance_only")


def _proposal(service, root):
    target = root / "sample.txt"
    target.write_bytes(b"before")
    dependency = root / "input.txt"
    dependency.write_bytes(b"initial")
    proposal = service.prepare_task({
        "schema_version": "1", "task_id": "demo", "proposal_revision": 1,
        "objective": "Update sample", "workflow": "bounded-change",
        "changes": [{"path": target.name, "before_sha256": hashlib.sha256(b"before").hexdigest(),
                     "content": "after"}],
        "checks": [{"name": "local", "inputs": [dependency.name]}],
    })
    _require(proposal["status"] == "pending_approval")
    _denied("task_approval_required", service.execute_task, "demo", 1)
    _require(target.read_bytes() == b"before")
    dependency.write_bytes(b"changed")
    result = service.task_status("demo", 1)
    _require(result["status"] == "stale" and not result["current_verification"]["valid"])


def _projects(base, root, runtime, config):
    other = base / "other"
    other.mkdir()
    initialize_project(other, "other")
    eco = Ecosystem("demo", runtime, config)
    refs = eco.projects()["projects"]
    _require(len(refs) == 2 and all(item["initialized"] for item in refs))
    second = eco.project_resolve(str(other))["project_ref"]
    _require(eco.project_resolve(str(root))["project_ref"] != second)
    _require(not eco.service(second).plan_list()["plans"])
    # Replace the synthetic checkout, keeping its former directory alive to prevent ID reuse.
    other.rename(base / "original")
    other.mkdir()
    initialize_project(other, "other")
    _denied("workspace_identity_mismatch", GovernanceService, other, runtime, config)
    listing = Ecosystem("demo", runtime, config).projects()["projects"]
    replaced = next(item for item in listing if item["alias"] == "second")
    _require(not replaced["available"] and replaced["reason"]["code"] == "workspace_identity_mismatch")


def _bundles(base, root, runtime, config):
    options = dict(host_version="synthetic", runtime_dir=runtime, config_file=config)
    for target in HOST_TARGETS:
        output = base / target
        _require(render_bundle(root, target, output, **options)["status"] == "rendered")
        _require(render_bundle(root, target, output, verify=True, **options)["status"] == "verified")
    output = base / "copilot-jetbrains"
    (output / "jetbrains-mcp.json").write_bytes(b"{}")
    _denied("host_bundle_modified", render_bundle, root, "copilot-jetbrains", output, verify=True, **options)


def _exercise(base: Path, items: list[dict]) -> None:
    root, runtime, config = base / "projeto ação", base / "runtime", base / "local.toml"
    root.mkdir()
    config.write_text('[ecosystems.demo.projects]\nfirst = "projeto ação"\nsecond = "other"\n', encoding="utf-8")
    sdk = importlib.util.find_spec("mcp") is not None

    def check(code, operation, *args):
        try:
            operation(*args)
        except Exception as exc:
            # Neither exceptions nor child output belong in a portable diagnostic.
            message = exc.code if isinstance(exc, GovernanceError) else type(exc).__name__
            items.append({"code": code, "status": "failed", "message": message})
        else:
            items.append({"code": code, "status": "passed"})

    def invalid_inputs():
        _denied("invalid_project_id", initialize_project, root, " ")
        _require(not (root / ".aag/project.yaml").exists())
        invalid = base / "invalid"
        (invalid / ".aag").mkdir(parents=True)
        (invalid / ".aag/project.yaml").write_bytes(b"[")
        _denied("invalid_project_config", initialize_project, invalid, None)
        broken = base / "invalid.toml"
        broken.write_bytes(b"[")
        _denied("invalid_local_config", doctor, runtime, broken, probe=True, workspace=root)
        _denied("runtime_inside_workspace", doctor, root / "internal", config, probe=True, workspace=root)
        _require(not runtime.exists() and not (root / "internal").exists())

    check("invalid_inputs", invalid_inputs)
    first = initialize_project(root, "sample")
    again = initialize_project(root, "sample")
    _require(first["status"] == "created" and again["status"] == "unchanged" and first["digest"] == again["digest"])
    project = first["project"]
    project["checks"] = {"local": {"argv": ["{python}", "-I", "-B", "-c", "pass"]}}
    (root / ".aag/project.yaml").write_text(json.dumps(project), encoding="utf-8")
    service = GovernanceService(root, runtime, config)
    items.append({"code": "initialize", "status": "passed"})

    def storage():
        report = doctor(runtime, config, probe=True, workspace=root)
        _check_report(report)
        _require(any(
            item["code"] == "sqlite_v4" and item["status"] == "passed" and item["evidence"]["version"] == 4
            for item in report["items"]))
        if not sdk:
            _require(any(item["code"] == "optional_dependency_missing" and item["status"] == "skipped"
                         for item in report["items"]))

    def library():
        catalog = skill_library(runtime, config, root)
        version = import_seeds(catalog, "mattpocock-tdd")["versions"][0]
        _require(version["status"] == "reviewed")
        ref = version["skill_id"] + "@" + version["digest"]
        _denied("skill_not_approved", render_bundle, root, "codex", base / "unapproved",
                host_version="synthetic", runtime_dir=runtime, config_file=config, skills=[ref])

    def transport():
        from aag.interfaces.mcp import probe_transport

        report = doctor(runtime, config, probe=True, workspace=root, mcp=True)
        _check_report(report)
        probe_transport(report)
        _check_report(report)
        _require(any(item["code"] == "mcp_stdio" and item["status"] == "passed" for item in report["items"]))

    check("sqlite_v4", storage)
    check("resume_new_process", _resume, service, root, runtime, config)
    check("authorization_and_freshness", _proposal, service, root)
    check("ecosystem_identity", _projects, base, root, runtime, config)
    check("host_integrity", _bundles, base, root, runtime, config)
    check("skill_admission", library)
    check("knowledge_unconfigured", _denied, "knowledge_connection_not_configured", service.prepare_consultation, {
        "schema_version": "1", "request_id": "demo", "task_id": "demo", "connection_id": "absent",
        "project_ids": ["sample"], "target_revisions": {"sample": "a" * 40}, "question": "Synthetic?",
    })
    if sdk:
        check("mcp_stdio", transport)
    else:
        items.append({"code": "mcp_stdio", "status": "skipped", "message": "Optional MCP SDK is absent."})


def self_test() -> dict:
    items = []
    try:
        parent = Path(tempfile.gettempdir()).resolve()
        if any((p / ".git").exists() or (p / ".aag/project.yaml").exists() for p in (parent, *parent.parents)):
            raise GovernanceError("temporary_inside_workspace", "Choose a temporary directory outside the project.")
        with tempfile.TemporaryDirectory(prefix="aag offline ", dir=parent) as folder:
            _exercise(Path(folder), items)
    except Exception as exc:
        reason = exc.code if isinstance(exc, GovernanceError) else type(exc).__name__
        items.append({"code": "fixture", "status": "failed", "message": reason})
    status = "failed" if any(item["status"] == "failed" for item in items) else "passed"
    return {"schema_version": "1", "status": status, "items": items}
