"""Bounded, read-only IDE inventories. No implicit folder or build discovery."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from aag.adapters.evidence.filesystem import read_bounded
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError

from .descriptor import direct

MAX_FOLDERS = 128


def _jsonc(text: str) -> str:
    """Skip comments and final commas, never rewriting a quoted path or setting."""
    tokens = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\r\n]*|/\*.*?\*/|["/]', re.DOTALL)

    def strip(match: re.Match) -> str:
        value = match.group()
        if len(value) < 2:
            raise ValueError
        return value if value.startswith('"') else " "

    without_comments = tokens.sub(strip, text)
    return re.sub(r'"(?:[^"\\]|\\.)*"|,(?=\s*[\]}])',
                  lambda m: "" if m.group() == "," else m.group(), without_comments)


def _unique(pairs: list[tuple]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _file(source: str, inventory: Path | None, preview: bytes | None = None) -> tuple[list[dict], list[str]]:
    if inventory is None:
        raise GovernanceError("workspace_inventory_required", "Select an inventory file")
    path = Path(os.path.abspath(inventory))
    if preview is None:
        direct(path)
    try:
        text = (preview if preview is not None else read_bounded(path)).decode("utf-8-sig")
        data = json.loads(_jsonc(text) if source == "code-workspace" else text,
                          object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise GovernanceError("invalid_workspace_inventory", "Invalid JSON inventory") from exc
    issues = []
    if source == "inventory":
        validate("workspace_inventory", data)
        if not data["complete"]:
            issues.append("inventory_partial")
    if (not isinstance(data, dict) or not isinstance(data.get("folders"), list)
            or len(data["folders"]) > MAX_FOLDERS):
        raise GovernanceError("invalid_workspace_inventory", "Expected up to 128 folders")
    entries = []
    for item in data["folders"]:
        if not isinstance(item, dict) or "path" not in item or "uri" in item:
            issues.append("unsupported_workspace_folder")
            continue
        entries.append({"path": local_path(item["path"], path.parent),
                        "alias": item.get("alias") if source == "inventory" else None})
    return entries, issues


def local_path(value: str, base: Path | None = None) -> Path:
    if (not isinstance(value, str) or not value.strip() or len(value) > 4096
            or value.startswith(("//", "\\\\")) or "://" in value
            or any(c in "*?\x00\r\n" or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise GovernanceError("invalid_project_path", "Expected a local folder path")
    path = Path(value)
    if not path.is_absolute():
        if base is None or path.drive or path.root:
            raise GovernanceError("invalid_project_path", "Expected an unambiguous path")
        path = base / path
    if os.name == "nt" and any(
        ":" in part or part not in (".", "..") and part.endswith((" ", "."))
        for part in path.parts[1:]
    ):
        raise GovernanceError("invalid_project_path", "Ambiguous Windows path")
    # Only lexical normalization here. Access checks follow the operator's policy.
    return Path(os.path.abspath(path))


def collect(anchor: Path, source: str, admitted: dict[str, Path], inventory: Path | None,
            folders: list[Path] | None, jetbrains: dict | None, preview=None) -> tuple[list[dict], list[str]]:
    if source in {"inventory", "code-workspace"}:
        return _file(source, inventory, preview)
    if source == "registry":
        return [{"path": path} for path in {anchor, *admitted.values()}], []
    if source == "roots":
        if folders is None:
            raise GovernanceError("roots_unavailable", "Client does not advertise roots/list")
        if len(folders) > MAX_FOLDERS:
            raise GovernanceError("discovery_limit", "At most 128 folders")
        # The host may expose a strict subset. Never retire entries from roots/list alone.
        return [{"path": local_path(str(path))} for path in folders], ["roots_coverage_unknown"]
    if source == "jetbrains":
        from .jetbrains import query

        paths, issues = query(anchor, jetbrains, MAX_FOLDERS)
        entries = [{"path": local_path(path, anchor)} for path in paths]
        if inventory is not None:
            extra, gaps = _file("inventory", inventory)
            entries.extend(extra)
            issues.extend(gaps)
        return entries, issues
    raise GovernanceError("invalid_discovery_source", "Select an available workspace source")
