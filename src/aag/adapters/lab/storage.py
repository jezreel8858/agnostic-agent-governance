"""Private, resumable campaigns. Destruction is limited to matching physical objects."""

import json
import os
import re
import secrets
import stat
from hashlib import sha256

from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import direct, directory_id, private_path
from aag.contracts.validation import validate

ID = re.compile("[0-9a-f]{24}")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _atomic(path, data):
    direct(path, missing_ok=True)
    tmp = path.with_suffix("." + secrets.token_hex(8))
    try:
        with tmp.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=True, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read(path):
    direct(path)
    if path.stat().st_size > 32_000_000:
        raise ValueError("size_limit")
    return json.loads(path.read_bytes())


def read_report(path):
    report = validate("lab_report", _read(path))
    trials = {}
    for row in report["results"]:
        k = (row["id"], row["layer"], row["provider"], row["host"])
        trials[k] = trials.get(k, 0) + 1
        if row["trial"] != trials[k] or any(i != e["seq"] for i, e in enumerate(row["events"], 1)):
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

    def verify(self, identifier, cleaning=False):
        folder = self.folder(identifier)
        manifest = _read(folder / "ownership.json")
        if manifest["root"] != fingerprint(folder):
            raise ValueError("identity_changed")
        work = folder / "work"
        current = snapshot(work) if direct(work, missing_ok=True) else {}
        recorded = manifest["files"]
        if current != recorded and (
            not cleaning or any(recorded.get(k) != v for k, v in current.items())
        ):
            raise ValueError("resource_changed")
        return current

    def load(self, identifier):
        report = read_report(self.folder(identifier) / "report.json")
        if report["id"] != identifier:
            raise ValueError("identity_changed")
        return report

    def save(self, report):
        validate("lab_report", report)
        _atomic(self.folder(report["id"]) / "report.json", report)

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
        if not folder.exists():
            return
        report = self.load(identifier)
        records = self.verify(identifier, cleaning=True)
        work = folder / "work"
        remove_owned(work, records)
        self.resume(identifier)
        report["state"] = "cleaned"
        self.save(report)
        if purge:
            for name in ("ownership.json", "report.json"):
                direct(folder / name)
                (folder / name).unlink()
            folder.rmdir()
