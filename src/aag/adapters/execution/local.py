"""Reference effects: bounded reads, guarded text replacement and named checks.

Only structured file operations are path guarded. Subprocesses inherit the
operator's OS permissions; argv matching is not process sandboxing.
"""

from __future__ import annotations

import os
import platform
import stat
import subprocess
import tempfile
from pathlib import Path

from aag.adapters.evidence.filesystem import (
    MAX_FILE_BYTES,
    confined_path,
    observe,
    read_bounded,
    sha256,
)
from aag.contracts.distribution import VERSION
from aag.domain.errors import GovernanceError
from aag.domain.models import HostCapabilities, OperationRequest

EXECUTION_SOURCE = "reference_executor"
RECONCILIATION_SOURCE = "filesystem_observation"


def capabilities() -> HostCapabilities:
    return HostCapabilities.from_dict({
        "schema_version": "1", "host": "aag-reference", "surface": "local-cli-mcp",
        "version": VERSION, "platform": platform.system().lower(),
        "capabilities": ["workspace.read", "workspace.write", "process.execute"],
        "controls": ["target_scope", "preimage_digest", "result_observation", "command_allowlist"],
        "evidence_level": "reference",
    })


def validate_operation(root: Path, request: OperationRequest, *,
                       prospective_targets: frozenset[str] = frozenset()) -> None:
    expected_effect = {"workspace.read": "read", "workspace.write": "write",
                       "process.execute": "execute"}.get(request.capability)
    if expected_effect != request.effect:
        raise GovernanceError("capability_effect_mismatch", request.capability)
    params = request.parameters
    if request.effect == "read":
        if params:
            raise GovernanceError("invalid_operation_parameters", "Read accepts no parameters")
        for target in request.targets:
            # Only guided preflight supplies prospective read targets. Prepared
            # operations still require every leaf and all parents to exist.
            confined_path(root, target, allow_missing=target in prospective_targets)
    elif request.effect == "write":
        if set(params) != {"changes"} or not isinstance(params["changes"], list):
            raise GovernanceError("invalid_operation_parameters", "Write requires changes")
        changes = params["changes"]
        if not changes or len(changes) > 32:
            raise GovernanceError("invalid_operation_parameters", "Provide 1 to 32 changes")
        paths = []
        for change in changes:
            if not isinstance(change, dict) or set(change) != {"path", "before_sha256", "content"}:
                raise GovernanceError("invalid_change", "Expected path, before_sha256 and content")
            path, before, content = change["path"], change["before_sha256"], change["content"]
            if not isinstance(path, str) or not isinstance(content, str):
                raise GovernanceError("invalid_change", "Path and content must be strings")
            if before is not None and (
                not isinstance(before, str) or len(before) != 64
                or any(c not in "0123456789abcdef" for c in before)
            ):
                raise GovernanceError("invalid_change", "before_sha256 must be lowercase SHA256 or null")
            if len(content.encode("utf-8")) > MAX_FILE_BYTES:
                raise GovernanceError("target_too_large", path)
            confined_path(root, path, allow_missing=before is None)
            paths.append(path)
        if len(set(paths)) != len(paths) or set(paths) != set(request.targets):
            raise GovernanceError("change_scope_mismatch", "Changes must match targets exactly")
    elif request.effect == "execute":
        if set(params) != {"check", "argv", "timeout_seconds", "configuration_digest"}:
            raise GovernanceError("invalid_operation_parameters", "Use a configured named check")
        if (not isinstance(params["argv"], list) or not params["argv"]
                or not all(isinstance(arg, str) and arg and "\x00" not in arg
                           for arg in params["argv"])):
            raise GovernanceError("invalid_command", "Check argv must be nonempty strings")
        for target in request.targets:
            confined_path(root, target, allow_missing=target in prospective_targets)


def _preflight_changes(root: Path, request: OperationRequest) -> list[tuple[Path, bytes, int]]:
    prepared = []
    for change in request.parameters["changes"]:
        path = confined_path(root, change["path"], allow_missing=change["before_sha256"] is None)
        if path.exists():
            before = sha256(read_bounded(path))
            mode = stat.S_IMODE(path.stat().st_mode)
        else:
            before, mode = None, 0o600
        if before != change["before_sha256"]:
            raise GovernanceError("preimage_mismatch", change["path"])
        prepared.append((path, change["content"].encode("utf-8"), mode))
    return prepared


def execute(root: Path, request: OperationRequest, temporary: Path) -> dict:
    validate_operation(root, request)
    if request.effect == "read":
        return {"schema_version": "1", "outcome": "succeeded", "evidence": observe(root, request.targets, include_content=True),
                "verification": {"kind": "file_observation", "semantic_review": False}}
    if request.effect == "write":
        changes = _preflight_changes(root, request)
        for index, (path, content, mode) in enumerate(changes):
            scratch = None
            try:
                with tempfile.NamedTemporaryFile(prefix=".aag-write-", dir=path.parent,
                                                 delete=False) as stream:
                    scratch = Path(stream.name)
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(scratch, mode)
                # Recheck the path immediately before replacement; no hostile-parent-race claim.
                confined_path(root, path.relative_to(root).as_posix(), allow_missing=True)
                current = sha256(read_bounded(path)) if path.exists() else None
                if current != request.parameters["changes"][index]["before_sha256"]:
                    raise GovernanceError("preimage_mismatch", path.relative_to(root).as_posix())
                if request.parameters["changes"][index]["before_sha256"] is None:
                    # O_EXCL prevents a concurrent creator from being overwritten. A crash
                    # during this new-file write can leave partial bytes, requiring reconciliation.
                    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
                    descriptor = os.open(path, flags, mode)
                    with os.fdopen(descriptor, "wb") as destination:
                        destination.write(content)
                        destination.flush()
                        os.fsync(destination.fileno())
                else:
                    scratch.replace(path)
            finally:
                if scratch is not None:
                    scratch.unlink(missing_ok=True)
        evidence = observe(root, request.targets)
        wanted = {c["path"]: sha256(c["content"].encode("utf-8"))
                  for c in request.parameters["changes"]}
        if any(item["sha256"] != wanted[item["path"]] for item in evidence):
            raise GovernanceError("readback_mismatch", "Applied content differs from approved content")
        return {"schema_version": "1", "outcome": "succeeded", "evidence": evidence,
                "verification": {"kind": "content_sha256", "semantic_review": False,
                                 "tests_executed": False}}
    if request.effect == "execute":
        params = request.parameters
        # Files bound memory use; trusted commands can still consume disk or other OS resources.
        with tempfile.TemporaryFile(dir=temporary) as output:
            try:
                completed = subprocess.run(
                    params["argv"], cwd=root, stdin=subprocess.DEVNULL, stdout=output,
                    stderr=subprocess.STDOUT, timeout=params["timeout_seconds"], check=False,
                    shell=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise GovernanceError("command_timed_out", "Command effects require reconciliation") from exc
            output.seek(0)
            captured = output.read(65_537)
        return {
            "schema_version": "1",
            "outcome": "succeeded" if completed.returncode == 0 else "failed",
            "evidence": [{"kind": "command_result", "check": params["check"],
                          "argv": params["argv"], "exit_code": completed.returncode,
                          "output": captured[:65_536].decode("utf-8", errors="replace"),
                          "output_truncated": len(captured) > 65_536}],
            "verification": {"kind": "named_check", "process_sandbox": False},
        }
    raise GovernanceError("unsupported_operation", request.capability)


def reconcile(root: Path, request: OperationRequest) -> dict:
    """Observe a write's actual bytes; never replay an uncertain external effect."""
    if request.effect != "write":
        return {"schema_version": "1", "outcome": "unknown", "reason": "operator_reconciliation_required"}
    states, evidence = [], []
    for change in request.parameters["changes"]:
        path = confined_path(root, change["path"], allow_missing=True)
        current = sha256(read_bounded(path)) if path.exists() else None
        after = sha256(change["content"].encode("utf-8"))
        evidence.append({"path": change["path"], "sha256": current})
        states.append("after" if current == after else "before" if current == change["before_sha256"]
                      else "other")
    if all(state == "after" for state in states):
        return {"schema_version": "1", "outcome": "succeeded", "evidence": evidence,
                "verification": {"kind": "reconciled_content_sha256", "tests_executed": False}}
    if all(state == "before" for state in states):
        return {"schema_version": "1", "outcome": "failed", "evidence": evidence, "reason": "no_change_observed"}
    return {"schema_version": "1", "outcome": "unknown", "evidence": evidence, "reason": "partial_or_divergent_effect"}
