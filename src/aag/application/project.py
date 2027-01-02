"""Project registration and explicit named-check configuration."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from aag.adapters.evidence.filesystem import MAX_FILE_BYTES, confined_path, read_bounded, sha256
from aag.domain.errors import GovernanceError

PROJECT_FILE = ".aag/project.yaml"


def load_project(root: Path) -> tuple[dict, str]:
    path = confined_path(root, PROJECT_FILE)
    try:
        raw = read_bounded(path)
        return parse_project(raw)
    except (OSError, yaml.YAMLError, UnicodeError) as exc:
        raise GovernanceError("invalid_project_config", "Invalid project YAML") from exc


def parse_project(raw: bytes) -> tuple[dict, str]:
    try:
        data = yaml.safe_load(raw)
    except (yaml.YAMLError, UnicodeError) as exc:
        raise GovernanceError("invalid_project_config", "Invalid project YAML") from exc
    if not isinstance(data, dict) or set(data) - {"schema_version", "project_id", "pack", "checks"}:
        raise GovernanceError("invalid_project_config", "Unknown project fields")
    if data.get("schema_version") != "1" or data.get("pack") != "software-engineering":
        raise GovernanceError("unsupported_project_version", "Expected v1 software-engineering pack")
    project_id = data.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip() or len(project_id) > 128:
        raise GovernanceError("invalid_project_id", "Provide a project_id of 1 to 128 characters")
    checks = data.get("checks", {})
    if not isinstance(checks, dict) or len(checks) > 64:
        raise GovernanceError("invalid_checks", "checks must be a mapping of up to 64 commands")
    for name, check in checks.items():
        if (not isinstance(name, str) or not name or not isinstance(check, dict)
                or set(check) - {"argv", "timeout_seconds"}):
            raise GovernanceError("invalid_check", str(name))
        argv = check.get("argv")
        timeout = check.get("timeout_seconds", 30)
        if (not isinstance(argv, list) or not 1 <= len(argv) <= 128
                or not all(isinstance(arg, str) and arg and len(arg) <= 8192 and "\x00" not in arg
                           for arg in argv)
                or type(timeout) is not int or not 1 <= timeout <= 300):
            raise GovernanceError("invalid_check", f"Invalid argv or timeout for {name}")
    data["checks"] = checks
    return data, sha256(raw)


def check_parameters(project: dict, digest: str, name: str) -> dict:
    if name not in project["checks"]:
        raise GovernanceError("check_not_configured", str(name))
    check = project["checks"][name]
    argv = [sys.executable if arg == "{python}" else arg for arg in check["argv"]]
    return {"check": name, "argv": argv, "timeout_seconds": check.get("timeout_seconds", 30),
            "configuration_digest": digest}


def project_template(project_id: str) -> bytes:
    config = {"schema_version": "1", "project_id": project_id,
              "pack": "software-engineering", "checks": {}}
    raw = yaml.safe_dump(config, sort_keys=False, allow_unicode=True).encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        raise GovernanceError("invalid_project_config", "Project config exceeds size limit")
    parse_project(raw)
    return raw


def initialize(root: Path, project_id: str | None = None) -> dict:
    folder = root / ".aag"
    if folder.is_symlink() or (folder.exists() and getattr(folder, "is_junction", lambda: False)()):
        raise GovernanceError("project_config_link_rejected", ".aag")
    target = root / PROJECT_FILE
    if target.is_symlink():
        raise GovernanceError("project_config_link_rejected", PROJECT_FILE)
    if target.exists():
        config, digest = load_project(root)
        return {"status": "unchanged", "path": str(target), "project": config, "digest": digest}
    raw = project_template(root.name if project_id is None else project_id)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        config, digest = load_project(root)
        return {"status": "unchanged", "path": str(target), "project": config, "digest": digest}
    loaded, digest = load_project(root)
    return {"status": "created", "path": str(target), "project": loaded, "digest": digest}
