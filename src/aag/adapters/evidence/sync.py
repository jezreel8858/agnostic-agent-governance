"""Read existing notebooklm-codebase-sync evidence without publishing or extracting.

Upstream contract: jezreel8858/notebooklm-codebase-sync at
692d8a24fdd678468f5d5dd987a501f6febf36ae (also compatible with 075fd385):
src/domain/{artifact,publication,integration}.ts and
src/application/{generation/artifacts,pipeline/pipeline,evaluation/scorer}.ts.
The upstream publishes TypeScript interfaces, not a JSON Schema for these files.

Configuration is operator-controlled and uses absolute paths::

    {"notebook_id": "allowed-notebook", "state_file": "/sync/state.json",
     "projects": {"orders": {"state_key": "opaque-upstream-task-key",
        "manifest_file": "/sync/generation/manifest.json",
        "checkout_root": "/checkouts/orders",
        "repo_identity": "https://example.test/orders.git"}},
     "catalog_file": "/sync/catalog.json",
     "publication_file": "/sync/publication.json"}

The last two files are optional together for one project, required for a joint
query. A receipt records a past publisher observation, not present remote
availability. Re-resolve and compare digest before sending the frozen query.
Local file verification trusts ownership of the configured roots; it is not
isolation against a hostile process concurrently replacing parent directories.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aag.adapters.evidence.filesystem import confined_path, workspace_root
from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, json_copy

MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_ARTIFACT_BYTES = 200 * 1024 * 1024
MAX_TOTAL_ARTIFACT_BYTES = 256 * 1024 * 1024
MAX_LOCAL_FILE_BYTES = 8 * 1024 * 1024
MAX_PROJECTS = 16
MAX_SOURCES = 256
MAX_RECORDS = 50_000
MAX_CITATIONS = 64
MAX_QUOTE_BYTES = 65_536
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_GIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,255}\Z")
_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _require(condition: bool, code: str, detail: str) -> None:
    if not condition:
        raise GovernanceError(code, detail)


def _text(value: Any, name: str, maximum: int = 4096) -> str:
    _require(type(value) is str and bool(value.strip()) and len(value) <= maximum,
             "invalid_source_contract", f"{name} must be bounded non-empty text.")
    _require("\x00" not in value, "invalid_source_contract", f"{name} contains NUL.")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise GovernanceError("invalid_source_contract", f"{name} is not UTF-8 text.") from exc
    return value


def _hex(value: Any, name: str) -> str:
    _require(type(value) is str and bool(_HEX.fullmatch(value)),
             "invalid_source_contract", f"{name} must be a lowercase SHA-256.")
    return value


def _records(value: Any, name: str, maximum: int = MAX_RECORDS) -> list:
    _require(type(value) is list and len(value) <= maximum,
             "invalid_source_contract", f"{name} must be a bounded array.")
    return value


def _object(value: Any, name: str) -> dict:
    _require(type(value) is dict, "invalid_source_contract", f"{name} must be an object.")
    return value


def _relative(value: Any) -> str:
    result = validate_relative_target(value)
    _require(".git" not in result.casefold().split("/"),
             "invalid_source_path", "Git metadata is not a source file.")
    return result


def _configured_path(value: Any, name: str) -> Path:
    filename = Path(_text(value, name))
    _require(filename.is_absolute() and ".." not in filename.parts,
             "invalid_source_config", f"{name} must be an absolute path without traversal.")
    return filename


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & getattr(
        stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0
    )
    _require(not stat.S_ISLNK(info.st_mode) and not reparse,
             "source_link_rejected", "Source files cannot be links or reparse points.")
    _require(stat.S_ISREG(info.st_mode), "source_not_regular", "Expected a regular source file.")
    return info


def _read(path: Path, limit: int) -> bytes:
    before = _regular(path)
    _require(before.st_size <= limit, "source_too_large", "Source exceeds the byte limit.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        _require(stat.S_ISREG(opened.st_mode) and os.path.samestat(before, opened),
                 "source_changed", "Source changed while opening.")
        content = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    _require(len(content) <= limit, "source_too_large", "Source exceeds the byte limit.")
    _require(opened.st_size == after.st_size and opened.st_mtime_ns == after.st_mtime_ns,
             "source_changed", "Source changed while reading.")
    return content


def _pairs(items: list[tuple[str, Any]]) -> dict:
    result: dict = {}
    for key, value in items:
        _require(key not in result, "invalid_source_contract", "Duplicate JSON object key.")
        result[key] = value
    return result


def _json_file(path: Path, kind: str, inputs: list[dict] | None = None) -> tuple[dict, str]:
    raw = _read(path, MAX_JSON_BYTES)
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs)
        _object(value, kind)
        # Validate JSON without reordering upstream fields: integration evidence
        # IDs use JSON.stringify(object), including its insertion order.
        canonical_digest(value)
    except (ValueError, RecursionError, UnicodeError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError("invalid_source_contract", f"{kind} is not valid bounded JSON.") from exc
    digest = hashlib.sha256(raw).hexdigest()
    if inputs is not None:
        inputs.append({"kind": kind, "path": str(path), "sha256": digest})
    return value, digest


def _artifact_hash(path: Path, needle: bytes | None = None, *,
                   limit: int = MAX_ARTIFACT_BYTES) -> tuple[str, int, bool]:
    before = _regular(path)
    limit = min(limit, MAX_ARTIFACT_BYTES)
    _require(before.st_size <= limit,
             "source_too_large", "Canonical artifact exceeds the byte limit.")
    digest = hashlib.sha256()
    total = 0
    found = needle is None
    tail = b""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        _require(stat.S_ISREG(opened.st_mode) and os.path.samestat(before, opened),
                 "source_changed", "Artifact changed while opening.")
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            _require(total <= limit, "source_too_large", "Artifact grew beyond limit.")
            digest.update(chunk)
            if needle and not found:
                combined = tail + chunk
                found = needle in combined
                tail = combined[-len(needle):]
        after = os.fstat(stream.fileno())
    _require(opened.st_size == after.st_size and opened.st_mtime_ns == after.st_mtime_ns,
             "source_changed", "Artifact changed while reading.")
    return digest.hexdigest(), total, found


def _upstream_hash(value: Any) -> str:
    # Upstream hashes JSON.stringify(value), not AAG's sorted canonical JSON.
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _config(config: Any, project_ids: Any, targets: Any, mode: Any) -> dict:
    config = _object(config, "source configuration")
    required = {"notebook_id", "state_file", "projects"}
    _require(required <= config.keys() <= required | {"catalog_file", "publication_file"},
             "invalid_source_config", "Unknown or missing source configuration fields.")
    _require(type(config["notebook_id"]) is str and bool(_ID.fullmatch(config["notebook_id"])),
             "invalid_source_config", "Invalid configured notebook ID.")
    _configured_path(config["state_file"], "state_file")
    projects = _object(config["projects"], "projects")
    _require(0 < len(projects) <= 256,
             "invalid_source_config", "Configure between one and 256 allowed projects.")
    for alias, project in projects.items():
        _require(type(alias) is str and bool(_ALIAS.fullmatch(alias)),
                 "invalid_source_config", "Project aliases must be portable bounded identifiers.")
        _require(type(project) is dict and set(project) == {
            "state_key", "manifest_file", "checkout_root", "repo_identity"
        }, "invalid_source_config", "A project requires its exact sync and checkout mapping.")
        _text(project["state_key"], "state_key")
        _text(project["repo_identity"], "repo_identity")
        _configured_path(project["manifest_file"], "manifest_file")
        _configured_path(project["checkout_root"], "checkout_root")
    has_catalog = "catalog_file" in config
    _require(has_catalog == ("publication_file" in config),
             "invalid_source_config", "Catalog and joint publication paths are configured together.")
    if has_catalog:
        _configured_path(config["catalog_file"], "catalog_file")
        _configured_path(config["publication_file"], "publication_file")
    _require(type(project_ids) is list and 0 < len(project_ids) <= MAX_PROJECTS,
             "invalid_project_selection", "Select between one and sixteen configured projects.")
    _require(all(type(alias) is str and alias in projects for alias in project_ids),
             "project_not_allowed", "Every selected project must be configured by the operator.")
    _require(len(set(project_ids)) == len(project_ids),
             "invalid_project_selection", "Project aliases must be unique.")
    _require(type(targets) is dict and set(targets) == set(project_ids),
             "invalid_target_revisions", "Provide one explicit revision for every selected project.")
    _require(all(type(value) is str and bool(_GIT.fullmatch(value)) for value in targets.values()),
             "invalid_target_revisions", "Target revisions must be full commit or snapshot hashes.")
    _require(type(mode) is str and mode in {"current", "historical"},
             "invalid_source_mode", "Unknown consultation mode.")
    selected_keys = [projects[alias]["state_key"] for alias in project_ids]
    _require(len(set(selected_keys)) == len(selected_keys),
             "invalid_source_config", "Two selected aliases cannot identify the same sync task.")
    return config


def _manifest(value: dict) -> tuple[dict[str, dict], dict[str, dict]]:
    _require(type(value.get("artifact_schema_version")) is int
             and value["artifact_schema_version"] in {1, 2},
             "unsupported_source_schema", "Supported artifact manifest versions are 1 and 2.")
    for name in ("repo_identity", "branch", "source"):
        _text(value.get(name), name)
    for name in ("snapshot_id", "generation_id"):
        _hex(value.get(name), name)
    kind = value.get("snapshot_type")
    _require(type(kind) is str and kind in {"git", "local"},
             "invalid_source_contract", "Unknown snapshot type.")
    coverage_mode = value.get("coverage_mode")
    _require(type(coverage_mode) is str
             and coverage_mode in {"code_only", "code_and_graph", "graph_only"},
             "invalid_source_contract", "Unknown source coverage mode.")
    commit = value.get("commit")
    _require((kind == "git" and type(commit) is str and bool(_GIT.fullmatch(commit)))
             or (kind == "local" and commit is None),
             "invalid_source_contract", "A Git snapshot requires a full commit; local snapshots do not.")
    artifacts: dict[str, dict] = {}
    titles: set[str] = set()
    for item in _records(value.get("artifacts"), "artifacts", MAX_SOURCES):
        artifact = _object(item, "artifact")
        key = _hex(artifact.get("artifactKey"), "artifactKey")
        _hex(artifact.get("digest"), "artifact digest")
        local = _relative(artifact.get("localPath"))
        title = artifact.get("displayTitle")
        _require("/" not in local and local.endswith(".md") and local == title,
                 "invalid_source_path", "Artifact paths must be simple canonical Markdown names.")
        _require(key not in artifacts and local.casefold() not in titles,
                 "invalid_source_contract", "Duplicate artifact key or title.")
        artifacts[key] = artifact
        titles.add(local.casefold())
    _require(bool(artifacts), "source_missing", "Manifest contains no artifacts.")
    inventory: dict[str, dict] = {}
    for item in _records(value.get("inventory", []), "inventory"):
        entry = _object(item, "inventory entry")
        path = _relative(entry.get("path"))
        _require(path not in inventory and type(entry.get("inclusion")) is str
                 and entry["inclusion"] in {"included", "not_exported"},
                 "invalid_source_contract", "Invalid or duplicate inventory entry.")
        if entry["inclusion"] == "included":
            _hex(entry.get("raw_sha256"), "raw_sha256")
            _require(type(entry.get("line_count")) is int and entry["line_count"] >= 0,
                     "invalid_source_contract", "Included file lacks its physical line count.")
        inventory[path] = entry
    for raw in _records(value.get("evidence", []), "evidence"):
        block = _object(raw, "evidence")
        _hex(block.get("id"), "evidence ID")
        _hex(block.get("artifactKey"), "evidence artifactKey")
        path = _relative(block.get("path"))
        _require(block.get("artifactKey") in artifacts and path in inventory
                 and inventory[path]["inclusion"] == "included",
                 "invalid_source_contract", "Evidence is outside the published inventory.")
        _require(type(block.get("first")) is int and type(block.get("last")) is int
                 and 1 <= block["first"] <= block["last"] <= inventory[path]["line_count"],
                 "invalid_source_contract", "Evidence has invalid physical coordinates.")
        if "original_line" in block:
            _require(type(block["original_line"]) is int
                     and block["original_line"] == block["first"] == block["last"]
                     and type(block.get("start_offset")) is int
                     and type(block.get("end_offset")) is int
                     and 0 <= block["start_offset"] < block["end_offset"],
                     "invalid_source_contract", "Invalid UTF-16 fragment coordinates.")
    return artifacts, inventory


def _diagnostic(result: dict, code: str, detail: str, project: str | None = None,
                *, warning: bool = False) -> None:
    result["diagnostics"].append({
        "code": code, "detail": detail, "project_id": project,
        "severity": "warning" if warning else "error",
    })


def _coverage(manifest: dict, inventory: dict, result: dict, alias: str) -> dict:
    coverage = manifest.get("coverage")
    if type(coverage) is not dict or type(coverage.get("code")) is not dict:
        _diagnostic(result, "coverage_unknown", "Code coverage is not declared.", alias, warning=True)
        return {"status": "unknown", "mode": manifest.get("coverage_mode")}
    code = coverage["code"]
    included = sum(entry["inclusion"] == "included" for entry in inventory.values())
    _require(code.get("included") == included and type(code.get("included")) is int
             and code.get("not_exported") == len(inventory) - included
             and type(code.get("not_exported")) is int and type(code.get("enabled")) is bool,
             "invalid_source_contract", "Coverage totals disagree with the inventory.")
    status = "declared"
    if not code["enabled"] or included == 0 or code["not_exported"] > 0:
        status = "incomplete"
        _diagnostic(result, "coverage_incomplete",
                    "The selected corpus does not contain every original file body.", alias,
                    warning=True)
    return {**coverage, "status": status, "mode": manifest.get("coverage_mode")}


def _state(record: Any, notebook: str, manifest: dict) -> dict:
    state = _object(record, "publication state")
    _require(state.get("state_version") == 2 and type(state.get("state_version")) is int,
             "unsupported_source_schema", "Supported publication state version is 2.")
    _require(state.get("status") == "OK" and state.get("pending") is None,
             "publication_partial", "Publication is pending or partial.")
    _require(state.get("notebookId") == notebook
             and state.get("snapshotId") == manifest["snapshot_id"]
             and state.get("generationId") == manifest["generation_id"]
             and state.get("commit") == manifest.get("commit"),
             "publication_identity_mismatch", "State and manifest identities differ.")
    if "branch" in state:
        _require(state["branch"] == manifest["branch"],
                 "publication_identity_mismatch", "Published branch differs from the manifest.")
    _require(state.get("fingerprint") == _upstream_hash([manifest["generation_id"], notebook]),
             "publication_identity_mismatch", "Publication fingerprint does not match its destination.")
    return state


def _joint_publication(config: dict, states: dict, projects: list[dict],
                       manifests: dict[str, dict], result: dict) -> None:
    if "catalog_file" not in config:
        result["publication"] = {"status": "not_configured", "complete": None}
        if len(result["project_ids"]) > 1:
            _diagnostic(result, "publication_receipt_missing",
                        "A multi-project consultation requires the joint publication receipt.")
        else:
            _diagnostic(result, "joint_publication_unverified",
                        "No joint publication or cross-project completeness is asserted.", warning=True)
        return
    catalog, _ = _json_file(Path(config["catalog_file"]), "catalog", result["inputs"])
    receipt, _ = _json_file(Path(config["publication_file"]), "publication", result["inputs"])
    _require(catalog.get("schemaVersion") == 1 and type(catalog.get("schemaVersion")) is int,
             "unsupported_source_schema", "Supported integration catalog version is 1.")
    _require(catalog.get("notebookId") == config["notebook_id"],
             "publication_identity_mismatch", "Catalog belongs to a different notebook.")
    _text(catalog.get("environment"), "catalog environment")
    _hex(catalog.get("fingerprint"), "catalog fingerprint")
    _require(receipt.get("fingerprint") == catalog["fingerprint"],
             "publication_identity_mismatch", "Receipt and catalog fingerprints differ.")
    _require(receipt.get("complete") is True and receipt.get("status") == "confirmed",
             "publication_partial", "The joint publication is pending, partial or local only.")
    unavailable = _records(catalog.get("unavailableProjects"), "unavailableProjects", 256)
    _require(not unavailable, "publication_partial", "The integration catalog has unavailable projects.")
    expected: dict[str, dict] = {}
    observed: dict[str, dict] = {}
    for sequence, target, label in (
        (catalog.get("projects"), expected, "catalog"),
        (receipt.get("projects"), observed, "receipt"),
    ):
        for item in _records(sequence, label + " projects", 256):
            item = _object(item, label + " project")
            key = _text(item.get("projectKey"), "projectKey")
            _require(key not in target, "invalid_source_contract", "Duplicate publication participant.")
            target[key] = item
    _require(bool(expected) and set(expected) == set(observed),
             "publication_identity_mismatch", "Receipt participants do not match the catalog.")
    for key, dependency in expected.items():
        entry = observed[key]
        for field in ("projectKey", "sourceName", "repoIdentity", "snapshotId", "commit"):
            _require(entry.get(field) == dependency.get(field),
                     "publication_identity_mismatch", "Receipt participant revision differs.")
        _hex(dependency.get("snapshotId"), "participant snapshot")
        _text(dependency.get("repoIdentity"), "participant repository")
        _require(entry.get("confirmed") is True and type(entry.get("status")) is str
                 and entry["status"] in {"OK", "PULADO"},
                 "publication_partial", "A receipt participant is not confirmed.")
        record = _object(states.get(key), "participant state")
        _require(record.get("state_version") == 2 and record.get("status") == "OK"
                 and record.get("pending") is None and record.get("notebookId") == config["notebook_id"]
                 and record.get("generationId") == entry.get("generationId")
                 and record.get("snapshotId") == entry.get("snapshotId")
                 and record.get("commit") == entry.get("commit"),
                 "publication_identity_mismatch", "The receipt is no longer coherent with active state.")
        _hex(entry.get("generationId"), "participant generation")
    for project in projects:
        key = project["state_key"]
        _require(key in expected, "publication_identity_mismatch", "Selected project is absent from catalog.")
        dependency = expected[key]
        _require(dependency.get("repoIdentity") == project["repo_identity"]
                 and dependency.get("snapshotId") == project["snapshot_id"]
                 and dependency.get("commit") == project["commit"]
                 and observed[key].get("generationId") == project["generation_id"],
                 "publication_identity_mismatch", "Selected manifest differs from the joint publication.")
        projection = manifests[project["project_id"]].get("integrations")
        if projection is not None:
            projection = _object(projection, "integration projection")
            _hex(projection.get("fingerprint"), "integration fingerprint")
            _require(type(projection.get("schemaVersion")) is int
                     and projection["schemaVersion"] == 1 and projection.get("projectKey") == key
                     and projection.get("environment") == catalog["environment"]
                     and projection.get("fingerprint")
                     == manifests[project["project_id"]].get("integration_fingerprint")
                     and projection.get("unavailableProjects") == [],
                     "publication_identity_mismatch", "Integration projection is not the published scope.")
            for dep in _records(projection.get("dependencies"), "integration dependencies", 256):
                dep = _object(dep, "integration dependency")
                _require(type(dep.get("projectKey")) is str and dep["projectKey"] in expected
                         and dep == expected[dep["projectKey"]],
                         "publication_identity_mismatch", "An integration dependency has another revision.")
    result["publication"] = {
        "status": "confirmed", "complete": True, "fingerprint": catalog["fingerprint"],
        "environment": catalog["environment"], "remote_currently_verified": False,
    }


def resolve_sources(config: dict, project_ids: list[str], target_revisions: dict[str, str],
                    mode: str = "current") -> dict:
    """Resolve configured sync records; expected failures are explicit diagnostics.

    Target identity is the complete commit when present, otherwise snapshot_id.
    Historical mode also requires an exact target match. Matching the requested
    revision does not assert that the whole local working tree is unchanged.
    """
    result: dict = {
        "schema_version": "1", "mode": mode if type(mode) is str else None,
        "notebook_id": None, "project_ids": [], "source_ids": [], "projects": [],
        "sources": [], "publication": {"status": "unverified", "complete": None},
        "diagnostics": [], "inputs": [], "config_digest": None,
    }
    try:
        config = _config(config, project_ids, target_revisions, mode)
        result["config_digest"] = canonical_digest(config)
        result["notebook_id"] = config["notebook_id"]
        result["project_ids"] = sorted(project_ids)
        states, _ = _json_file(Path(config["state_file"]), "state", result["inputs"])
        _require(len(states) <= MAX_RECORDS, "source_too_large", "Too many publication states.")
        manifests: dict[str, dict] = {}
        seen_sources: set[str] = set()
        total_bytes = 0
        for alias in result["project_ids"]:
            try:
                setting = config["projects"][alias]
                manifest_file = Path(setting["manifest_file"])
                manifest, manifest_digest = _json_file(manifest_file, "manifest", result["inputs"])
                artifacts, inventory = _manifest(manifest)
                _require(manifest["repo_identity"] == setting["repo_identity"],
                         "repository_mismatch", "Manifest does not identify the configured repository.")
                revision = manifest.get("commit") or manifest["snapshot_id"]
                _require(target_revisions[alias] == revision,
                         "revision_mismatch", "The published revision differs from the explicit target.")
                state = _state(states.get(setting["state_key"]), config["notebook_id"], manifest)
                active = _object(state.get("active"), "active sources")
                _require(set(active) == set(artifacts),
                         "source_missing", "Active sources and canonical artifacts do not form the same set.")
                project = {
                    "project_id": alias, "state_key": setting["state_key"],
                    "repo_identity": manifest["repo_identity"], "branch": manifest["branch"],
                    "commit": manifest.get("commit"), "snapshot_type": manifest["snapshot_type"],
                    "snapshot_id": manifest["snapshot_id"], "generation_id": manifest["generation_id"],
                    "target_revision": target_revisions[alias], "revision_match": True,
                    "coverage": _coverage(manifest, inventory, result, alias),
                    "manifest_file": str(manifest_file), "manifest_digest": manifest_digest,
                    "checkout_root": setting["checkout_root"],
                }
                additions: list[dict] = []
                for key, artifact in sorted(artifacts.items()):
                    entry = _object(active[key], "active source")
                    source_id = entry.get("sourceId")
                    _require(type(source_id) is str and bool(_ID.fullmatch(source_id)),
                             "source_missing", "Published source lacks a usable remote ID.")
                    _require(source_id not in seen_sources,
                             "source_identity_conflict", "Remote source ID belongs to two selected artifacts.")
                    _require(entry.get("phase") == "confirmed"
                             and entry.get("artifactKey") == key
                             and entry.get("digest") == artifact["digest"]
                             and entry.get("snapshotId") == manifest["snapshot_id"]
                             and entry.get("generationId") == manifest["generation_id"]
                             and entry.get("owner") == _upstream_hash(setting["state_key"])[:16],
                             "source_identity_mismatch", "Active source identity does not match the artifact.")
                    directory = workspace_root(manifest_file.parent)
                    path = confined_path(directory, artifact["localPath"])
                    digest, byte_count, _ = _artifact_hash(
                        path, limit=MAX_TOTAL_ARTIFACT_BYTES - total_bytes
                    )
                    total_bytes += byte_count
                    _require(total_bytes <= MAX_TOTAL_ARTIFACT_BYTES,
                             "source_too_large", "Selected canonical artifacts exceed the total byte budget.")
                    _require(digest == artifact["digest"],
                             "artifact_digest_mismatch", "Canonical artifact bytes differ from the manifest.")
                    result["inputs"].append({"kind": "artifact", "path": str(path), "sha256": digest})
                    additions.append({
                        "source_id": source_id, "project_id": alias,
                        **{field: project[field] for field in (
                            "repo_identity", "branch", "commit", "snapshot_id", "generation_id"
                        )},
                        "artifact_key": key, "artifact_digest": digest,
                        "local_path": artifact["localPath"], "display_title": artifact["displayTitle"],
                    })
                    seen_sources.add(source_id)
                _require(len(seen_sources) <= MAX_SOURCES, "source_too_large", "Too many selected sources.")
                result["projects"].append(project)
                result["sources"].extend(additions)
                manifests[alias] = manifest
            except (GovernanceError, OSError) as exc:
                _diagnostic(result, getattr(exc, "code", "source_unavailable"), str(exc), alias)
        _joint_publication(config, states, result["projects"], manifests, result)
        # Each upstream JSON is atomic individually; reread metadata to detect a mixed generation.
        for item in result["inputs"]:
            if item["kind"] == "artifact":
                continue
            current = hashlib.sha256(_read(Path(item["path"]), MAX_JSON_BYTES)).hexdigest()
            _require(current == item["sha256"],
                     "source_files_changed", "Sync metadata changed during source resolution.")
    except (GovernanceError, OSError) as exc:
        _diagnostic(result, getattr(exc, "code", "source_unavailable"), str(exc))
    result["source_ids"] = sorted(source["source_id"] for source in result["sources"])
    result["query_allowed"] = bool(result["source_ids"]) and not any(
        item["severity"] == "error" for item in result["diagnostics"]
    )
    result["digest"] = canonical_digest(result)
    result["observed_at"] = _now()
    return result


def _source_lines(project: dict, entry: dict) -> list[str]:
    root = workspace_root(Path(project["checkout_root"]))
    path = confined_path(root, entry["path"])
    raw = _read(path, MAX_LOCAL_FILE_BYTES)
    _require(hashlib.sha256(raw).hexdigest() == entry["raw_sha256"],
             "local_content_mismatch", "Local file no longer has the published bytes.")
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise GovernanceError("local_encoding_unsupported", "Local source is not UTF-8.") from exc
    if text.startswith("\ufeff"):
        text = text[1:]
    terminal = text.endswith("\n")
    lines = text.split("\n") if text else []
    if terminal:
        lines.pop()
    for index in range(len(lines) - int(not terminal)):
        if lines[index].endswith("\r"):
            lines[index] = lines[index][:-1]
    _require(len(lines) == entry["line_count"],
             "local_line_count_mismatch", "Local physical coordinates differ from the manifest.")
    return lines


def _literal(lines: list[str], first: int, last: int, block: dict) -> str:
    text = "\n".join(lines[first - 1:last])
    if block.get("original_line"):
        try:
            encoded = text.encode("utf-16-le")
            _require(block["end_offset"] <= len(encoded) // 2,
                     "invalid_source_contract", "Fragment exceeds its original physical line.")
            text = encoded[
                block["start_offset"] * 2:block["end_offset"] * 2
            ].decode("utf-16-le")
        except UnicodeError as exc:
            raise GovernanceError("invalid_source_contract", "Fragment splits a Unicode code point.") from exc
    return text


def verify_citations(citations: list[dict], resolution: dict) -> list[dict]:
    """Verify explicit coordinates and literal bytes, never the answer's meaning.

    A provider source ID or chunk ID alone cannot identify source-code lines.
    Missing coordinates stay unconfirmed rather than being invented from text.
    """
    _records(citations, "citations", MAX_CITATIONS)
    projects = {item["project_id"]: item for item in resolution.get("projects", [])}
    sources = {item["source_id"]: item for item in resolution.get("sources", [])}
    manifests: dict[str, tuple[dict, dict[str, dict]]] = {}
    local_files: dict[tuple[str, str], list[str]] = {}
    checked_artifacts: dict[tuple[str, str | None], tuple[str, bool]] = {}
    artifact_bytes = 0
    outcomes = []

    def load(project: dict) -> tuple[dict, dict[str, dict]]:
        alias = project["project_id"]
        if alias not in manifests:
            manifest, digest = _json_file(Path(project["manifest_file"]), "manifest")
            _require(digest == project["manifest_digest"],
                     "source_files_changed", "Manifest changed after source resolution.")
            _, inventory = _manifest(manifest)
            manifests[alias] = manifest, inventory
        return manifests[alias]

    for citation in citations:
        _object(citation, "citation")
        item = json_copy(citation)
        check = {
            "status": "unconfirmed", "reasons": [], "source_allowed": False,
            "manifest_span": False, "local_bytes": False, "quoted_text": False,
            "semantic_support": "not_evaluated", "observed_at": _now(),
        }
        item["verification"] = check
        outcomes.append(item)
        try:
            _require(resolution.get("query_allowed") is True,
                     "source_resolution_blocked", "The source selection was not validated.")
            source_id = citation.get("source_id")
            _require(type(source_id) is str and source_id in sources,
                     "citation_source_not_selected", "Citation source was not in the selected IDs.")
            source = sources[source_id]
            check["source_allowed"] = True
            item["provenance"] = dict(source)
            _require(all(field in citation for field in ("path", "start_line", "end_line")),
                     "citation_span_missing", "Source IDs or opaque chunks do not establish code spans.")
            path = _relative(citation.get("path"))
            first, last = citation.get("start_line"), citation.get("end_line")
            _require(type(first) is int and type(last) is int and 1 <= first <= last
                     and last - first < 1000,
                     "citation_span_missing", "Citation needs bounded physical line coordinates.")
            quote = citation.get("quoted_text")
            _require(type(quote) is str and 0 < len(quote.encode("utf-8")) <= MAX_QUOTE_BYTES,
                     "citation_quote_missing", "Citation needs a bounded literal excerpt.")
            repository = citation.get("repo_identity", source["repo_identity"])
            matching_projects = [project for project in projects.values()
                                 if project["repo_identity"] == repository]
            _require(len(matching_projects) == 1, "citation_repository_ambiguous",
                     "Cited repository must identify one selected revision.")
            project = matching_projects[0]
            manifest, inventory = load(project)
            owner_manifest, _ = load(projects[source["project_id"]])
            entry = inventory.get(path)
            _require(entry is not None and entry["inclusion"] == "included",
                     "citation_file_not_exported", "Cited file body is outside the published inventory.")
            _require(last <= entry["line_count"],
                     "citation_invalid_lines", "Citation exceeds the original file.")
            local_key = (project["project_id"], path)
            if local_key not in local_files:
                local_files[local_key] = _source_lines(project, entry)
            lines = local_files[local_key]
            check["local_bytes"] = True
            matches: list[tuple[dict, str | None]] = []
            if project["project_id"] == source["project_id"]:
                for block in owner_manifest.get("evidence", []):
                    if (block["artifactKey"] == source["artifact_key"] and block["path"] == path
                            and block["first"] <= first <= last <= block["last"]):
                        matches.append((block, None))
            projection = owner_manifest.get("integrations", {})
            _object(projection, "integration projection")
            for group in ("facts", "relations", "diagnostics"):
                for record in _records(projection.get(group, []), "integration " + group):
                    for span in _records(_object(record, "integration record").get("evidence", []),
                                         "integration evidence"):
                        span = _object(span, "integration span")
                        if (span.get("repoIdentity") == repository and span.get("path") == path
                                and span.get("snapshotId") == project["snapshot_id"]
                                and span.get("commit") == project["commit"]
                                and span.get("rawSha256") == entry["raw_sha256"]
                                and type(span.get("first")) is int and type(span.get("last")) is int
                                and 1 <= span["first"] <= first <= last <= span["last"] <= len(lines)
                                and span.get("excerpt") == "\n".join(lines[span["first"] - 1:span["last"]])):
                            matches.append((span, _upstream_hash(span)))
            _require(bool(matches), "citation_span_not_published",
                     "No evidence in the selected source contains these original coordinates.")
            check["manifest_span"] = True
            matching = [(block, marker) for block, marker in matches
                        if _literal(lines, first, last, block) == quote]
            _require(bool(matching), "citation_excerpt_mismatch",
                     "The literal excerpt does not match the published original lines.")
            owner = projects[source["project_id"]]
            artifact = confined_path(workspace_root(Path(owner["manifest_file"]).parent),
                                     source["local_path"])
            marker = matching[0][1]
            needle = ("Evidência de integração: " + marker).encode() if marker else None
            artifact_key = (source["source_id"], marker)
            if artifact_key not in checked_artifacts:
                digest, size, present = _artifact_hash(
                    artifact, needle, limit=MAX_TOTAL_ARTIFACT_BYTES - artifact_bytes
                )
                artifact_bytes += size
                checked_artifacts[artifact_key] = (digest, present)
            digest, present = checked_artifacts[artifact_key]
            _require(digest == source["artifact_digest"] and present,
                     "citation_artifact_mismatch", "Canonical source part does not contain the evidence.")
            check["quoted_text"] = True
            check["status"] = "verified_coordinates"
            item["provenance"].update({
                "cited_project_id": project["project_id"], "cited_repo_identity": repository,
                "cited_commit": project["commit"], "cited_snapshot_id": project["snapshot_id"],
                "path": path, "start_line": first, "end_line": last,
            })
        except (GovernanceError, OSError, UnicodeError) as exc:
            check["reasons"].append(getattr(exc, "code", "citation_evidence_unavailable"))
    return outcomes


class SyncCatalog:
    """Translate sync evidence to a stable selection, keeping local paths private."""

    reference_kind = "notebooklm-source-v1"
    capabilities = frozenset({"revisions", "provenance", "verify"})
    identity = {"adapter": "notebooklm-codebase-sync", "contract_version": "1"}

    def __init__(self, settings: dict, base: Path):
        config = json_copy(settings)
        config.pop("adapter")

        def absolute(value: str) -> str:
            path = Path(_text(value, "catalog path")).expanduser()
            return str((path if path.is_absolute() else base / path).resolve())

        for name in ("state_file", "catalog_file", "publication_file"):
            if name in config:
                config[name] = absolute(config[name])
        projects = _object(config.get("projects"), "catalog projects")
        for entry in projects.values():
            _object(entry, "catalog project")
            for name in ("manifest_file", "checkout_root"):
                if name in entry:
                    entry[name] = absolute(entry[name])
        self.config = config
        self.config_digest = canonical_digest(config)
        self._observed: dict | None = None

    def resolve(self, project_ids: list[str], target_revisions: dict, mode: str) -> dict:
        raw = resolve_sources(self.config, project_ids, target_revisions, mode)
        self._observed = raw
        return {
            "query_allowed": raw["query_allowed"], "collection_ref": raw["notebook_id"],
            "mode": mode, "project_ids": raw["project_ids"], "source_ids": raw["source_ids"],
            "projects": [self._provenance(item) for item in raw["projects"]],
            "sources": [self._provenance(item) for item in raw["sources"]],
            "publication": raw["publication"], "diagnostics": raw["diagnostics"],
            "digest": raw["digest"],
        }

    @staticmethod
    def _provenance(item: dict) -> dict:
        fields = ("source_id", "project_id", "repo_identity", "branch", "commit", "snapshot_id",
                  "generation_id", "target_revision", "revision_match", "coverage", "cited_project_id",
                  "cited_repo_identity", "cited_commit", "cited_snapshot_id", "path", "start_line", "end_line")
        return {**{key: item[key] for key in fields if key in item},
                "observed_revision": item["commit"] or item["snapshot_id"]}

    def verify(self, citations: list[dict], selection: dict) -> list[dict]:
        if self._observed is None or self._observed["digest"] != selection["digest"]:
            raise GovernanceError("source_files_changed", "Recheck the frozen source selection")
        checked = verify_citations(citations, self._observed)
        for citation in checked:
            if "provenance" in citation:
                citation["provenance"] = self._provenance(citation["provenance"])
        return checked
