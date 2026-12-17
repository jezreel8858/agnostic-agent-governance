"""Prepare a bounded edit for one private host entry. Never echo received settings."""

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
        key, offset = _DECODER.raw_decode(text, offset)
        begin = _SEPARATOR.match(text, offset).end()
        _, offset = _DECODER.raw_decode(text, begin)
        yield key, (begin, offset)


def _edit_json(text: str, group: str, name: str, entry: dict) -> str:
    # Insert one property or replace exactly one owned value. Keep all other bytes.
    start = text.index("{")
    fields = dict(_fields(text, start))
    if group in fields:
        start = fields[group][0]
        fields = dict(_fields(text, start))
        if name in fields:
            lo, hi = fields[name]
            return text[:lo] + json.dumps(entry, ensure_ascii=False) + text[hi:]
        key, value = name, entry
    else:
        key, value = group, {name: entry}
    end = max((hi for _, hi in fields.values()), default=start + 1)
    insert = (", " if fields else "") + json.dumps({key: value}, ensure_ascii=False)[1:-1]
    return text[:end] + insert + text[end:]


def _table(name: str, entry: dict, newline: str) -> str:
    return newline.join([
        f"[mcp_servers.{name}]",
        *(f"{k} = {json.dumps(entry[k], ensure_ascii=False)}" for k in ("command", "args")),
        "",
    ])


def _edit_toml(text: str, name: str, entry: dict, old: dict | None) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    table = _table(name, entry, newline)
    if old is None:
        return text + (newline if text and not text.endswith("\n") else "") + table
    previous = _table(name, old, newline)
    if text.count(previous) != 1:
        raise ValueError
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


def _merge(text: str, group: str, name: str, entry: dict, owned: bool, project: Path | None) -> str:
    data = _load(text, group)
    if project is not None and isinstance(data.get("projects"), dict):
        for root, value in data["projects"].items():
            if Path(root) == project and isinstance(value, dict):
                local = value.get("mcpServers", {})
                if not isinstance(local, dict) or name in local or any(_aag(v) for v in local.values()):
                    raise GovernanceError("mcp_scope_conflict", "Inspect the Claude local project.")
    servers = data.get(group, {})
    if _collision(servers, name, entry):
        raise GovernanceError("mcp_duplicate_server", "Inspect competing server definitions.")
    old = servers.get(name)
    if name in servers:
        if (not isinstance(old, dict) or not isinstance(old.get("command"), str)
                or not isinstance(old.get("args"), list)
                or not all(isinstance(arg, str) for arg in old["args"])):
            raise GovernanceError("mcp_invalid_arguments", "Repair the command and argument array.")
        if "url" in old or old.get("type", "stdio") not in ("stdio", "local"):
            raise GovernanceError("mcp_entry_conflict", "Review the transport in the host editor.")
        if all(old.get(key) == value for key, value in entry.items()):
            if old.get("enabled") is False or old.get("disabled") is True:
                raise GovernanceError("mcp_disabled", "Inspect host policy before enabling MCP.")
            return text
        # Ownership is recorded for a file, never inferred for every named
        # profile inside it. A competing AAG entry requires a manual update.
        if (not owned or old.keys() != entry.keys()
                or any(k != name and _aag(v) for k, v in servers.items())):
            reason = ("mcp_executable_changed" if old["command"] != entry["command"]
                      else "mcp_entry_conflict")
            raise GovernanceError(reason, "Review the existing launch settings in the host editor.")
    merged = (_edit_toml(text, name, entry, old) if group == "mcp_servers"
              else _edit_json(text, group, name, entry))
    if _load(merged, group) != {**data, group: {**servers, name: entry}}:
        raise ValueError
    return merged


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


def project_mcp(result, host: str, profile: str, workspace: Path, path: Path | None,
                command: str, args: list[str], tools: list[str], read, owned) -> None:
    if (not isinstance(command, str) or not Path(command).is_absolute()
            or not isinstance(args, list) or "mcp" not in args
            or any(not isinstance(v, str) or "${" in v or re.search(r"[\x00-\x1f\x7f]", v)
                   for v in (command, *args))):
        result.conflicts.append("mcp_invalid_arguments")
        return
    name = "aag" if profile == "default" else f"aag-{profile}"
    entry = {"command": command, "args": args}
    if host == "codex":
        group = "mcp_servers"
        snippet = _table(name, entry, "\n")
    else:
        group = "servers" if host == "copilot-jetbrains" else "mcpServers"
        if host != "copilot-jetbrains":
            entry["type"] = "local" if host == "copilot-cli" else "stdio"
        if host in {"copilot-cli", "copilot-vscode"}:
            entry["tools"] = tools
        snippet = json.dumps({group: {name: entry}}, ensure_ascii=False, indent=2)
    if path is None or path.suffix.lower() == ".jsonc":
        result.assisted["mcp"] = snippet
        result.diagnostics.append("mcp_editor_required")
        return
    try:
        for source, source_group in _other_sources(host, workspace):
            raw = read(source)
            if raw is None:
                continue
            other = _load(raw.decode("utf-8-sig"), source_group).get(source_group, {})
            if name in other or any(_aag(value) for value in other.values()):
                raise GovernanceError("mcp_scope_conflict", "Inspect project and user settings.")
        original = read(path)
        if original is None:
            output = (snippet.rstrip() + "\n").encode()
            _load(output.decode(), group)
        else:
            encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
            project = workspace if host == "claude" else None
            merged = _merge(original.decode(encoding), group, name, entry, owned(path), project)
            output = merged.encode(encoding)
        result.targets.append((path, output, "mcp"))
        if original != output:
            result.diagnostics.append("mcp_restart_required")
    except GovernanceError as error:
        if not error.code.startswith("mcp_"):
            raise
        result.assisted["mcp"] = snippet
        result.conflicts.append(error.code)
    except (ValueError, RecursionError):
        result.assisted["mcp"] = snippet
        result.diagnostics.append("mcp_editor_required")
