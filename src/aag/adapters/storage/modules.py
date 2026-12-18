"""Pinned local acquisition. Each body has one derived filename, never a caller path."""

import json
import stat
from pathlib import Path

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.modules import index
from aag.domain.work import require
from aag.packs import load_manifest
from aag.packs.modules import OFFICIAL, official_root

from .onboarding import checked, digest, read_file


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "module_collision", "Duplicate JSON key")
    return obj


def _read(path, kind, expected=None, *, packaged=False):
    try:
        if packaged:
            # Wheel installers may hardlink immutable cache files. Only allow
            # this for the pinned, fixed distribution tree, never for imports.
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and not (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "invalid_module", "Restore direct package files")
            with path.open("rb") as stream:
                raw = stream.read(262145)
        else:
            raw = read_file(path)
        require(raw and len(raw) <= (262144 if kind == "module_manifest" else 16384),
                "module_size", "Restore missing files or reduce module size")
        actual = digest(raw)
        require(expected is None or expected == actual, "module_changed",
                "Inspect and approve the new digest before use")
        return validate(kind, json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)), actual
    except GovernanceError:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise GovernanceError("invalid_module", "Use bounded local JSON files") from exc


class Library:
    def __init__(self, root, *, name=None, expected=None):
        self.root = checked(root)
        self.packaged = name in OFFICIAL and root == official_root(name) and expected == OFFICIAL[name]
        self.manifest, self.digest = _read(root / "manifest.json", "module_manifest", expected,
                                           packaged=self.packaged)
        self.name = self.manifest["id"]
        require(name == self.name if name else not self.name.startswith("aag-"),
                "module_collision", "Use a private namespace outside aag-*")
        self.resources = index(self.manifest, {s["id"] for s in load_manifest()["skills"]})

    def inspect(self):
        if self.name not in OFFICIAL:
            expected = {"manifest.json", *(key + ".json" for key in self.resources)}
            for entry in self.root.iterdir():
                require(entry.name in expected, "module_inventory", "Keep only declared JSON files")
                expected.remove(entry.name)
                checked(entry)
                require(not entry.is_dir(), "module_inventory", "No subdirectories")
            require(not expected, "module_inventory", "Restore missing resource files")
        return {key: self.body(key) for key in self.resources}

    def body(self, key):
        meta = self.resources[key]
        body, _ = _read(self.root / (key + ".json"), "module_resource", meta["digest"], packaged=self.packaged)
        require(body["id"] == key and body["kind"] == meta["kind"], "module_mismatch",
                "Check body identity against the index")
        if body["kind"] == "prompt":
            require(not set(body["required"]).intersection(body["optional"]), "module_parameters",
                    "Each parameter must have one definition")
        return body


def installed(name, imports):
    if name in OFFICIAL:
        return Library(official_root(name), name=name, expected=OFFICIAL[name])
    record = imports[name]
    return Library(Path(record["root"]), name=name, expected=record["digest"])
