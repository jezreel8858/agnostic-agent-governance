"""Prepare a bounded edit for one private host entry. Never echo received settings."""

import hashlib
import json
import re
import tomllib
from pathlib import Path, PureWindowsPath

from aag.domain.errors import GovernanceError


def _object(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise GovernanceError("mcp_duplicate_key", "Resolve duplicate keys in the host editor.")
    return result


def _constant(_: str) -> None:
    raise ValueError


_DECODER = json.JSONDecoder(object_pairs_hook=_object, parse_constant=_constant)
_KEY = re.compile(r"[ \r\n\t,]*")
_SEPARATOR = re.compile(r"[ \r\n\t]*:[ \r\n\t]*")


def _fields(text: str, start: int):
    """Spans of values in a strict, already parsed JSON object, including escaped keys."""
    offset = start + 1
    while True:
        offset = _KEY.match(text, offset).end()
        if text[offset] == "}":
            return
        key_start = offset
        key, offset = _DECODER.raw_decode(text, offset)
        begin = _SEPARATOR.match(text, offset).end()
        _, offset = _DECODER.raw_decode(text, begin)
        yield key, (key_start, begin, offset)


def _edit_json(text: str, group: str, name: str, entry: dict) -> str:
    # Insert one property or replace exactly one owned value. Keep all other bytes.
    start = text.index("{")
    fields = dict(_fields(text, start))
    if group in fields:
        start = fields[group][1]
        fields = dict(_fields(text, start))
        if name in fields:
            _, lo, hi = fields[name]
            return text[:lo] + json.dumps(entry, ensure_ascii=False) + text[hi:]
        key, value = name, entry
    else:
        key, value = group, {name: entry}
    end = max((hi for _, _, hi in fields.values()), default=start + 1)
    insert = (", " if fields else "") + json.dumps({key: value}, ensure_ascii=False)[1:-1]
    return text[:end] + insert + text[end:]


def _table(name: str, entry: dict, newline: str) -> str:
    return newline.join([
        f"[mcp_servers.{name}]",
        *(f"{k} = {json.dumps(entry[k], ensure_ascii=False)}" for k in ("command", "args")),
        "",
    ])


def _find_table(text: str, name: str, entry: dict) -> str:
    # Edits outside this table can introduce a second newline convention.
    tables = [_table(name, entry, newline) for newline in ("\n", "\r\n")]
    if sum(text.count(t) for t in tables) != 1:
        raise ValueError
    return next(t for t in tables if t in text)


def _edit_toml(text: str, name: str, entry: dict, old: dict | None) -> str:
    previous = _find_table(text, name, old) if old is not None else None
    newline = "\r\n" if "\r\n" in (previous or text) else "\n"
    table = _table(name, entry, newline)
    if previous is None:
        return text + (newline if text and not text.endswith("\n") else "") + table
    return text.replace(previous, table, 1)


def _aag(entry) -> bool:
    if not isinstance(entry, dict) or not isinstance(entry.get("command"), str):
        return False
    args = entry.get("args")
    return (isinstance(args, list) and "mcp" in args
            and (PureWindowsPath(entry["command"]).stem.lower() == "aag"
                 or "aag" in args or "aag.interfaces.cli" in args))


def _load(text: str, group: str) -> dict:
    data = tomllib.loads(text) if group == "mcp_servers" else _DECODER.decode(text)
    if not isinstance(data, dict) or not isinstance(data.get(group, {}), dict):
        raise ValueError
    if any(key != group and key in data for key in ("mcpServers", "servers", "mcp_servers")):
        raise GovernanceError("mcp_format_mismatch", "Confirm the host and MCP settings surface.")
    return data


def _collision(servers: dict, name: str, entry: dict) -> bool:
    for key, value in servers.items():
        if key == name:
            continue
        if key.casefold() == name.casefold():
            return True
        if _aag(value):
            # Independently named AAG profiles may share one private file.
            if not re.fullmatch(r"aag(?:-[a-z][a-z0-9_-]{0,47})?", key):
                return True
            if value["args"] == entry["args"]:
                return True
    return False


def _compare(data: dict, group: str, name: str, entry: dict, project: Path | None):
    """Return a closed set of differences. Never include user-provided names or values."""
    if project is not None and isinstance(data.get("projects"), dict):
        for root, value in data["projects"].items():
            if Path(root) == project and isinstance(value, dict):
                local = value.get("mcpServers", {})
                if not isinstance(local, dict) or any(
                        k.casefold() == name.casefold() or _aag(v) for k, v in local.items()):
                    return "conflict", ["scope"], "mcp_scope_conflict"
    servers = data.get(group, {})
    if _collision(servers, name, entry):
        return "conflict", ["server"], "mcp_duplicate_server"
    if name not in servers:
        return "missing", ["entry"], None
    old = servers[name]
    if not isinstance(old, dict):
        return "conflict", ["entry"], "mcp_invalid_arguments"
    differences = sorted(k for k in entry if old.get(k) != entry[k])
    if old.get("enabled") is False or old.get("disabled") is True:
        return "disabled", sorted([*differences, "enabled"]), "mcp_disabled"
    if any(k in old and not isinstance(old[k], bool) for k in ("enabled", "disabled")):
        return "conflict", ["enabled"], "mcp_entry_conflict"
    if "url" in old or old.get("type", "stdio") not in ("stdio", "local"):
        return "conflict", ["type"], "mcp_entry_conflict"
    if (not isinstance(old.get("command"), str) or not isinstance(old.get("args"), list)
            or not all(isinstance(arg, str) for arg in old["args"])):
        return "conflict", differences, "mcp_invalid_arguments"
    if old.keys() - entry.keys() - {"enabled", "disabled", "type"}:
        return "conflict", ["entry"], "mcp_entry_conflict"
    if "type" not in entry and old.get("type", "stdio") != "stdio":
        return "conflict", ["type"], "mcp_entry_conflict"
    if differences:
        reason = "mcp_executable_changed" if "command" in differences else "mcp_entry_conflict"
        return "mismatch", differences, reason
    return "match", [], None


def _merge(text: str, data: dict, group: str, name: str, entry: dict) -> str:
    servers = data.get(group, {})
    old = servers.get(name)
    merged = (_edit_toml(text, name, entry, old) if group == "mcp_servers"
              else _edit_json(text, group, name, entry))
    if _load(merged, group) != {**data, group: {**servers, name: entry}}:
        raise ValueError
    return merged


def _check_managed(entry: dict) -> None:
    if (not isinstance(entry, dict) or set(entry) - {"command", "args", "type", "tools"}
            or not isinstance(entry.get("command"), str) or not isinstance(entry.get("args"), list)
            or "mcp" not in entry["args"] or entry.get("type", "stdio") not in ("stdio", "local")
            or not isinstance(entry.get("tools", []), list)
            or not all(isinstance(v, str) for v in (*entry["args"], *entry.get("tools", [])))):
        raise ValueError


def _entry_span(text: str, group: str, name: str, entry: dict) -> tuple[int, int]:
    _check_managed(entry)
    if group == "mcp_servers":
        table = _find_table(text, name, entry)
        start = text.index(table)
        return start, start + len(table)
    root = dict(_fields(text, text.index("{")))
    _, start, end = dict(_fields(text, root[group][1]))[name]
    return start, end


def _remove_field(text: str, fields: dict, key: str) -> str:
    keys = list(fields)
    i = keys.index(key)
    start, _, end = fields[key]
    if i:
        start = text.index(",", fields[keys[i - 1]][2], start)
    elif len(keys) > 1:
        end = text.index(",", end, fields[keys[1]][0]) + 1
    return text[:start] + text[end:]


def _undo_conflict():
    return GovernanceError("rollback_conflict", "Review the managed MCP entry in the host editor.")


def prepare_mcp_undo(before: bytes | None, after: bytes, name: str, *, toml: bool = False) -> dict:
    """Keep just the previous managed value and the fingerprint of its replacement."""
    try:
        text = after.decode("utf-8-sig")
        group = "mcp_servers" if toml else ("servers" if "servers" in _DECODER.decode(text)
                                            else "mcpServers")
        entry = _load(text, group)[group][name]
        start, end = _entry_span(text, group, name, entry)
        previous = (before or b"").decode("utf-8-sig")
        data = _load(previous, group) if before is not None else {}
        old = None
        if name in data.get(group, {}):
            lo, hi = _entry_span(previous, group, name, data[group][name])
            old = previous[lo:hi]
        undo = {
            "group": group, "name": name, "old": old, "created": before is None,
            "new_group": group not in data,
            "entry_hash": hashlib.sha256(text[start:end].encode()).hexdigest(),
            "after_hash": hashlib.sha256(after).hexdigest(),
            "separator": start - len(previous) if toml and old is None else 0,
        }
        if restore_mcp(after, undo) != before:
            raise ValueError
        return undo
    except (ValueError, KeyError, TypeError, RecursionError):
        raise _undo_conflict() from None


def restore_mcp(current: bytes, undo: dict) -> bytes | None:
    """Undo one entry in place, preserving later edits outside it, or refuse ambiguity."""
    try:
        if not isinstance(current, bytes) or not isinstance(undo, dict):
            raise ValueError
        encoding = "utf-8-sig" if current.startswith(b"\xef\xbb\xbf") else "utf-8"
        text = current.decode(encoding)
        group, name, old = undo["group"], undo["name"], undo["old"]
        if group not in ("servers", "mcpServers", "mcp_servers") or not re.fullmatch(
                r"aag(?:-[a-z][a-z0-9_-]{0,47})?", name):
            raise ValueError
        data = _load(text, group)
        servers = data[group]
        start, end = _entry_span(text, group, name, servers[name])
        if hashlib.sha256(text[start:end].encode()).hexdigest() != undo["entry_hash"]:
            raise ValueError
        unchanged = hashlib.sha256(current).hexdigest() == undo["after_hash"]
        if unchanged and undo["created"]:
            return None
        if old is not None:
            previous = (tomllib.loads(old)[group][name] if group == "mcp_servers"
                        else _DECODER.decode(old))
            _check_managed(previous)
            servers[name] = previous
            restored = text[:start] + old + text[end:]
        else:
            del servers[name]
            drop_group = undo["new_group"] and not servers
            if drop_group:
                del data[group]
            if group == "mcp_servers":
                # A separator may also be needed by a later user table.
                if unchanged:
                    start -= undo["separator"]
                restored = text[:start] + text[end:]
            else:
                root = dict(_fields(text, text.index("{")))
                if drop_group:
                    restored = _remove_field(text, root, group)
                else:
                    restored = _remove_field(text, dict(_fields(text, root[group][1])), name)
        if _load(restored, group) != data:
            raise ValueError
        return restored.encode(encoding)
    except (ValueError, KeyError, TypeError, RecursionError):
        raise _undo_conflict() from None


def _other_sources(host: str, workspace: Path) -> list[tuple[Path, str]]:
    if host == "codex":
        return [(workspace / ".codex/config.toml", "mcp_servers")]
    if host == "copilot-jetbrains":
        return []
    sources = [(workspace / ".mcp.json", "mcpServers")]
    if host == "copilot-cli":
        sources.append((workspace / ".github/mcp.json", "mcpServers"))
    if host == "copilot-vscode":
        sources.append((workspace / ".vscode/mcp.json", "servers"))
    return sources


def check_mcp_scope(host: str, workspace: Path, name: str, read) -> None:
    """Inspect competing settings through the same tracked reads as the private file."""
    for source, source_group in _other_sources(host, workspace):
        raw = read(source)
        if raw is None:
            continue
        try:
            other = _load(raw.decode("utf-8-sig"), source_group).get(source_group, {})
        except (ValueError, RecursionError):
            raise GovernanceError("mcp_scope_conflict", "Review project settings.") from None
        if any(k.casefold() == name.casefold() or _aag(v) for k, v in other.items()):
            raise GovernanceError("mcp_scope_conflict", "Inspect project and user settings.")


def server_name(profile: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", profile):
        raise GovernanceError("invalid_profile", "Use a short portable profile")
    return "aag" if profile == "default" else f"aag-{profile}"


def project_mcp(result, host: str, profile: str, workspace: Path, path: Path | None,
                command: str, args: list[str], tools: list[str], read, owned, *,
                surface: str | None = None) -> None:
    name = server_name(profile)
    check = result.mcp_check = {"status": "unknown_target", "entry": name, "differences": []}
    if surface is not None and (host != "copilot-vscode" or surface not in {"copilot-global", "vscode-local"}):
        raise GovernanceError("invalid_mcp_surface", "Confirm the VS Code MCP surface in the editor.")
    if host == "copilot-vscode":
        check["surface"] = surface or "unknown"
        if surface is None:
            # An override can point to either editor. Even a previously generated
            # mcpServers entry cannot establish which surface is actually active.
            result.diagnostics.extend(["mcp_surface_required", "mcp_editor_required"])
            return
    local = surface == "vscode-local"
    if (not isinstance(command, str) or not Path(command).is_absolute()
            or not isinstance(args, list) or "mcp" not in args
            or any(not isinstance(v, str) or "${" in v or re.search(r"[\x00-\x1f\x7f]", v)
                   for v in (command, *args))):
        check.update(status="conflict", differences=["entry"])
        result.conflicts.append("mcp_invalid_arguments")
        return
    entry = {"command": command, "args": args}
    if host == "codex":
        group = "mcp_servers"
        snippet = _table(name, entry, "\n")
    else:
        group = "servers" if host == "copilot-jetbrains" or local else "mcpServers"
        if group == "mcpServers":
            entry["type"] = "local" if host == "copilot-cli" else "stdio"
        if host == "copilot-cli" or surface == "copilot-global":
            entry["tools"] = tools
        snippet = json.dumps({group: {name: entry}}, ensure_ascii=False, indent=2)

    def assisted():
        result.assisted["mcp"] = snippet
        result.diagnostics.append("mcp_editor_required")

    if path is None:
        assisted()
        return
    try:
        check_mcp_scope(host, workspace, name, read)
        original = read(path)
        encoding = "utf-8-sig" if (original or b"").startswith(b"\xef\xbb\xbf") else "utf-8"
        text = (original or b"").decode(encoding)
        data = _load(text, group) if original is not None else {}
        project = workspace if host == "claude" else None
        status, differences, reason = _compare(data, group, name, entry, project)
        check.update(status=status, differences=differences)
        # A file-level owner cannot authorize replacing another profile's entry.
        servers = data.get(group, {})
        if reason and not (status == "mismatch" and owned(path)
                           and servers[name].keys() == entry.keys()
                           and not any(k != name and _aag(v) for k, v in servers.items())):
            result.conflicts.append(reason)
            assisted()
            return
        if status == "match":
            output = original
        elif local or path.suffix.lower() == ".jsonc":
            assisted()
            return
        elif original is None:
            output = (snippet.rstrip() + "\n").encode()
            _load(output.decode(), group)
        else:
            output = _merge(text, data, group, name, entry).encode(encoding)
        if original != output:
            # Prove reversibility while still planning, before any file can be touched.
            try:
                prepare_mcp_undo(original, output, name, toml=group == "mcp_servers")
            except GovernanceError:
                raise GovernanceError("mcp_entry_conflict", "Use the host editor.") from None
            result.mcp_proposal = snippet
            result.diagnostics.append("mcp_restart_required")
        result.targets.append((path, output, "mcp"))
    except GovernanceError as error:
        if not error.code.startswith("mcp_"):
            raise
        check.update(status="conflict",
                     differences=["scope" if error.code == "mcp_scope_conflict" else "format"])
        if host == "copilot-vscode" and error.code == "mcp_format_mismatch":
            result.diagnostics.append("mcp_editor_required")
        else:
            assisted()
        result.conflicts.append(error.code)
    except (ValueError, RecursionError):
        if check["status"] == "unknown_target":
            check.update(status="invalid_toml" if group == "mcp_servers" else "invalid_json",
                         differences=["format"])
        assisted()
