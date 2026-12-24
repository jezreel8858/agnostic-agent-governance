"""Personal bootstrap through the onboarding projections and reversible file journal."""

from collections.abc import Callable
from pathlib import Path

from aag.adapters.hosts.onboarding import personal_skills
from aag.adapters.storage.onboarding import OnboardingFiles, checked, digest, read_file, writable
from aag.adapters.storage.paths import portable_path, private_path
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.domain.work import require


def detect(user_home: Path) -> list[str]:
    """Hints for the chooser only. Never enumerate projects, run tools or select a host."""
    locations = {
        "copilot-jetbrains": ("AppData/Local/github-copilot/intellij", "AppData/Roaming/JetBrains"),
        "copilot-vscode": ("AppData/Roaming/Code", ".vscode/extensions"),
        "copilot-cli": (".copilot",),
        "codex": (".codex",),
        "claude": (".claude",),
    }
    result = []
    for host, hints in locations.items():
        for hint in hints:
            try:
                if checked(user_home / hint).is_dir():
                    result.append(host)
                    break
            except (GovernanceError, OSError):
                continue
    return result


def _journal(home):
    binding = canonical_digest({"standalone": str(portable_path(checked(home)))})
    return OnboardingFiles(home / "runtime/state", binding)


def _preview(files, home, user_home, hosts, previous):
    selected = sorted(set(hosts))
    result = personal_skills(selected, checked(user_home), files.read, files.owned, previous)
    resources = dict(previous)
    for path, data, kind in result.targets:
        require(not path.is_relative_to(home) and not home.is_relative_to(path),
                "unsafe_host_path", "Keep personal folders separate from the installation")
        if data != files.read(path):
            require(writable(path.parent), "host_unwritable", "Choose a writable personal skills directory")
        files.add(path, data, kind)
        if data is None:
            resources.pop(str(path), None)
        elif files.read(path) != data or files.owned(path):
            resources[str(path)] = digest(data)
    if files.targets:
        # Re-running with a different subset does not authorize unbinding omitted hosts.
        files.track_profile(retain=True)
    report = {
        "hosts": selected, "skills": result.skills, "files": list(map(str, files.targets)),
        "personal_status": result.personal_status,
        "resources": resources,
        "changes": [change["path"] for change in files.changes()],
        "conflicts": list(map(str, result.preserved)),
        "diagnostics": sorted(set(result.conflicts + result.diagnostics)),
    }
    report["digest"] = files.fingerprint(report, [home, user_home])
    return report


def plan(home: Path, user_home: Path, hosts: list[str], previous=()) -> dict:
    """Exclude whole conflicting skills and report them for assisted resolution."""
    return _preview(_journal(home), home, user_home, hosts, previous)


def apply(home: Path, user_home: Path, hosts: list[str], expected_digest: str,
          remember: Callable[[str], None], previous=()) -> str | None:
    """Record recovery in the installation transaction before any host effect."""
    files = _journal(home)
    with files.lock():
        preview = _preview(files, home, user_home, hosts, previous)
        require(preview["digest"] == expected_digest, "onboarding_changed", "Review a fresh skills preview")
        if not preview["changes"]:
            return None
        files.recheck()
        run_id = files.start(expected_digest)
        remember(run_id)
        for change in files.changes():
            files.write(change)
        files.verify_targets()
        files.finish("applied")
        return run_id


def rollback(home: Path, run_id: str, *, reconcile=False) -> tuple[list[str], list[str]]:
    files = _journal(home)
    with files.lock():
        return files.rollback(run_id, reconcile=reconcile)


def revert_version(home, runs, resources, *, preview):
    """Rehearse the full stack, then restore under the same lock used by onboarding."""
    files = _journal(home)
    message = ("Reversão incompleta. Preserve suas edições, confira os arquivos, seus vínculos "
               "e os backups originais. Restaure os recursos gerenciados e repita Reverter.")

    def check(projected):
        for name, expected in resources.items():
            path = private_path(checked(Path(name)))
            actual = projected[path][0] if path in projected else digest(read_file(path))
            require(actual == expected, "rollback_incomplete", message + " " + name)

    def rehearse():
        projected = {}
        for run in reversed(runs):
            _, conflicts = files.rollback(run, reconcile=True, preview=projected)
            require(not conflicts, "rollback_incomplete", message + " " + ", ".join(conflicts))
        check(projected)
        return sorted(map(str, projected))

    if preview:
        return rehearse()
    with files.lock():
        rehearse()
        for run in reversed(runs):
            _, conflicts = files.rollback(run, reconcile=True)
            require(not conflicts, "rollback_incomplete", message + " " + ", ".join(conflicts))
        check({})
