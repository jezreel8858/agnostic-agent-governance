"""Physical boundaries and in-memory evidence for the optional Codex adapter."""

import os
import time
import tomllib
from hashlib import sha256
from pathlib import Path

from aag.adapters.lab.process import verify_codex_profile
from aag.adapters.storage.paths import direct, directory_id


def user_home():
    """Match dirs::home_dir used by Codex 0.179.0, independent of CODEX_HOME."""
    if os.name != "nt":
        import pwd

        return Path(os.environ.get("HOME") or pwd.getpwuid(os.getuid()).pw_dir)

    import ctypes
    from uuid import UUID

    profile = UUID("5e6c858f-0e22-4760-9afe-ea3317b67173").bytes_le
    resolve = ctypes.windll.shell32.SHGetKnownFolderPath
    pointer = ctypes.c_void_p
    resolve.argtypes = [pointer, ctypes.c_uint32, pointer, ctypes.POINTER(pointer)]
    resolve.restype = ctypes.c_long
    free = ctypes.windll.ole32.CoTaskMemFree
    free.argtypes = [pointer]
    free.restype = None
    result = pointer()
    try:
        if resolve(profile, 0, None, ctypes.byref(result)) != 0 or not result:
            raise ValueError("profile_unavailable")
        return Path(ctypes.wstring_at(result))
    finally:
        free(result)


def _document(raw, base, job):
    path = Path(raw)
    if (
        not base.is_absolute()
        or not path.is_absolute()
        or str(path) != raw
        or ".." in path.parts
        or not path.is_relative_to(base)
        or path.is_relative_to(job)
        or path.name != "SKILL.md"
        or path.parent == base
        or (
            os.name == "nt"
            and (
                len(path.drive) != 2
                or any(part.endswith((" ", ".")) or ":" in part for part in path.parts[1:])
            )
        )
    ):
        raise ValueError("invalid_origin")
    direct(path)
    origin = Path(*path.parts[: len(base.parts)])
    info = path.stat()
    identity = directory_id(info)
    if (
        not identity
        or not origin.samefile(base)
        or not path.is_file()
        or path.resolve(strict=True) != path
    ):
        raise ValueError("invalid_origin")
    # Stat only. The Lab never opens a skill document.
    return identity, info.st_size, info.st_mtime_ns


def _check_rules(rules, paths):
    if (
        not isinstance(rules, list)
        or len(rules) != len(paths)
        or any(set(rule) != {"path", "enabled"} or rule["enabled"] is not False for rule in rules)
        or {rule["path"] for rule in rules} != set(paths)
    ):
        raise ValueError("unexpected_rules")


def _rules(config, paths):
    if not paths:
        if direct(config, missing_ok=True):
            raise ValueError("unexpected_configuration")
        return None
    direct(config)
    before = directory_id(config.stat())
    with config.open("rb") as stream:
        if not before or directory_id(os.fstat(stream.fileno())) != before:
            raise ValueError("configuration_changed")
        # Bound TOML input by the authorized selectors, including escaped characters.
        limit = sum(128 + 12 * len(path) for path in paths)
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("unexpected_configuration")
    parsed = tomllib.loads(data.decode("utf-8"))
    rules = parsed["skills"]["config"]
    _check_rules(rules, paths)
    direct(config)
    if parsed != {"skills": {"config": rules}} or directory_id(config.stat()) != before:
        raise ValueError("unexpected_configuration")
    return before, sha256(data).digest()


def _summary(skills):
    origins = {}
    enabled = 0
    for skill in skills:
        scope = skill.scope.value
        if type(skill.enabled) is not bool or type(scope) is not str:
            raise ValueError("inventory_incomplete")
        enabled += int(skill.enabled)
        category = "plugin" if skill.plugin_id is not None else scope
        if category not in ("user", "admin", "repo", "system", "plugin"):
            category = "unknown"
        origins[category] = origins.get(category, 0) + 1
    return enabled, origins


class SkillIsolation:
    """One initialization pass. No paths or SDK fields escape in diagnostics."""

    def __init__(self, root, api_key, private_profile):
        self.root = root
        self.api_key = api_key
        self.profile = private_profile if api_key else None
        self.expected = None
        self.written = []
        self.config_id = None
        self.diagnostic = {}

    def check_profile(self, *, fresh=False, written=None):
        if not self.api_key:
            return
        self.diagnostic["reason"] = "profile_unverified"
        root = self.root
        home, temp = root / ".codex", root / "tmp"
        verify_codex_profile(root, self.profile)
        if (
            Path.cwd() != root
            or os.environ.get("CODEX_HOME") != str(home)
            or any(os.environ.get(k) != str(root) for k in ("HOME", "USERPROFILE"))
            or any(os.environ.get(k) != str(temp) for k in ("TEMP", "TMP", "TMPDIR"))
            or fresh
            and (any(home.iterdir()) or any(temp.iterdir()))
            or direct(home / "auth.json", missing_ok=True)
        ):
            raise ValueError("profile_unverified")
        config = home / "config.toml"
        if written is not None:
            self.diagnostic["reason"] = "disable_unconfirmed"
            self.config_id = _rules(config, [*self.written, written])
            self.written.append(written)
            self.diagnostic["disabled"] = len(self.written)
        elif _rules(config, self.written) != self.config_id:
            raise ValueError("configuration_changed")
        self.diagnostic.pop("reason")
        if time.monotonic() >= self.profile["deadline"]:
            raise TimeoutError

    def check_effective(self, effective):
        if self.api_key:
            self.diagnostic["reason"] = (
                "disable_unconfirmed" if self.written else "profile_unverified"
            )
            _check_rules(effective["skills"].get("config", []), self.written)
            self.diagnostic.pop("reason")

    def _entry(self, entries):
        report = self.diagnostic
        report["reason"] = "inventory_incomplete"
        if not isinstance(entries, list) or len(entries) != 1:
            raise ValueError
        entry = entries[0]
        if not isinstance(entry.skills, list) or not isinstance(entry.errors, list):
            raise ValueError
        if Path(entry.cwd) != self.root:
            report["reason"] = "cwd_mismatch"
            raise ValueError
        report["errors"] = len(entry.errors)
        if entry.errors:
            report["reason"] = "discovery_error"
            raise ValueError
        return entry.skills

    def classify(self, entries):
        skills = self._entry(entries)
        report = self.diagnostic
        count, origins = _summary(skills)
        initial = self.expected is None
        if initial:
            report.update(
                discovered=len(skills), initially_enabled=count, disabled=0, origins=origins
            )
        else:
            report["remaining"] = count
        documents = {}
        enabled = []
        report["reason"] = "origin_denied"
        base = user_home() / ".agents" / "skills" if skills else None
        for skill in skills:
            report["reason"] = "inventory_incomplete"
            raw = skill.path.root
            if type(raw) is not str:
                raise ValueError
            report["reason"] = "origin_denied"
            if skill.plugin_id is not None or skill.scope.value != "user":
                raise ValueError
            stamp = _document(raw, base, self.root.parent)
            report["reason"] = "inventory_incomplete"
            if (
                Path(raw) in documents
                or not isinstance(skill.name, str)
                or not isinstance(skill.description, str)
            ):
                raise ValueError
            documents[Path(raw)] = raw, stamp, skill.name, skill.description
            if skill.enabled:
                enabled.append(raw)
        if initial:
            self.expected = documents
            self.origin = base
            if not enabled:
                report["remaining"] = 0
        elif documents != self.expected:
            report["reason"] = "inventory_changed"
            raise ValueError
        report.pop("reason")
        return enabled

    def check_candidate(self, raw):
        """A later selector may have changed during an earlier stdio request."""
        self.diagnostic["reason"] = "inventory_changed"
        stamp = _document(raw, self.origin, self.root.parent)
        if stamp != self.expected[Path(raw)][1]:
            raise ValueError("inventory_changed")
        self.diagnostic.pop("reason")
