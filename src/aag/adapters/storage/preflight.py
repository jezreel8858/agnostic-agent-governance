"""Read-only local checks. No store initialization, check execution or provider calls."""

import base64
import hashlib
import importlib.util
import os
import shutil
import sys
from importlib import metadata
from pathlib import Path

from aag.adapters.execution.local import capabilities
from aag.adapters.hosts import compatibility_report
from aag.adapters.knowledge.config import load_connection
from aag.adapters.storage.paths import portable_path, private_path
from aag.contracts.capabilities import tool_names
from aag.contracts.diagnostics import aggregate, item
from aag.contracts.distribution import NAME, embedded_root, identity
from aag.domain.errors import GovernanceError
from aag.packs import load_default_policy, load_manifest, load_workflow, read_pack_file


def parallel_readiness(paths, settings, projects, *, proposed=None):
    """Read-only prerequisites. Never probe a destination by creating a tree."""
    configured = settings.get("parallel", {}).get("worktree_dir")
    protected = [portable_path(p) for p in (*projects, paths.state, paths.cache, paths.temporary, paths.logs)]

    def inspect(path):
        check = {"path": str(path), "location": "not_verified", "exists": None, "write_access": "not_verified"}
        try:
            if (not path.is_absolute() or path.parent == path or ".." in path.parts or path.drive.startswith("\\\\")
                    or any(portable_path(path).is_relative_to(root) for root in protected)):
                return dict(check, location="blocked", write_access="blocked")
            private_path(path)
            check["location"] = "external"
            check["exists"] = path.exists()
            existing = next(p for p in (path, *path.parents) if p.exists())
            check["write_access"] = "estimated" if existing.is_dir() and os.access(existing, os.W_OK) else "blocked"
        except GovernanceError:
            check.update(location="blocked", write_access="blocked")
        except (OSError, RuntimeError, StopIteration):
            pass
        return check

    current = inspect(Path(configured)) if configured else None
    status = "missing" if not current else "configured" if current["write_access"] == "estimated" else "invalid"
    result = {"worktree_dir": status, "git_available": shutil.which("git") is not None,
              "coordination_index": (paths.state / "coordination.sqlite3").is_file(),
              "git_base": "not_verified"}
    if status != "configured":
        suggestion = paths.state.parent / "worktrees"
        suggested = inspect(suggestion)
        if suggested["write_access"] == "estimated":
            result["worktree_suggestion"] = str(suggestion)
        if not current:
            current = suggested
    result["worktree_check"] = inspect(proposed) if proposed else current
    return result


def inspect_pack():
    manifest = load_manifest()
    load_default_policy()
    resources = ["manifest.json", manifest["instructions"], manifest["policy"]]
    for flow in manifest["workflows"]:
        load_workflow(flow["id"])
        resources.append(flow["path"])
    for skill in manifest["skills"]:
        resources.extend([skill["path"], *skill.get("references", [])])
    for name in resources:
        read_pack_file(name)
    # Check distribution RECORD when the inspected files are from a wheel.
    try:
        records = {str(p): p for p in metadata.files(NAME) or ()}
    except metadata.PackageNotFoundError:
        records = {}
    checked = 0
    for name in resources:
        relative = "aag/packs/" + manifest["id"] + "/" + name
        entry = records.get(relative)
        actual = Path(__file__).resolve().parents[3] / relative
        if entry and entry.hash and entry.locate().resolve() == actual:
            digest = base64.urlsafe_b64encode(hashlib.sha256(actual.read_bytes()).digest()).decode().rstrip("=")
            if entry.hash.mode != "sha256" or entry.hash.value != digest:
                raise GovernanceError("pack_digest_mismatch", "Check installation integrity")
            checked += 1
    return {"resources": len(resources), "record_hashes": checked, "version": manifest["version"]}


def _knowledge(settings, config, roots):
    section = settings.get("knowledge", {})
    if not isinstance(section, dict) or section.keys() - {"connections"}:
        raise GovernanceError("invalid_knowledge_config", "Expected a connections table")
    connections = section.get("connections", {})
    if not isinstance(connections, dict) or len(connections) > 32:
        raise GovernanceError("invalid_knowledge_config", "Check connections")
    active = 0
    for key, connection in connections.items():
        if isinstance(connection, dict) and connection.get("enabled") is False:
            continue
        if any(config.is_relative_to(root) for root in roots):
            raise GovernanceError("knowledge_config_inside_workspace", "Use operator configuration")
        selected = load_connection(config, key)
        if (selected["provider"]["adapter"] != "notebooklm-mcp"
                or selected["catalog"]["adapter"] != "notebooklm-codebase-sync"):
            raise GovernanceError("knowledge_unavailable", "Unsupported configured adapter")
        active += 1
    return {"configured": active, "network_checked": False}


def _check(report, component, code, inspect, impact, remediation, *, status="passed"):
    try:
        evidence = inspect()
    except (ValueError, OSError, RuntimeError, RecursionError) as exc:
        item(report, component, getattr(exc, "code", "inspection_failed"), "failed", {},
             impact, remediation)
    else:
        item(report, component, code, status, evidence, impact, remediation)


def _check_command(root, executable):
    candidate = Path(executable)
    if candidate.is_absolute() or os.path.dirname(executable):
        return shutil.which(str(root / candidate)) is not None
    return shutil.which(executable) is not None


def _project(report, alias, root, load_project, parameters, check):
    try:
        version = check()
        item(report, "storage", "sqlite_v4" if version else "state_absent",
             "passed" if version else "not_verified", {"project": alias, "version": version},
             "Workspace identity protects existing evidence.", "Bind legacy state only after verifying ownership.")
        project, digest = load_project(root)
        item(report, "project", "manifest_valid", "passed", {"project": alias, "checks": len(project["checks"])},
             "The manifest defines local checks.", "Review named checks before approval.")
        for index, name in enumerate(project["checks"]):
            bound = parameters(project, digest, name)
            found = _check_command(root, bound["argv"][0])
            item(report, "checks", "check_available" if found else "check_unavailable",
                 "passed" if found else "warning",
                 {"project": alias, "index": index, "argc": len(bound["argv"]), "timeout": bound["timeout_seconds"]},
                 "Executable discovery does not prove check success.",
                 "Check argv and permissions or configure an absolute executable.")
    except (ValueError, OSError, RuntimeError) as exc:
        code = getattr(exc, "code", "inspection_failed")
        if code == "target_missing":
            code = "project_not_initialized"
        item(report, "project", code, "failed", {"project": alias},
             "This workspace is unavailable for governed work.",
             "Check registration, original directory, database binding and manifest before continuing.")


def inspect_context(paths, settings, projects, *, ecosystem, probe, mcp, host, host_version,
                    load_project, parameters, verify, selected):
    report = {"schema_version": "1", "paths": paths.to_dict(), "installation": identity(),
              "capabilities": capabilities().to_dict(), "native_hosts_validated": False,
              "mcp_tools": tool_names(ecosystem, settings), "ecosystem": ecosystem, "items": []}
    supported = (sys.version_info[:2] in {(3, 12), (3, 13)}
                 or sys.version_info[:2] == (3, 14) and sys.platform == "win32" and embedded_root() is not None)
    item(report, "installation", "python_version", "passed" if supported else "warning",
         {"python": sys.version.split()[0]}, "Python 3.12 and 3.13, or private Windows 3.14.",
         "Use a supported isolated interpreter.")
    item(report, "config", "runtime_source", "passed", {"source": paths.source,
         "toml": paths.config_file.is_file(), "logging": settings.get("observability", {}).get("enabled", False)},
         "The selected runtime determines state continuity.", "Verify argument, environment, TOML and platform defaults.")
    for name in ("state", "cache", "temporary", "logs"):
        path = getattr(paths, name)
        bad = (path.resolve() != path or (path.exists() and not path.is_dir())
               or any(p.exists() and not p.is_dir() for p in path.parents))
        item(report, "runtime", "runtime_path_unavailable" if bad else "runtime_path",
             "failed" if bad else "not_verified", {"kind": name, "exists": path.is_dir()},
             "Inspection alone cannot establish write access.", "Check the destination before using --probe.")
    _check(report, "pack", "pack_valid", inspect_pack, "Canonical guidance must be available.",
           "Review the installation and restore a trusted wheel.")
    if "parallel" in settings or "work_context" in report["mcp_tools"]:
        readiness = parallel_readiness(paths, settings, [p for p, _ in projects.values()])
        git_available = readiness["git_available"]
        item(report, "parallel", "git_found" if git_available else "git_unavailable",
             "passed" if git_available else "warning",
             {"index_present": readiness["coordination_index"],
              "git_on_path": git_available, "worktree_dir_configured": "worktree_dir" in settings.get("parallel", {}),
              "mcp_enabled": "work_context" in report["mcp_tools"]},
             "Git is required for isolated editing. Native destinations remain unverified.",
             "Check workspace status, Git and the configured external directory before editing.")
        if readiness["worktree_dir"] != "configured":
            item(report, "parallel", "worktree_dir_" + readiness["worktree_dir"], "not_verified",
                 {"configured": readiness["worktree_dir"] != "missing"},
                 "Worktree creation requires a writable external directory. Queries remain available.",
                 "Offer a private parallel.worktree_dir with permission or keep query-only access.")
    for alias, (root, check) in projects.items():
        _project(report, alias, root, load_project, parameters, check)
    if host:
        descriptor = compatibility_report(host, host_version)
        item(report, "host", "native_host_pending", "not_verified",
             {"target": host, "level": descriptor["evidence_level"]},
             "Native behavior remains unverified.", "Run the documented pilot in the target IDE.")
    if verify:
        _check(report, "host", "bundle_verified", verify, "Bundle may differ from trusted inputs.",
               "Check the expected host, executable, arguments and exact skill selection.")
    if selected:
        _check(report, "skills", "skills_verified", selected, "Only approved exact versions may be projected.",
               "Check integrity, approval and revocation in the operator library.")
    if "knowledge" in settings and "consultation_prepare" in report["mcp_tools"]:
        _check(report, "knowledge", "knowledge_config",
               lambda: _knowledge(settings, paths.config_file, [entry[0] for entry in projects.values()]),
               "Only connection metadata was inspected.", "Check the configured provider and catalog.")
    else:
        item(report, "knowledge", "knowledge_disabled", "skipped", {}, "Local features remain available.",
             "Configure only when external knowledge is needed.")
    try:
        sdk_version = metadata.version("mcp")
        available = importlib.util.find_spec("mcp") is not None
    except (metadata.PackageNotFoundError, ValueError):
        sdk_version, available = None, False
    item(report, "mcp", "mcp_available" if available else "optional_dependency_missing",
         "passed" if available else "failed" if mcp else "skipped", {"available": available, "version": sdk_version},
         "Stdio and optional MCP clients require the extra.", "Install the MCP extra and run doctor --mcp --probe.")
    if probe and not any(entry["status"] == "failed" for entry in report["items"]):
        def write_probe():
            report["probe"] = paths.probe()
            return {"checked": len(report["probe"]["checked"])}
        _check(report, "runtime", "runtime_probe", write_probe, "Runtime requires writable local directories.",
               "Check space and permissions at the selected destinations.")
    return aggregate(report)
