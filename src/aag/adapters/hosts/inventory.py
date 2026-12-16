"""Operator-recorded, content-addressed origins for managed host files only."""

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from aag.adapters.evidence.filesystem import sha256
from aag.adapters.storage.paths import RuntimePaths, directory_id, portable_path
from aag.contracts.distribution import VERSION
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.projections import classify
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, canonical_json

from .inspection import compare_two, direct_state, local_content, redirected

_PROTECTED = {".git", ".aag", ".agents", ".claude", ".github", ".codex", ".copilot"}
_ACTIONS = {
    "unchanged": "Keep the current file.",
    "local_only": "Keep the local customization.",
    "product_only": "Review the product change before replacing the file manually.",
    "converged": "Local and candidate already agree.",
    "conflict": "Preserve local content and reconcile manually, including any proposed removal.",
    "added": "Review the new file before installing it manually.",
    "removed": "Confirm removal and archive the old file manually if appropriate.",
    "local_missing": "Check whether the local omission was intentional.",
    "local_removed_product_changed": "Resolve local deletion versus product change manually.",
    "unsafe_path": "Inspect file type, links, permissions and size before comparing.",
}


def skills_root(target: str) -> str:
    return {"codex": ".agents/skills", "claude": ".claude/skills"}.get(target, ".github/skills")


def check_staging(paths: RuntimePaths, output: Path) -> None:
    stage = portable_path(output.expanduser().resolve())
    if set(stage.parts) & _PROTECTED or any(
        stage.is_relative_to(portable_path(path)) or portable_path(path).is_relative_to(stage)
        for path in (paths.state, paths.cache, paths.temporary, paths.logs)
    ):
        raise GovernanceError("staging_output_required", "Keep staging separate from protected and runtime paths")


def _binding(root: Path) -> str:
    path = root.expanduser().absolute()
    if (any(redirected(p) for p in (*reversed(path.parents), path)) or not path.is_dir()
            or {".git", ".aag"} & set(portable_path(path).parts)):
        raise GovernanceError("host_destination_unsafe", "Select an existing direct installation directory")
    identity = directory_id(path.stat())
    if not identity:
        raise GovernanceError("host_destination_unsafe", "No usable directory identity")
    return canonical_digest({"path": str(path.resolve()), "directory": identity})


def _publish(path: Path, data: bytes) -> None:
    """A complete immutable record becomes visible at once, including to readers without a lock."""
    if direct_state(path) == "unsafe":
        raise GovernanceError("host_inventory_unsafe", "Inspect the operator inventory directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            try:
                os.link(stage, path)
            except FileExistsError:
                if local_content(path) != ("present", data):
                    raise GovernanceError("host_inventory_conflict", "Existing inventory differs") from None
        finally:
            stage.unlink(missing_ok=True)


@dataclass(frozen=True)
class ProjectionHistory:
    paths: RuntimePaths
    workspace: Path | None
    ecosystem_id: str | None
    base: str | None
    register: bool = False

    def _scope(self) -> str:
        if self.workspace is not None:
            return _binding(self.workspace)
        return canonical_digest({"config": str(self.paths.config_file), "ecosystem": self.ecosystem_id})

    def _location(self, digest: str) -> Path:
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise GovernanceError("invalid_host_inventory", "Use the exact digest returned by host register")
        root = self.paths.state / "host-inventories"
        if (set(portable_path(root).parts) & _PROTECTED
                or any((p / ".git").exists() or (p / ".aag/project.yaml").exists() for p in (root, *root.parents))):
            raise GovernanceError("host_inventory_unsafe", "Keep operator inventories outside projects")
        return root / (digest + ".json")

    def load(self, target: str, destination: Path) -> dict:
        """Never consult a BASE or LOCAL bundle manifest, or take a path from the CLI as inventory."""
        binding = _binding(destination)
        state, data = local_content(self._location(self.base))
        if state != "present" or sha256(data) != self.base:
            raise GovernanceError("host_inventory_unavailable", "Expected an intact operator-registered inventory")
        try:
            doc = validate("host_inventory", json.loads(data))
            if (doc["target"] != target or doc["scope"] != self._scope() or doc["destination"] != binding
                    or canonical_digest(doc) != self.base):
                raise GovernanceError("host_inventory_mismatch", "Check host, scope, destination and inventory digest")
            for name in doc["files"]:
                validate_relative_target(name)
                if {".git", ".aag"} & set(name.lower().split("/")):
                    raise GovernanceError("host_inventory_unsafe", "Protected resource")
            return doc
        except (ValueError, RecursionError) as exc:
            raise GovernanceError("host_inventory_mismatch", "Check host, scope, destination and inventory digest") from exc

    def inspect(self, result: dict, report: dict, files: dict[str, str], destination: Path,
                executable: Path | None, tools: list[str]) -> dict:
        # 'files' were independently reconstructed and verified before this method.
        receipt = json.loads(files["bundle-manifest.json"])
        candidate = {name: digest for name, digest in receipt["generated_file_sha256"].items()
                     if name not in {"BUNDLE.md", "compatibility.json"}}
        target = report["target"]
        if self.register:
            options = {key: str(path) if path is not None else None for key, path in self.paths.launch_options().items()}
            doc = validate("host_inventory", {
                "schema_version": "1", "target": target, "distribution_version": VERSION, "pack": receipt["pack"],
                "scope": self._scope(), "destination": _binding(destination), "files": candidate,
                "bundle_digest": sha256(files["bundle-manifest.json"].encode()),
                "options": {**options, "executable": str(executable or "aag"), "tools": tools,
                            "host_version": report["host_version"], "os": report["os"]},
                "external": {s["skill_id"]: s["digest"] for s in receipt.get("external_skills", [])},
            })
            digest = canonical_digest(doc)
            _publish(self._location(digest), canonical_json(doc).encode())
            return validate("host_registration", {**result, "status": "registered", "inventory_digest": digest})
        try:
            origin = self.load(target, destination)
        except GovernanceError as exc:
            if exc.code not in {"host_inventory_unavailable", "host_inventory_mismatch"}:
                raise
            return compare_two(result, files, destination)
        local = destination.expanduser().absolute()
        changes = []
        for name in sorted(candidate.keys() | origin["files"].keys()):
            state, content = local_content(local / name)
            before = origin["files"].get(name)
            observed = sha256(content) if content is not None else None
            after = candidate.get(name)
            label = "unsafe_path" if state == "unsafe" else classify(before, observed, after)
            changes.append({"path": name, "classification": label, "guidance": _ACTIONS[label],
                            "base": before, "local": observed, "candidate": after})
        differs = any(row["classification"] not in {"unchanged", "converged"} for row in changes)
        return validate("host_comparison", {
            **result, "mode": "three_way", "inventory_digest": self.base, "files": changes,
            "status": "differences" if differs else "identical",
        })
