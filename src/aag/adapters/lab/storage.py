"""Private, resumable campaigns. Destruction is limited to matching physical objects."""

import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
from contextlib import closing, suppress
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from aag.adapters.storage.coordination import Coordination
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import direct, directory_id, private_path
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.lab_history import ordered
from aag.domain.lab_review import valid_receipts

ID = re.compile("[0-9a-f]{24}")
MAX_JSON_BYTES = 32_000_000
PILOT_DB = re.compile(r"pilot-(?:intellij|vscode)/lab/A/home/runtime/state/coordination\.sqlite3")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _atomic(path, data, *, cleanup_root=None):
    direct(path, missing_ok=True)
    tmp = path.with_suffix("." + secrets.token_hex(8))
    try:
        with tmp.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=True, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        if cleanup_root is not None:
            if fingerprint(path.parent) != cleanup_root["."]:
                raise ValueError("identity_changed")
            if fingerprint(path) != cleanup_root[path.name]:
                raise ValueError("resource_changed")
            # Bind to the staged object. The destination may change right after replace.
            cleanup_root[path.name] = fingerprint(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read(path):
    direct(path)
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("size_limit")
    return json.loads(path.read_bytes())


def _check_reviews(report):
    for row in report["results"] + report.get("prerequisites", []):
        if not valid_receipts(row, report["id"]):
            raise ValueError("invalid_history")


def _opinions(report):
    return {
        (row["id"], row["provider"], row["trial"], key): row[key]
        for row in report["results"]
        for key in ("human_review", "shadow")
        if key in row
    }


def read_labels(path):
    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("invalid_labels")
        return dict(pairs)

    direct(path)
    if path.stat().st_size > 131072:
        raise ValueError("invalid_labels")
    value = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("invalid_labels")
    return value


def read_report(path):
    report = validate("lab_report", _read(path))
    _check_reviews(report)
    if not ordered(report["results"]):
        raise ValueError("invalid_history")
    return report


def fingerprint(path):
    direct(path)
    info = path.lstat()
    physical = directory_id(info)
    if not physical:
        raise ValueError("unverified_identity")
    if stat.S_ISDIR(info.st_mode):
        return [physical, None]
    with path.open("rb") as stream:
        from hashlib import file_digest

        return [physical, file_digest(stream, "sha256").hexdigest()]


def snapshot(root):
    records = {}

    def visit(path):
        identity = fingerprint(path)
        records[path.relative_to(root).as_posix()] = identity
        if identity[1] is None:
            for child in path.iterdir():
                visit(child)

    visit(root)
    return records


def remove_owned(work, records):
    # Iterate only the actual directory entries, never a path supplied by a manifest.
    for name in sorted(records, key=lambda n: (n != ".", n.count("/"), len(n)), reverse=True):
        path = work / name
        if fingerprint(path) != records[name]:
            raise ValueError("resource_changed")
        if records[name][1] is None:
            path.rmdir()
        else:
            if os.name == "nt" and not path.stat().st_mode & stat.S_IWRITE:
                path.chmod(stat.S_IWRITE)
            path.unlink()


def _cleanup_root(folder, expected=None):
    """Check the shallow campaign boundary without adopting unknown children."""
    root = {".": fingerprint(folder)}
    if root["."][1] is not None or (expected is not None and root["."] != expected["."]):
        raise ValueError("identity_changed")
    for entry in folder.iterdir():
        direct(entry)
        name = entry.name
        if name not in {"ownership.json", "report.json", "work", "cancel"}:
            raise ValueError("resource_changed")
        info = entry.lstat()
        if stat.S_ISDIR(info.st_mode) != (name == "work"):
            raise ValueError("resource_changed")
        if name != "work" and (
            info.st_size > (len(b"cancel") if name == "cancel" else MAX_JSON_BYTES)
            or (os.name == "nt" and not info.st_mode & stat.S_IWRITE)
        ):
            raise ValueError("resource_changed")
        root[name] = fingerprint(entry)
    if expected is None:
        if not {"report.json", "ownership.json"} <= root.keys():
            raise ValueError("resource_changed")
    elif root != expected:
        raise ValueError("resource_changed")
    return root


def _purge(folder, root):
    """Keep both small metadata files recoverable through the final rmdir."""
    removed = {}
    try:
        for name in ("ownership.json", "report.json"):
            _cleanup_root(folder, root)
            path = folder / name
            data = path.read_bytes()
            if fingerprint(path) != root[name] or sha256(data).hexdigest() != root[name][1]:
                raise ValueError("resource_changed")
            path.unlink()
            removed[name] = data
            del root[name]
        _cleanup_root(folder, root)
        folder.rmdir()
    except (OSError, ValueError, GovernanceError):
        # Best effort only. Never overwrite a concurrent entry or restore to a new root.
        for name, data in removed.items():
            if fingerprint(folder) != root["."]:
                raise ValueError("identity_changed") from None
            with suppress(FileExistsError), (folder / name).open("xb") as stream:
                stream.write(data)
        raise


def _c01_transition(work, name, recorded, current):
    """Verify one C01 removal by replaying the canonical write on a sealed pre-image."""
    if not PILOT_DB.fullmatch(name) or current[name][0] != recorded[name][0]:
        return False
    path = work / name
    folder = path.parents[3]
    initial = folder / "c01.initial"
    # Once accepted the recorded digest differs from the pre-image, closing the transition.
    if fingerprint(initial)[1] != recorded[name][1] or path.stat().st_size > 2_000_000:
        return False
    try:
        # The selection file can belong to the operator. Treat its name as inert data.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                return False
            (row,) = db.execute("SELECT data FROM windows WHERE window='pilot'").fetchall()
            inventory = json.loads(row[0])["inventory"]
        if (
            not isinstance(inventory, str)
            or not Path(inventory).is_absolute()
            or ".." in Path(inventory).parts
        ):
            return False
        if Path(inventory).is_relative_to(work) and Path(inventory) != folder / "c01.json":
            return False
        with TemporaryDirectory(dir=work.parent) as scratch:
            replay = Coordination(Path(scratch), window="pilot")
            shutil.copyfile(initial, replay.database)
            with replay.transaction() as db:
                (binding,) = db.execute(
                    "SELECT namespace FROM windows WHERE window='pilot'"
                ).fetchall()
            replay = Coordination(Path(scratch), binding[0], "pilot")
            before = replay.snapshot()
            generation = before.pop("generation")
            projects = before["projects"]
            if (
                before["anchor"] != str(folder / "repo-00")
                or len(projects) != 11
                or {v["alias"] for v in projects.values()} != {f"repo-{i:02}" for i in range(11)}
            ):
                return False
            (removed,) = [ref for ref, v in projects.items() if v["alias"] == "repo-01"]
            del projects[removed]
            before.get("modules", {}).pop(removed, None)
            before.update(source="inventory", inventory=inventory)
            if replay.publish(generation, before) != generation + 1:
                return False
            return (
                fingerprint(replay.database)[1] == current[name][1]
                and fingerprint(path) == current[name]
            )
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        return False


class Store:
    def __init__(self, path):
        self.home = private_path(path.absolute() / "lab")
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        direct(self.home)

    def lock(self):
        path = self.home / "operator.lock"
        direct(path, missing_ok=True)
        return WorkspaceLock(path)

    def folder(self, identifier):
        if not isinstance(identifier, str) or not ID.fullmatch(identifier):
            raise ValueError("invalid_campaign")
        folder = self.home / identifier
        direct(folder, missing_ok=True)
        return folder

    def latest(self):
        entries = [
            d
            for d in self.home.iterdir()
            if ID.fullmatch(d.name) and direct(d) and (d / "report.json").is_file()
        ]
        if not entries:
            raise ValueError("no_campaign")
        return max(entries, key=lambda d: (d / "report.json").stat().st_mtime_ns).name

    def create(self):
        identifier = secrets.token_hex(12)
        folder = self.folder(identifier)
        folder.mkdir(mode=0o700)
        (folder / "work").mkdir(mode=0o700)
        self.seal(identifier)
        return identifier

    def seal(self, identifier):
        folder = self.folder(identifier)
        _atomic(
            folder / "ownership.json",
            {"root": fingerprint(folder), "files": snapshot(folder / "work")},
        )

    def check_root(self, identifier):
        folder = self.folder(identifier)
        manifest = _read(folder / "ownership.json")
        if manifest["root"] != fingerprint(folder) or manifest["files"]["."] != fingerprint(
            folder / "work"
        ):
            raise ValueError("identity_changed")
        return manifest

    def start(self, identifier, target):
        manifest = self.check_root(identifier)
        identity = fingerprint(target)
        manifest["files"][target.name] = identity
        _atomic(self.folder(identifier) / "ownership.json", manifest)
        return identity

    def finish(self, identifier, target, identity, *, discard=False):
        manifest = self.check_root(identifier)
        if fingerprint(target) != identity or manifest["files"][target.name] != identity:
            raise ValueError("identity_changed")
        entries = snapshot(target)
        if discard:
            # Real providers can leave private session state even when a turn failed.
            # Delete only this worker's verified sandbox, preserving the campaign.
            remove_owned(target, entries)
            del manifest["files"][target.name]
            entries = {}
        for key, value in entries.items():
            if key != ".":
                manifest["files"][target.name + "/" + key] = value
        _atomic(self.folder(identifier) / "ownership.json", manifest)

    def bind(self, identifier, provider, account, billing):
        manifest = self.check_root(identifier)
        bindings = manifest.setdefault("identities", {})
        expected = digest([identifier, provider, account, billing])
        if provider in bindings:
            return bindings[provider] == expected
        bindings[provider] = expected
        _atomic(self.folder(identifier) / "ownership.json", manifest)
        return True

    def verify(self, identifier, *, cleanup_root=None):
        folder = self.folder(identifier)
        manifest = _read(folder / "ownership.json")
        if manifest["root"] != fingerprint(folder):
            raise ValueError("identity_changed")
        work = folder / "work"
        current = snapshot(work) if direct(work, missing_ok=True) else {}
        recorded = manifest["files"]
        if current.keys() - recorded.keys() or (
            cleanup_root is None and recorded.keys() - current.keys()
        ):
            raise ValueError("resource_changed")
        changed = [k for k in current if current[k] != recorded[k]]
        if changed:
            if current.keys() != recorded.keys() or not all(
                _c01_transition(work, name, recorded, current) for name in changed
            ):
                raise ValueError("resource_changed")
            for name in changed:
                recorded[name] = current[name]
            if cleanup_root is not None:
                _cleanup_root(folder, cleanup_root)
            _atomic(folder / "ownership.json", manifest, cleanup_root=cleanup_root)
        return current

    def transitioned(self, identifier, host):
        """Only verify can advance the sealed fingerprint beyond the initial image."""
        files = self.verify(identifier)
        prefix = f"pilot-{host}/lab/A/"
        initial = files.get(prefix + "c01.initial")
        current = files.get(prefix + "home/runtime/state/coordination.sqlite3")
        return bool(initial and current and initial[1] != current[1])

    def load(self, identifier):
        report = read_report(self.folder(identifier) / "report.json")
        if report["id"] != identifier:
            raise ValueError("identity_changed")
        return report

    def save(self, report, *, cleanup_root=None, reviews=False):
        validate("lab_report", report)
        _check_reviews(report)
        path = self.folder(report["id"]) / "report.json"
        previous = _opinions(_read(path)) if direct(path, missing_ok=True) else {}
        current = _opinions(report)
        if any(current.get(k) != v for k, v in previous.items()) or (
            not reviews and current != previous
        ):
            raise ValueError("invalid_history")
        _atomic(path, report, cleanup_root=cleanup_root)

    def stop(self, identifier):
        path = self.folder(identifier) / "cancel"
        if direct(path, missing_ok=True):
            if path.read_bytes() != b"cancel":
                raise ValueError("resource_changed")
            return True
        return False

    def cancel(self, identifier):
        if not self.stop(identifier):
            with (self.folder(identifier) / "cancel").open("xb") as f:
                f.write(b"cancel")

    def resume(self, identifier):
        if self.stop(identifier):
            (self.folder(identifier) / "cancel").unlink()

    def clean(self, identifier, purge=False):
        folder = self.folder(identifier)
        if not direct(folder, missing_ok=True):
            return
        root = _cleanup_root(folder)
        report = self.load(identifier)
        self.stop(identifier)
        records = self.verify(identifier, cleanup_root=root)
        _cleanup_root(folder, root)
        remove_owned(folder / "work", records)
        root.pop("work", None)
        _cleanup_root(folder, root)
        if "cancel" in root:
            self.resume(identifier)
            del root["cancel"]
            _cleanup_root(folder, root)
        report["state"] = "cleaned"
        self.save(report, cleanup_root=root)
        if purge:
            _purge(folder, root)
