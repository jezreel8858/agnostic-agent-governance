"""One deterministic guidance section, preserving the surrounding user document."""

import re
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.packs import skill_guidance

from .agents import copilot_guidance
from .inventory import skills_root

_MARKER = re.compile(r"<!-- AAG:(BEGIN|END)(?: ([a-z][a-z0-9_-]{0,47}))? -->")
_IMPORT = re.compile(r"^\s*@(?:\./)?AGENTS\.md\s*$", re.M)
_HEADING = "## Agnostic Agent Governance"


def _sections(text: str) -> dict[str, tuple[int, int]]:
    spans = {}
    start = None
    offset = 0
    for line in text.splitlines(keepends=True):
        value = line.rstrip("\r\n")
        if re.search(r"AAG\s*:\s*(BEGIN|END)", value, re.I):
            marker = _MARKER.fullmatch(value)
            if marker is None:
                raise ValueError
            kind, profile = marker.groups(default="default")
            if kind == "BEGIN" and start is None and profile not in spans:
                start = profile, offset
            elif kind == "END" and start is not None and start[0] == profile:
                spans[profile] = start[1], offset + len(value)
                start = None
            else:
                raise ValueError
        offset += len(line)
    if start is not None:
        raise ValueError
    return spans


def _edit(text: str, guidance: str, profile: str, owned: bool, *, personal: bool = True,
          tracked: bool = False) -> str:
    spans = _sections(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    body = f"{_HEADING}\n\n{guidance}".replace("\n", newline)
    if profile not in spans and spans:
        bodies = [text[lo:hi].partition("\n")[2].rpartition("\n")[0].rstrip("\r")
                  for lo, hi in spans.values()]
        if body in bodies:
            return text
        # A manual edit can remove the heading from a shared section. The
        # profile binding identifies it but never authorizes a replacement.
        if tracked or any(value.startswith(_HEADING + newline) for value in bodies):
            if not personal or not owned or len(spans) != 1:
                raise GovernanceError("instructions_modified", "Review the shared section.")
            profile = next(iter(spans))
    suffix = "" if profile == "default" else " " + profile
    block = newline.join((f"<!-- AAG:BEGIN{suffix} -->", body, f"<!-- AAG:END{suffix} -->"))
    if profile in spans:
        lo, hi = spans[profile]
        if text[lo:hi] == block:
            return text
        if not owned or len(spans) > 1:
            raise GovernanceError("instructions_modified", "Review the managed section.")
        return text[:lo] + block + text[hi:]
    separator = "" if not text or text.endswith(newline) else newline
    return text + separator + block + newline


def project_instructions(result, host: str, scope: str, profile: str, workspace: Path,
                         path: Path | None, read, owned, tracks, *, tools: list[str]) -> None:
    modules_only = set(tools) == {"module_read"}
    guidance = skill_guidance(scope, modules_only=True) if modules_only else skill_guidance(scope)
    if host == "copilot-jetbrains" and scope == "project":
        guidance += (
            " Prefer the named project skill. If it did not load, read its verified "
            f"`{skills_root(host)}/<name>/SKILL.md` for this project only."
        )
    if host.startswith("copilot-"):
        guidance += "\n\n" + copilot_guidance(host, modules="module_read" in tools, modules_only=modules_only)
    if path is None:
        result.assisted["instructions"] = _edit("", guidance, profile, False)
        result.diagnostics.append("instructions_editor_required")
        return
    try:
        original = read(path)
    except OSError:
        result.conflicts.append("instructions_unreadable")
        return
    raw = original or b""
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        text = raw.decode(encoding)
        if "\x00" in text:
            raise ValueError
        spans = _sections(text)
        check = result.instruction_check
        check["instructions_state"] = ("missing" if original is None else "empty" if not text.strip()
                                       else "absent")
        if scope == "project":
            # Project files must never expose an operator profile identifier.
            profile = "default"
        agents = workspace / "AGENTS.md"
        if host == "claude" and scope == "project" and path != agents:
            # Preserve an explicit import. Don't silently load a new source of
            # untrusted instructions if the operator already has a CLAUDE.md.
            inherited = read(agents)
            if inherited and (original is None or _IMPORT.search(text)):
                source = inherited.decode("utf-8-sig")
                if any(guidance in source[lo:hi] for lo, hi in _sections(source).values()):
                    if _IMPORT.search(text) and not spans:
                        check["instructions_state"] = "present"
                        result.targets.append((path, raw, "instructions"))
                        return
                    guidance = "@AGENTS.md"
                elif original is None:
                    guidance = "@AGENTS.md\n\n" + guidance
                elif _IMPORT.search(text) and spans:
                    # An existing import in the generated section belongs to it.
                    lo, hi = spans.get(profile, (0, 0))
                    if _IMPORT.search(text[lo:hi]):
                        guidance = "@AGENTS.md\n\n" + guidance
        if host.startswith("copilot-"):
            for source in (agents, workspace / "CLAUDE.md", workspace / ".github/copilot-instructions.md"):
                if source != path and (other := read(source)):
                    result.diagnostics.append("additional_instruction_source")
                    if b"AAG:BEGIN" in other or b"AAG projection;" in other:
                        result.diagnostics.append("existing_aag_guidance")
                        if not spans:
                            result.conflicts.append("instructions_scope_conflict")
                            return
        if spans:
            check["instructions_state"] = "modified"
        personal = scope == "user"
        tracked = personal and bool(spans) and profile not in spans and tracks(path)
        updated = _edit(text, guidance, profile, owned(path), personal=personal, tracked=tracked)
        if updated == text:
            check["instructions_state"] = "present"
        result.targets.append((path, updated.encode(encoding), "instructions"))
    except GovernanceError as error:
        if error.code != "instructions_modified":
            raise
        result.conflicts.append(error.code)
    except ValueError:
        if b"AAG:" in raw:
            result.instruction_check["instructions_state"] = "modified"
        result.conflicts.append("instructions_invalid")
