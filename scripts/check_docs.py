"""Check local Markdown file links; anchors and external URLs are not checked."""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

IGNORED_DIRECTORIES = {
    ".aag", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox",
    ".venv", "__pycache__", "build", "dist", "node_modules", "venv",
}
INLINE_LINK = re.compile(
    r"!?\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^\s)]+))"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(?:<([^>]+)>|(\S+))")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"(`+).*?\1")


@dataclass(frozen=True)
class LinkIssue:
    source: Path
    line: int
    target: str
    reason: str


def markdown_files(root: Path, paths: list[Path] | None = None) -> list[Path]:
    """Collect documentation without traversing generated or local runtime data."""
    collected: set[Path] = set()
    for candidate in paths or [root]:
        path = candidate if candidate.is_absolute() else root / candidate
        if path.is_file():
            if path.suffix.lower() == ".md":
                collected.add(path.resolve())
            continue
        if not path.is_dir():
            raise FileNotFoundError(path)
        for directory, directories, files in os.walk(path):
            directories[:] = sorted(set(directories) - IGNORED_DIRECTORIES)
            for name in files:
                if name.lower().endswith(".md"):
                    collected.add((Path(directory) / name).resolve())
    return sorted(collected)


def link_targets(text: str):
    """Yield inline targets and reference definitions outside fenced/inline code."""
    fence_character = None
    fence_length = 0
    for number, raw_line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(raw_line)
        if match:
            marker = match.group(1)
            if fence_character is None:
                fence_character, fence_length = marker[0], len(marker)
            elif marker[0] == fence_character and len(marker) >= fence_length:
                fence_character = None
            continue
        if fence_character is not None:
            continue
        line = INLINE_CODE.sub("", raw_line)
        for match in INLINE_LINK.finditer(line):
            yield number, match.group(1) or match.group(2)
        if match := REFERENCE_LINK.match(line):
            yield number, match.group(1) or match.group(2)


def check_file(source: Path, root: Path) -> list[LinkIssue]:
    root = root.resolve()
    issues = []
    for number, target in link_targets(source.read_text(encoding="utf-8")):
        try:
            parts = urlsplit(target)
        except ValueError:
            issues.append(LinkIssue(source, number, target, "invalid link target"))
            continue
        if parts.scheme or parts.netloc or not parts.path:
            continue
        destination = (source.parent / unquote(parts.path)).resolve()
        if not destination.is_relative_to(root):
            reason = "local link leaves the repository"
        elif not destination.exists():
            reason = "local destination does not exist"
        else:
            continue
        issues.append(LinkIssue(source, number, target, reason))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="*", help="Markdown files or directories")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        files = markdown_files(root, args.paths)
        issues = [issue for source in files for issue in check_file(source, root)]
    except (OSError, UnicodeError) as error:
        print(f"Documentation check failed: {error}", file=sys.stderr)
        return 1
    for issue in issues:
        print(
            f"{issue.source}:{issue.line}: {issue.reason}: {issue.target}",
            file=sys.stderr,
        )
    if issues:
        return 1
    print(
        f"Checked {len(files)} Markdown files: local file links are valid. "
        "Anchors and external URLs are not checked."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
