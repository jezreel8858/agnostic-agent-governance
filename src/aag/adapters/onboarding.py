"""Observe the invoking installation and stage only lossless operator TOML edits."""

import importlib.util
import json
import os
import platform
import re
import shutil
import sys
from pathlib import Path

from aag.adapters.installation import installation_origin
from aag.adapters.storage.onboarding import checked, digest, read_file, writable
from aag.adapters.storage.paths import config_location, parse_settings, private_path, runtime_paths
from aag.adapters.storage.preflight import inspect_pack
from aag.contracts.capabilities import groups, tool_names
from aag.contracts.distribution import invocation, provenance
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.work import require


def _configuration(raw, runtime, ecosystem, intent=None):
    settings = parse_settings(raw or b"")
    requested = ["parallel"]
    if intent == "parallel":
        requested.extend(("collaboration", "tasks"))
    if ecosystem:
        requested.append("ecosystem")
    missing = [c for c in requested if c not in groups(settings)]
    if raw is None:
        text = "runtime_dir = " + json.dumps(str(runtime), ensure_ascii=False) + "\n" if runtime else ""
    else:
        text = raw.decode("utf-8")
    if not missing:
        return raw, settings
    nl = "\r\n" if "\r\n" in text else "\n"
    # Preserve all other tables, comments and the exact pre-existing set of capabilities.
    caps = [*groups(settings), *missing]
    if "mcp" not in settings:
        if raw is None:
            caps = requested if intent else ["parallel", "collaboration"] + (["ecosystem"] if ecosystem else [])
        text += (nl if text and not text.endswith("\n") else "") + "[mcp]" + nl
        text += "capabilities = " + json.dumps(caps) + nl
    else:
        matches = list(re.finditer(r"(?m)^[ \t]*capabilities[ \t]*=[ \t]*(\[[^\]#\n]*\])", text))
        require(len(matches) == 1, "mcp_capabilities_missing",
                "Add required capabilities in the operator TOML and preview again")
        start, end = matches[0].span(1)
        text = text[:start] + json.dumps(caps) + text[end:]
    updated = text.encode()
    expected = {**settings, "mcp": {"capabilities": caps}}
    if raw is None and runtime:
        expected["runtime_dir"] = str(runtime)
    require(parse_settings(updated) == expected, "mcp_capabilities_missing", "Review the operator TOML")
    return updated, expected


def _worktree_configuration(raw, settings, destination):
    """Change just the reviewed TOML value. Leave ambiguous layouts to the operator."""
    require(destination.is_absolute(), "invalid_local_config", "Use an absolute worktree directory")
    parallel = settings.get("parallel", {})
    if parallel.get("worktree_dir") == str(destination):
        return raw, settings
    text = raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    value = json.dumps(str(destination), ensure_ascii=False)
    assignment = "worktree_dir = " + value + nl
    message = "Review parallel.worktree_dir in the operator TOML before planning again"
    if "worktree_dir" in parallel:
        matches = list(re.finditer(
            r"""(?m)^[ \t]*worktree_dir[ \t]*=[ \t]*("(?:[^"\\\r\n]|\\.)*"|'[^'\r\n]*')""", text))
        require(len(matches) == 1, "worktree_config_manual", message)
        start, end = matches[0].span(1)
        text = text[:start] + value + text[end:]
    elif header := re.search(r"(?m)^[ \t]*\[parallel\][ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)", text):
        pos = header.end()
        text = text[:pos] + ("" if text[:pos].endswith("\n") else nl) + assignment + text[pos:]
    else:
        text += (nl if text and not text.endswith("\n") else "") + "[parallel]" + nl + assignment
    updated = text.encode()
    expected = {**settings, "parallel": {**parallel, "worktree_dir": str(destination)}}
    require(parse_settings(updated) == expected, "worktree_config_manual", message)
    return updated, expected


def _launcher(requested):
    # Only the actual CLI or its interpreter is eligible for an active stdio probe.
    current = invocation()
    interpreter = Path(sys.executable).absolute()
    command = current.executable
    if current.standalone:
        require(command != interpreter, "executable_mismatch",
                "Start the active standalone installation or repair it")
    elif command != interpreter and os.name != "nt":
        command = command.resolve(strict=True)
    if current.public_link and requested == current.public_link:
        checked(requested.parent)
        requested = command
    entry = requested or command
    python = not current.standalone and entry == interpreter
    if not python and (requested or os.name == "nt" or current.standalone):
        checked(entry)
    trusted = entry == command or python
    available = entry.is_file() and os.access(entry, os.X_OK)
    return entry, ["-I", "-B", "-m", "aag"] if python else [], available, trusted


def observe(options, anchor):
    config, home = options.get("config"), options.get("home")
    if home:
        private_path(checked(home))
    for key in ("mcp_file", "skills_dir", "instructions_file"):
        if options.get(key) and (key == "mcp_file" or options["scope"] == "user"):
            private_path(checked(options[key]))
    if config is None and home and not os.getenv("AAG_CONFIG_FILE"):
        config = home / "config" / "config.toml"
    if config:
        checked(config)
    config = checked(config_location(config, os.environ))
    require(not config.is_relative_to(anchor), "invalid_local_config", "Select an external operator file")
    private_path(config)
    runtime = options.get("runtime_dir")
    if runtime:
        private_path(checked(runtime))
    elif os.getenv("AAG_RUNTIME_DIR"):
        private_path(checked(Path(os.environ["AAG_RUNTIME_DIR"])))
    raw = read_file(config)
    previous = parse_settings(raw or b"")
    configured = previous.get("runtime_dir")
    if configured:
        candidate = Path(configured).expanduser()
        absolute = candidate if candidate.is_absolute() else config.parent / candidate
        # setup writes ../runtime. Validate the ancestors on both sides of "..".
        private_path(checked(Path(os.path.abspath(absolute))))
        require(absolute.resolve() == Path(os.path.abspath(absolute)), "unsafe_onboarding_path",
                "Runtime resolves to another destination")
    if raw is None and not runtime and not os.getenv("AAG_RUNTIME_DIR") and home:
        configured = str(home / "runtime")
    paths = runtime_paths(runtime, config, configured, os.environ)
    for path in (paths.state, paths.cache, paths.logs, paths.temporary, config):
        checked(path)
        require(not path.is_relative_to(anchor) and not anchor.is_relative_to(path),
                "runtime_inside_workspace", "Keep settings and runtime outside the project")
        private_path(path)
    return paths, raw, previous


def inspect_environment(options, paths, raw):
    ecosystem = bool(options.get("ecosystem"))
    command, args, available, trusted = _launcher(options.get("executable"))
    problems = []
    if not available:
        problems.append("executable_missing")
    elif not trusted:
        problems.append("executable_mismatch")
    if not all(writable(p) for p in (paths.state, paths.cache, paths.logs, paths.temporary)):
        problems.append("runtime_unwritable")
    evidence = inspect_pack()
    mcp = importlib.util.find_spec("mcp") is not None
    installed = installation_origin(declared=None)
    found = shutil.which("aag")
    matches = bool(found and Path(found).resolve() == command)
    if sys.platform == "win32":
        from aag.adapters.windows_architecture import native_architecture

        system, architecture = "Windows", native_architecture()
    else:
        system, architecture = platform.system(), platform.machine()
    environment = {
        "os": system,
        "architecture": architecture,
        "python": sys.version.split()[0],
        "interpreter": sys.executable, "executable": str(command), "available": available,
        "executable_digest": digest(command.read_bytes()) if available and trusted else None,
        "path_matches": matches, "path_status": "match" if matches else "mismatch" if found else "missing",
        "venv": sys.prefix != sys.base_prefix, "manager": installed["manager"],
        "mcp": mcp, "build": provenance(), "pack": evidence, "tools": [
            name for name in ("uv", "pipx", "git", "bash", "pwsh", "powershell", "cmd")
            if shutil.which(name)
        ],
    }
    runtime = paths.state.parent if paths.source != "platform" else None
    candidate, settings = _configuration(raw, runtime, ecosystem, options.get("intent"))
    if options.get("worktree_dir"):
        candidate, settings = _worktree_configuration(candidate, settings, options["worktree_dir"])
    selection = ["--ecosystem", options["ecosystem"]] if ecosystem else ["--workspace", str(options["anchor"])]
    args += selection + ["--config", str(paths.config_file)]
    if runtime:
        args += ["--runtime-dir", str(runtime)]
    args += ["mcp", "--window", options["window"], "--skill-scope", options["scope"]]
    tools = tool_names(ecosystem, settings)
    return environment, candidate, settings, args, tools, problems


def inventory_file(roots, aliases, state, window, *, previous, read):
    """Keep an equivalent legacy file in place. Only recognize our content-addressed format."""
    selection = {root: aliases.get(root) for root in roots}
    if aliases.keys() - selection.keys() or len(selection) != len(roots):
        raise GovernanceError("invalid_workspace_inventory", "Select each named path once")
    entries = [{"path": str(root), **({"alias": name} if name else {})}
               for root, name in selection.items()]
    directory = state / "inventories" / window

    def serialize(folders):
        return json.dumps({"schema_version": "1", "complete": True, "folders": folders},
                          ensure_ascii=False, sort_keys=True).encode()

    raw = serialize(entries)
    target = directory / (digest(raw) + ".json")
    if previous and previous.parent == directory and re.fullmatch(r"[0-9a-f]{64}\.json", previous.name):
        prior = read(previous)
        if prior is not None:
            require(digest(prior) == previous.stem, "inventory_conflict", "Restore the private inventory file")
            data = validate("workspace_inventory", json.loads(prior))
            if (prior == serialize(data["folders"])
                    and all(Path(row["path"]).is_absolute() for row in data["folders"])):
                previous_selection = {Path(row["path"]): row.get("alias") for row in data["folders"]}
                if len(data["folders"]) == len(roots) and previous_selection == selection:
                    return previous, prior, True
                return target, raw, True
    return target, raw, False
