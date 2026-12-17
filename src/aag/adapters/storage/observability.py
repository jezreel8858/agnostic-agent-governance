"""Bounded optional local metrics. Operational evidence stays in SQLite."""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from statistics import median

from aag.adapters.storage.locking import WorkspaceLock
from aag.contracts.capabilities import GROUPS, tool_names
from aag.contracts.distribution import VERSION
from aag.domain.errors import GovernanceError

_OPERATIONS = set(tool_names(True)) | {
    "projects", "project.resolve", "ecosystem-plan.status", "evaluate", "prepare", "approve",
    "execute", "status", "reconcile", "resolve", "pending", "render", "host.verify", "host.diff",
    "task.prepare", "task.execute", "task.approve", "task.status", "task.inspect", "task.reconcile",
    "plan.list", "plan.status", "plan.register", "plan.record", "consultation.prepare",
    "consultation.status", "consultation.verify", "consultation.execute", "consultation.reconcile",
    "skills.import", "skills.list", "skills.inspect", "skills.approve", "skills.revoke",
    "skills.curate", "skills.verify-bundle", "skills.audit", "host.register", "next", "explain", "risk",
    *GROUPS["documents"], *GROUPS["parallel"],
    *(f"{kind}.{action}" for kind in ("memory", "spec") for action in (
        "propose", "inspect", "query", "current", "review", "accept", "replace", "withdraw",
        "revalidate", "export", "compare",
    )),
}
_RESULTS = {
    "ok", "passed", "error", "failed", "pending_approval", "ready", "running",
    "needs_reconciliation", "stale", "incomplete", "superseded", "succeeded",
    "prepared", "blocked", "completed", "rendered", "verified", "conflict",
    "current", "changed", "registered", "differences", "identical", "findings", "not_verified",
}
_CODES = {
    "plan_not_found", "plan_superseded", "task_not_found", "run_not_found", "invalid_contract",
    "unsupported_schema_version", "work_context_required", "inventory_conflict", "window_mismatch",
    "handoff_project_mismatch", "worktree_changed", "operator_required", "invalid_observation",
    "documents_disabled", "collaboration_disabled", "project_not_in_window", "reservation_stale",
    "workspace_busy", "workspace_unavailable", "workspace_identity_mismatch",
    "workspace_identity_required", "invalid_project_ref", "invalid_local_config", "stale",
    "task_approval_required", "task_inputs_changed", "approval_required", "needs_reconciliation",
    "approval_digest_mismatch", "invalid_project_config", "task_superseded", "operation_error",
    "skill_revoked", "storage_conflict", "ecosystem_changed", "other",
}
_CAP = 8_388_608


def _safe(entry: dict) -> dict:
    # Reconstruct events even on read. Never relay unknown fields from local logs.
    stamp = datetime.fromisoformat(entry["timestamp"])
    if (entry["operation"] not in _OPERATIONS or entry["interface"] not in {"cli", "mcp"}
            or entry["result"] not in _RESULTS or entry["code"] not in _CODES | {None}
            or not re.fullmatch("[0-9a-f]{32}", entry["correlation_id"])
            or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8}){1,3}", entry["version"])
            or any(type(entry[k]) is not int or not 0 <= entry[k] < 2**63 for k in ("duration_ns", "size"))):
        raise ValueError("Unsupported metric")
    return {"timestamp": stamp.isoformat(), **{key: entry[key] for key in (
        "operation", "interface", "correlation_id", "duration_ns", "size", "code", "result", "version",
    )}}


def _files(logs):
    paths = tuple(logs / filename for filename in ("events.jsonl", "events.previous.jsonl", "events.lock"))
    if any(p.resolve() != p.absolute() or p.is_symlink() or (
            p.exists() and (not p.is_file() or p.stat().st_nlink != 1)) for p in paths):
        raise GovernanceError("unsafe_log_path", "Choose local direct log files")
    return paths


def writer(logs: Path, settings: dict):
    options = settings.get("observability", {})
    if not options.get("enabled", False):
        return None
    return partial(_append, logs, options.get("max_bytes", 1_048_576))


def _append(logs, limit, **entry):
    if entry["code"] not in _CODES and entry["code"] is not None:
        entry["code"] = "other"
    if entry["result"] not in _RESULTS:
        entry["result"] = "ok"
    safe = _safe(dict(entry, version=VERSION, timestamp=datetime.now(timezone.utc).isoformat()))
    line = (json.dumps(safe, separators=(",", ":")) + "\n").encode()
    current, previous, lock = _files(logs)
    # Bound contention, including when a writer is suspended. Loss of a metric
    # is preferable to delaying a governed operation indefinitely.
    for attempt in range(5):
        try:
            with WorkspaceLock(lock):
                if previous.exists() and previous.stat().st_size > limit:
                    previous.unlink()
                if current.exists() and current.stat().st_size + len(line) > limit:
                    if current.stat().st_size <= limit:
                        current.replace(previous)
                    else:
                        current.unlink()
                with current.open("ab") as stream:
                    stream.write(line)
            return
        except GovernanceError as exc:
            if exc.code != "workspace_busy" or attempt == 4:
                return
            time.sleep(0.005)


def _read(logs):
    current, previous, _ = _files(logs)
    for path in (previous, current):
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            for raw in stream.read(_CAP).splitlines():
                if len(raw) > 1024:
                    continue
                try:
                    yield _safe(json.loads(raw))
                except (KeyError, TypeError, ValueError, RecursionError):
                    continue


def _summary(entries):
    durations = sorted(event["duration_ns"] for event in entries)
    errors = [event for event in entries if event["code"] is not None]
    return {"count": len(entries), "errors": len(errors),
            "operations": dict(Counter(e["operation"] for e in entries)),
            "outcomes": dict(Counter(e["result"] for e in entries)),
            "duration_ns": {"total": sum(durations), "median": median(durations) if durations else None,
                            "p95": durations[math.ceil(len(entries) * .95) - 1] if len(entries) >= 20 else None},
            "recent_errors": errors[-10:]}


def support(logs: Path, report: dict | None, output: Path | None) -> dict:
    summary = _summary(list(_read(logs)))
    if output is None:
        return summary
    result = {
        "schema_version": "1",
        "installation": {k: report["installation"][k] for k in ("version", "distribution", "python")},
        "configuration": {"runtime_source": report["paths"]["source"], "ecosystem": report["ecosystem"],
                          "mcp_tools": report["mcp_tools"]},
        "diagnosis": {"status": report["status"], "checks": [
            {"component": component, "code": code, "status": status, "count": count}
            for (component, code, status), count in sorted(Counter(
                (i["component"], i["code"], i["status"]) for i in report["items"]
            ).items())
        ]},
        "statistics": summary,
        "limitations": ["Local optional samples can be lost on contention, rotation or I/O failure.",
                        "Durations exclude transport. No native IDE validation or remote checks."],
    }
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")
    return {"status": "exported", "count": summary["count"]}
