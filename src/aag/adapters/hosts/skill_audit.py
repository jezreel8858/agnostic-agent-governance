"""Read only registered skill directories. Never discover or execute third-party guidance."""

import os
from pathlib import Path

from aag.adapters.evidence.filesystem import sha256
from aag.domain.serialization import canonical_digest
from aag.domain.skill_audit import SkillAudit

from .inspection import local_content, redirected
from .inventory import skills_root


def _extra(root: Path, expected: dict) -> str | None:
    directories = {}
    for name in expected:
        path = Path(name)
        for parent in path.parents:
            directories.setdefault(parent, set()).add(path.name)
            path = parent
    for parent, names in directories.items():
        path = root / parent
        try:
            if any(redirected(p) for p in (*reversed(path.parents), path)):
                return "unsafe_path"
            if not path.exists():
                continue
            if not path.is_dir():
                return "unsafe_path"
            with os.scandir(path) as entries:
                for item in entries:
                    if item.name not in names:
                        return "unsafe_path" if redirected(Path(item.path)) else "unpermitted_resource"
        except OSError:
            return "unsafe_path"
    return None


def inspect_copies(report: SkillAudit, destination: Path, inventory: dict) -> None:
    """All names and expected hashes come from the operator's registered inventory."""
    prefix = skills_root(inventory["target"]) + "/"
    groups = {}
    for path, expected in inventory["files"].items():
        if path.startswith(prefix):
            skill, _, resource = path[len(prefix):].partition("/")
            groups.setdefault(skill, {})[resource] = expected
    for name, expected in sorted(groups.items()):
        root = destination.expanduser().absolute() / prefix / name
        external = name in inventory["external"]
        digest = inventory["external"].get(name) or canonical_digest(expected)
        present, issues = {}, set()
        for resource, expected_hash in sorted(expected.items()):
            state, content = local_content(root / resource)
            if state == "unsafe":
                issues.add("unsafe_path")
            elif state == "missing":
                is_ref = resource.endswith(".md") and resource != "SKILL.md"
                issues.add("missing_reference" if is_ref else "missing_file")
            else:
                present[resource] = content
                if sha256(content) != expected_hash:
                    issues.add("modified_file")
        extra = _extra(root, expected)
        if extra:
            issues.add(extra)
        status = report.installed(name, digest, external, bool(present))
        for rule in sorted(issues):
            report.flag(name, digest, status, rule, "Resource differs from the verified projection.",
                        "Inspect the registered skill directory manually. Preserve local edits before replacement.")
        if external and issues and present:
            report.scan_local(name, digest, status, present)
