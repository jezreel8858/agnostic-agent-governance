"""Opt-in local Git observations and operator-authorized worktree preparation."""

from __future__ import annotations

import os
import re
import shutil
import stat
from collections.abc import Callable
from concurrent.futures import CancelledError
from contextvars import ContextVar
from pathlib import Path
from threading import Event
from time import monotonic

from aag.adapters.git_process import run_git
from aag.adapters.storage.paths import directory_id, portable_path
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

_BASE = "refs/remotes/origin/develop"
_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_TIMEOUT = 30
_LIMIT = 1 << 20
# A binding belongs only to the current read and its copies in inventory workers.
read_stop: ContextVar[Event | None] = ContextVar("git_read_stop", default=None)


def check_read():
    stop = read_stop.get()
    if stop is not None and stop.is_set():
        raise CancelledError


def _git(root: Path, *args: str, missing_ok: bool = False) -> str:
    """No shell, inherited Git options, interactive prompts, hooks or lazy fetch."""
    deadline = monotonic() + _TIMEOUT
    executable = shutil.which("git.exe" if os.name == "nt" else "git")
    if (not executable or not Path(executable).is_absolute()
            or Path(executable).resolve().is_relative_to(root)):
        raise GovernanceError("git_unavailable", "Install Git to use worktrees")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
               GIT_ATTR_NOSYSTEM="1", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", LC_ALL="C")
    # The executable is a regular file, so no hook beneath this path can exist.
    command = [executable, "-C", str(root), "-c", f"core.hooksPath={executable}",
               "-c", "core.fsmonitor=false", "-c", "submodule.recurse=false",
               "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args]
    try:
        code, output = run_git(command, env, deadline=deadline, limit=_LIMIT, stop=read_stop.get())
    except OSError as exc:
        raise GovernanceError("git_unavailable", "Cannot run local Git") from exc
    if code != 0 and not (missing_ok and code == 1):
        raise GovernanceError("git_failed", f"Local git {args[0]} failed. Inspect the checkout")
    try:
        return output.decode("utf-8")
    except UnicodeError as exc:
        raise GovernanceError("git_encoding", "Use UTF-8 Git paths and references") from exc


def _content_settings(root: Path) -> None:
    # Both status and checkout may otherwise start clean/smudge/process drivers.
    names = _git(root, "config", "--null", "--name-only", "--list").lower().split("\0")
    if any(key.startswith(("filter.", "include.", "includeif.")) for key in names):
        raise GovernanceError("git_unsafe_config", "Inspect local Git filters and includes manually")


def _direct(path: Path) -> Path:
    if not path.is_absolute() or any(ord(c) < 32 for c in str(path)):
        raise GovernanceError("invalid_worktree_path", "Use an absolute local path")
    expected = Path(os.path.abspath(path))
    if path.resolve() != expected:
        raise GovernanceError("worktree_redirected", "Use a direct path without links")
    try:
        info = expected.lstat()
    except FileNotFoundError:
        return expected
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
        raise GovernanceError("worktree_redirected", "Linked Git metadata or workspace")
    return expected


def _line(path: Path) -> str:
    if not _direct(path).is_file():
        raise GovernanceError("invalid_git_link", "Missing regular Git metadata file")
    with path.open("rb") as stream:
        value = stream.read(8193).rstrip(b"\r\n")
    if not value or len(value) > 8192 or any(c < 32 for c in value):
        raise GovernanceError("invalid_git_link", "Invalid Git metadata")
    return value.decode("utf-8")


def _roots(path: Path) -> list[Path]:
    return [parent for parent in (path, *path.parents) if os.path.lexists(parent / ".git")]


def _same_path(expected: Path, actual: Path) -> bool:
    # Git may precompose Unicode on macOS. Never rely on normalized text alone.
    return expected == actual or (
        portable_path(expected) == portable_path(actual) and expected.samefile(actual)
    )


def _metadata(root: Path, guard: Callable[[Path], None] | None) -> tuple[Path, Path]:
    """Prove the forward and reverse links before asking Git to observe files."""
    def checked(path: Path) -> Path:
        if guard:
            guard(Path(os.path.abspath(path)))
        return _direct(path)

    marker = checked(root / ".git")
    if marker.is_dir():
        if os.path.lexists(marker / "commondir"):
            raise GovernanceError("invalid_git_link", "Unexpected common directory redirection")
        return marker, marker
    pointer = _line(marker)
    if not pointer.startswith("gitdir: "):
        raise GovernanceError("invalid_git_link", "Invalid worktree marker")
    git_dir = checked(root / pointer.removeprefix("gitdir: "))
    common = checked(git_dir / _line(git_dir / "commondir"))
    if (git_dir.parent != common / "worktrees" or common.name != ".git"
            or not _same_path(marker, checked(git_dir / _line(git_dir / "gitdir")))):
        raise GovernanceError("invalid_git_link", "Git worktree links do not match")
    return git_dir, common


def _identity(path: Path) -> str:
    identity = directory_id(path.stat())
    if identity is None:
        raise GovernanceError("workspace_identity_unavailable", "Cannot identify Git directory")
    return identity


def _workspace_id(root: Path, git_dir: Path) -> str:
    return canonical_digest({"root": _identity(root), "git": _identity(git_dir)})


def publication_checkout(path: Path, *, fallback: Path | None = None) -> tuple[Path, str | None]:
    """Find the same physical checkout as inspect_checkout, without a Git status or subprocess."""
    roots = _roots(_direct(path))
    if not roots:
        return fallback or path, None
    if len(roots) != 1:
        raise GovernanceError("nested_git_checkout", "Nested Git roots and submodules are unsupported")
    root = _direct(roots[0])
    git_dir, _ = _metadata(root, None)
    return root, _workspace_id(root, git_dir)


def inspect_checkout(path: Path, *, include_dirty: bool = True,
                     guard: Callable[[Path], None] | None = None) -> dict:
    """Inspect one directory or module. No recursive discovery or remote access."""
    try:
        location = _direct(path)
        if not location.is_dir():
            raise GovernanceError("missing_checkout", "Checkout is unavailable")
        roots = _roots(location)
        if not roots:
            raise GovernanceError("not_git_checkout", "No Git checkout here")
        if len(roots) > 1:
            raise GovernanceError("nested_git_checkout", "Nested Git roots and submodules are unsupported")
        root = _direct(roots[0])
        git_dir, common = _metadata(root, guard)
        head_file = _line(git_dir / "HEAD")
        branch = head_file.removeprefix("ref: refs/heads/") if head_file.startswith("ref: refs/heads/") else None
        observed = _git(root, "rev-parse", "--path-format=absolute", "--show-toplevel",
                        "--git-dir", "--git-common-dir", "--verify", "-q", "HEAD^{commit}",
                        missing_ok=True).splitlines()
        if (len(observed) not in (3, 4)
                or not all(_same_path(a, Path(b)) for a, b in zip((root, git_dir, common), observed))
                or (len(observed) == 4 and not _OID.fullmatch(observed[3]))):
            raise GovernanceError("invalid_git_link", "Git resolved a different root or directory")
        head = observed[3] if len(observed) == 4 else None
        if not branch and head_file != head:
            raise GovernanceError("invalid_git_link", "Git HEAD could not be resolved")
        dirty = None
        if include_dirty:
            _content_settings(root)
            dirty = bool(_git(root, "status", "--porcelain=v1", "-z", "--no-renames",
                              "--untracked-files=normal", "--ignore-submodules=dirty"))
        return {
            "root": str(root), "git_dir": str(git_dir), "common_dir": str(common),
            "repository_id": canonical_digest({"common": _identity(common)}),
            "workspace_id": _workspace_id(root, git_dir),
            "linked": git_dir != common, "branch": branch, "head": head, "dirty": dirty,
        }
    except (OSError, RuntimeError, UnicodeError) as exc:
        raise GovernanceError("invalid_git_link", "Cannot verify Git metadata") from exc


def _registrations(root: Path) -> list[dict]:
    output = _git(root, "worktree", "list", "--porcelain", "-z")
    return [dict(row.split(" ", 1) for row in entry.split("\0") if " " in row)
            for entry in output.split("\0\0") if entry]


def _exclusive_branch(current: dict) -> None:
    """Even a manually forced duplicate checkout must not share the branch."""
    root = Path(current["root"])
    branch = f'refs/heads/{current["branch"]}'.casefold()
    owners = [entry for entry in _registrations(root)
              if entry.get("branch", "").casefold() == branch]
    if (len(owners) != 1 or owners[0].get("HEAD") != current["head"]
            or portable_path(Path(owners[0].get("worktree", ""))) != portable_path(root)):
        raise GovernanceError("worktree_branch_conflict", "Verify branch and checkout ownership")


def validate_checkout(expected: dict, *, allow_head_change: bool = False,
                      include_dirty: bool = False) -> dict:
    # Edits are expected between calls. Only ask Git to scan files when needed.
    current = inspect_checkout(Path(expected["root"]), include_dirty=include_dirty)
    for key in ("root", "repository_id", "workspace_id", "git_dir", "common_dir", "linked"):
        if current[key] != expected[key]:
            raise GovernanceError("checkout_changed", f"Checkout {key} changed. Inspect the binding")
    if current["branch"] != expected["branch"]:
        raise GovernanceError("checkout_branch_changed", "Checkout branch changed. Inspect the binding")
    if current["head"] != expected["head"] and not (allow_head_change and current["head"]):
        raise GovernanceError("checkout_head_changed", "HEAD changed. Revalidate before continuing")
    if current["linked"] and current["branch"]:
        _exclusive_branch(current)
    return current


def _oid(value: str) -> str:
    if not isinstance(value, str) or not _OID.fullmatch(value):
        raise GovernanceError("invalid_git_revision", "Expected a complete commit ID")
    return value


def base_commit(source: dict) -> str:
    """Read the exact local tracking ref and its direct object in one Git call."""
    # Revision parsing can substitute a branch or tag. This pattern also lists descendants.
    refs = _git(Path(source["root"]), "for-each-ref",
                "--format=%(refname)%00%(objectname)%00%(objecttype)", _BASE)
    for row in refs.split("\n"):
        fields = row.rstrip("\r").split("\0")
        if fields[0] == _BASE:
            if len(fields) != 3 or fields[2] != "commit":
                raise GovernanceError("invalid_git_revision", f"Local {_BASE} must point directly to a commit")
            return _oid(fields[1])
    raise GovernanceError("missing_develop", f"Local {_BASE} is missing. Ask the operator to "
                          "refresh it with authorization before preparing a new worktree")


def merge_base(checkout: dict, base: str) -> str:
    result = _git(Path(checkout["root"]), "merge-base", "--all", _oid(base), _oid(checkout["head"]))
    return _oid(result.strip())


def adopt_worktree(source: dict, target: Path, *, allow_dirty: bool = False) -> dict:
    validate_checkout(source)
    current = inspect_checkout(target)
    if (not current["linked"] or Path(current["root"]) != target
            or current["repository_id"] != source["repository_id"]
            or current["workspace_id"] == source["workspace_id"]
            or not current["branch"] or not current["head"] or current["branch"] == source["branch"]):
        raise GovernanceError("invalid_worktree", "Select a distinct linked root and branch of this repository")
    if current["dirty"] and not allow_dirty:
        raise GovernanceError("dirty_worktree", "Inspect and explicitly admit local changes")
    _exclusive_branch(current)
    return current


def check_creation(source: dict, target: Path, branch: str, base: str) -> None:
    """Reject deterministic conflicts before reserving an intent and before the Git effect."""
    if (not isinstance(branch, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,127}", branch)
            or any(not segment or segment.startswith(".") or segment.endswith((".", ".lock"))
                   for segment in branch.split("/")) or ".." in branch):
        raise GovernanceError("invalid_worktree_branch", "Select a portable new branch name")
    root = Path(validate_checkout(source)["root"])
    try:
        if (_direct(target) != target or os.path.lexists(target) or _roots(target)):
            raise GovernanceError("worktree_collision", "Choose an unused path outside any checkout")
    except (OSError, RuntimeError) as exc:
        raise GovernanceError("invalid_worktree_path", "Cannot verify worktree path") from exc
    _content_settings(root)
    if any(portable_path(Path(row.get("worktree", ""))) == portable_path(target)
           for row in _registrations(root)):
        raise GovernanceError("worktree_collision", "Git already knows this path")
    occupied = _git(root, "for-each-ref", "--format=%(refname)", "refs/heads").splitlines()
    name = f"refs/heads/{branch}".casefold()
    if any(ref == name or ref.startswith(name + "/") or name.startswith(ref + "/")
           for ref in map(str.casefold, occupied)):
        raise GovernanceError("worktree_branch_conflict", "Choose a distinct unused branch")
    if _oid(base) != base_commit(source):
        raise GovernanceError("base_changed", "Check origin/develop before creating a worktree")


def create_worktree(source: dict, target: Path, branch: str, *, authorized: bool, base: str) -> dict:
    """Make a new branch only. Never force, clean up, repurpose or reset a checkout."""
    if authorized is not True:
        raise GovernanceError("worktree_authorization_required", "Operator authorization required")
    check_creation(source, target, branch, base)
    root = Path(source["root"])
    _git(root, "worktree", "add", "-b", branch, "--no-track", "--", str(target), base)
    current = adopt_worktree(source, target)
    if current["branch"] != branch or current["head"] != base:
        raise GovernanceError("checkout_changed", "Inspect the created worktree before adoption")
    return current


def changed_files(checkout: dict, base: str) -> list[str]:
    """Bounded advisory observation, including both sides of renames and untracked files."""
    root = Path(validate_checkout(checkout)["root"])
    _content_settings(root)
    tracked = _git(root, "diff", "--name-only", "--no-renames", "--no-ext-diff", "--no-textconv",
                   "--ignore-submodules=dirty", "-z", _oid(base), "--")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--")
    paths = set((tracked + untracked).split("\0")) - {""}
    if len(paths) > 2048:
        raise GovernanceError("git_output_limit", "More than 2048 changed paths")
    return sorted(paths)
