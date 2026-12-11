"""Portable logical-path validation. Physical containment belongs to the host."""

from __future__ import annotations

from .errors import GovernanceError

_RESERVED = {"con", "prn", "aux", "nul", "clock$", "conin$", "conout$"}
_RESERVED.update(f"{prefix}{digit}" for prefix in ("com", "lpt") for digit in "123456789¹²³")
_FORBIDDEN = frozenset('<>:"|?*\\')


def validate_relative_target(path: str) -> str:
    """Require an unambiguous relative POSIX spelling usable on supported OSes."""
    if type(path) is not str or not path or path.startswith("/"):
        raise GovernanceError("invalid_target_path", "Targets must be non-empty relative paths.")
    if any(character in _FORBIDDEN or ord(character) < 32 or ord(character) == 127 for character in path):
        raise GovernanceError("invalid_target_path", "Targets contain a separator, stream or character with ambiguous platform semantics.")
    try:
        path.encode("utf-8")
    except UnicodeError as exc:
        raise GovernanceError("invalid_target_path", "Targets must be valid UTF-8 text.") from exc
    for part in path.split("/"):
        if not part or part in {".", ".."} or part != part.strip() or part.endswith("."):
            raise GovernanceError("invalid_target_path", "Empty, traversal and trailing-dot or whitespace path components are not allowed.")
        if part.split(".", 1)[0].casefold() in _RESERVED:
            raise GovernanceError("invalid_target_path", "Windows device names cannot be used as portable targets.")
    return path


def is_protected_target(target: str, protected_paths: tuple[str, ...]) -> bool:
    """Match literal directory/file names everywhere, or explicit root-relative prefixes."""
    validate_relative_target(target)
    parts = tuple(part.casefold() for part in target.split("/"))
    for protected in protected_paths:
        validate_relative_target(protected)
        blocked = tuple(part.casefold() for part in protected.split("/"))
        if (len(blocked) == 1 and blocked[0] in parts) or parts[:len(blocked)] == blocked:
            return True
    return False
