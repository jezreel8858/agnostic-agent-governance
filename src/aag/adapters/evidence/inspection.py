"""Local previews reconstructed only from digest-matching preimages."""

from difflib import unified_diff
from pathlib import Path

from aag.adapters.evidence.filesystem import confined_path, read_bounded, sha256
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest


def _difference(root: Path, change: dict, preimages) -> dict:
    name = change["path"]
    detail = {"path": name, "before_sha256": change["before_sha256"],
              "after_sha256": sha256(change["content"].encode())}
    try:
        path = confined_path(root, name, allow_missing=change["before_sha256"] is None)
        raw = read_bounded(path) if path.exists() else None
        if (sha256(raw) if raw is not None else None) != change["before_sha256"]:
            return {**detail, "status": "preimage_changed"}
        before = (raw or b"").decode()
        if preimages is not None and raw is not None and len(raw) <= 131072:
            preimages[name] = raw
        after = change["content"]
        if len(before) + len(after) > 131072 or before.count("\n") + after.count("\n") > 4000:
            return {**detail, "status": "diff_too_large"}
        lines = unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                             fromfile=name if raw is not None else "/dev/null", tofile=name)
        return {**detail, "status": "matched", "diff": "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
        )}
    except (OSError, GovernanceError, UnicodeError):
        return {**detail, "status": "diff_unavailable"}


def preview(root: Path, task: dict, project_id: str, *, preimages=None) -> dict:
    proposal = task["proposal"]
    if canonical_digest(proposal) != task["proposal_digest"]:
        raise GovernanceError("stored_task_mismatch", "Check the stored task proposal")
    changes, checks = [], []
    for operation in proposal["operations"]:
        parameters = operation["request"]["parameters"]
        if operation["role"] == "apply":
            changes.extend(_difference(root, change, preimages) for change in parameters["changes"])
        else:
            checks.append({**parameters, "inputs": operation["declared_inputs"]})
    current = task["current_verification"]
    return {"project_id": project_id, "objective": proposal["objective"],
            **{k: task[k] for k in ("task_id", "proposal_revision", "proposal_digest",
                                    "approval", "is_current", "status", "current_verification")},
            "changes": changes, "checks": checks, "inputs": proposal["input_manifest"],
            "inputs_changed": current["manifest"] != proposal["input_manifest"],
            "limitations": ["Local preview only. Review the full task and exact digest before CLI approval.",
                            "Only listed inputs are observed. Checks have the operator's OS permissions."]}
