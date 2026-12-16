"""Content-addressed inert objects and one atomic index per operator runtime."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from aag.adapters.evidence.filesystem import read_bounded
from aag.adapters.storage.locking import WorkspaceLock
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.skills import check_digest


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise GovernanceError("invalid_skill_json", "Duplicate key")
    return result


def read_document(path: Path) -> dict:
    _direct(path, directory=False)
    try:
        data = json.loads(read_bounded(path).decode("utf-8"), object_pairs_hook=_unique)
        canonical_json(data)
        return data
    except (ValueError, RecursionError) as exc:
        raise GovernanceError("invalid_skill_json", "Expected bounded UTF-8 JSON object") from exc


def _direct(path: Path, *, directory: bool) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    regular = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else regular)):
        raise GovernanceError("unsafe_skill_storage", "Expected a direct local path")


def _publish(path: Path, content: bytes, *, immutable: bool = True) -> None:
    if len(content) > 1_048_576:
        raise GovernanceError("skill_storage_limit", "Library metadata exceeds 1 MiB")
    _direct(path, directory=False)
    if immutable and path.exists():
        if read_bounded(path) != content:
            raise GovernanceError("skill_integrity", "Existing content differs from its identity")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            stage.replace(path)
        finally:
            stage.unlink(missing_ok=True)


class SkillStorage:
    def __init__(self, state: Path):
        self.root = state / "skills"
        if any((p / ".git").exists() or (p / ".aag/project.yaml").exists()
               for p in (self.root, *self.root.parents)):
            raise GovernanceError("runtime_inside_workspace", "Choose state outside consumer checkouts")
        self.index = self.root / "catalog.json"
        self.objects = self.root / "objects"

    @contextmanager
    def transaction(self, *, snapshot=False):
        # All callers use the same cooperating process lock, including staging.
        for path in (self.root.parent, self.root, self.objects):
            _direct(path, directory=True)
        if self.root.resolve() != self.root.absolute() or any(
            p.casefold() in {".agents", ".claude", ".github", ".codex", ".copilot"}
            for p in self.root.parts
        ):
            raise GovernanceError("unsafe_skill_storage", "Choose a separate runtime root")
        if snapshot:
            _direct(self.index, directory=False)
            existed = self.index.exists()
            entries = read_document(self.index) if existed else {}
            before = canonical_digest(entries)
            try:
                yield entries
            except (KeyError, TypeError, AttributeError) as exc:
                raise GovernanceError("skill_integrity", "Invalid library metadata") from exc
            if self.index.exists() != existed or (existed and before != canonical_digest(read_document(self.index))):
                raise GovernanceError("skill_integrity", "Catalog changed during inspection")
            return
        lock = self.root / "catalog.lock"
        _direct(lock, directory=False)
        with WorkspaceLock(lock):
            self.objects.mkdir(exist_ok=True)
            _direct(self.index, directory=False)
            entries = read_document(self.index) if self.index.exists() else {}
            before = canonical_digest(entries)
            try:
                yield entries
            except (KeyError, TypeError, AttributeError) as exc:
                raise GovernanceError("skill_integrity", "Invalid library metadata") from exc
            if canonical_digest(entries) != before:
                _publish(self.index, canonical_json(entries).encode(), immutable=False)

    def save(self, manifest: dict, files: dict[str, bytes]) -> str:
        for data in files.values():
            _publish(self.objects / hashlib.sha256(data).hexdigest(), data)
        digest = canonical_digest(manifest)
        _publish(self.objects / (digest + ".json"), canonical_json(manifest).encode())
        return digest

    def manifest(self, digest: str) -> dict:
        check_digest(digest)
        data = read_document(self.objects / (digest + ".json"))
        if canonical_digest(data) != digest:
            raise GovernanceError("skill_integrity", "Manifest digest mismatch")
        return data

    def files(self, rows: list[dict]) -> dict[str, bytes]:
        result = {}
        for row in rows:
            if row["kind"] == "excluded":
                continue
            digest = row["sha256"]
            check_digest(digest)
            path = self.objects / digest
            _direct(path, directory=False)
            data = read_bounded(path)
            if len(data) != row["size"] or hashlib.sha256(data).hexdigest() != digest:
                raise GovernanceError("skill_integrity", "Resource digest mismatch")
            result[row["path"]] = data
        return result
