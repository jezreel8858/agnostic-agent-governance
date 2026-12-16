"""An inspected directory supplies bytes, never trust anchors or commands."""

import asyncio
import hashlib
import json
import os
import shutil
import sys
import sysconfig
import tomllib
from pathlib import Path

import pytest

from aag.adapters.hosts import ecosystem_bundle, project_bundle
from aag.application.service import GovernanceService, initialize_project, render_bundle
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main

HOST_LAUNCH = [
    ("codex", ".codex/config.toml", "mcp_servers"),
    ("claude", ".mcp.json", "mcpServers"),
    ("copilot-jetbrains", "jetbrains-mcp.json", "servers"),
    ("copilot-cli", ".github/mcp.json", "mcpServers"),
    ("copilot-vscode", ".mcp.json", "mcpServers"),
]


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "orçamento local"
    root.mkdir()
    return root


@pytest.fixture
def executable(tmp_path):
    program = tmp_path / "binários locais" / "aag.exe"
    program.parent.mkdir()
    program.write_bytes(b"synthetic file, never run")
    program.chmod(0o755)
    return program


@pytest.fixture
def operator_environment(tmp_path, monkeypatch):
    config = tmp_path / "configuração local.toml"
    runtime = tmp_path / "estado selecionado"
    config.write_text('runtime_dir = "unused"\n[mcp]\ncapabilities = ["collaboration"]\n'
                      '# private-synthetic-secret\n', encoding="utf-8")
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(runtime))
    return runtime, config


@pytest.mark.parametrize("host,location,section", HOST_LAUNCH)
def test_individual_environment_survives_projection(
    workspace, tmp_path, operator_environment, capsys, host, location, section,
):
    runtime, config = operator_environment
    initialize_project(workspace, "test")
    output = tmp_path / "out"
    scope = ["--workspace", str(workspace)]
    options = ["--host", host, "--bundle", str(output)]
    assert main([*scope, "render", "--host", host, "--output", str(output)]) == 0
    capsys.readouterr()
    text = (output / location).read_text(encoding="utf-8")
    entry = (tomllib.loads(text) if host == "codex" else json.loads(text))[section]["aag"]
    paths = (str(workspace.resolve()), str(runtime.resolve()), str(config.resolve()))
    contents = b"".join(p.read_bytes() for p in output.rglob("*") if p.is_file())
    assert b"private-synthetic-secret" not in contents
    if host == "copilot-vscode":
        assert tmp_path.name.encode() not in contents
        paths = ("${AAG_WORKSPACE}", "${AAG_RUNTIME_DIR}", "${AAG_CONFIG_FILE}")
    assert entry["args"] == ["--workspace", paths[0], "--runtime-dir", paths[1], "--config", paths[2], "mcp"]
    if host in ("copilot-vscode", "copilot-cli"):
        assert set(entry["tools"]) == {"plan_register", "plan_status", "plan_list", "plan_record"}
    assert main([*scope, "host", "verify", *options]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    assert main([*scope, "host", "diff", *options, "--destination", str(workspace)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "differences"
    assert main([*scope, "doctor", *options]) == 0
    report = json.loads(capsys.readouterr().out)
    assert any(item["code"] == "bundle_verified" and item["status"] == "passed" for item in report["items"])
    assert not runtime.exists() and not (tmp_path / "unused").exists()


def test_launch_options_preserve_precedence_without_freezing_platform_defaults(
    tmp_path, workspace, operator_environment, monkeypatch,
):
    runtime, config = operator_environment

    def args(name, *, runtime_dir=None, config_file=None):
        output = tmp_path / name
        render_bundle(workspace, "claude", output, host_version="unknown",
                      runtime_dir=runtime_dir, config_file=config_file)
        return json.loads((output / ".mcp.json").read_bytes())["mcpServers"]["aag"]["args"]

    prefix = ["--workspace", str(workspace.resolve())]
    chosen = tmp_path / "chosen"
    explicit = tmp_path / "chosen.toml"
    explicit.write_bytes(b"")
    assert args("explicit", runtime_dir=chosen, config_file=explicit) == [
        *prefix, "--runtime-dir", str(chosen.resolve()), "--config", str(explicit.resolve()), "mcp",
    ]
    monkeypatch.delenv("AAG_RUNTIME_DIR")
    assert args("toml") == [*prefix, "--config", str(config.resolve()), "mcp"]
    monkeypatch.delenv("AAG_CONFIG_FILE")
    monkeypatch.setattr("aag.adapters.storage.paths.user_config_path", lambda *a, **kw: tmp_path / "empty")
    assert args("defaults") == [*prefix, "mcp"]
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(runtime))
    assert args("runtime-only") == [*prefix, "--runtime-dir", str(runtime.resolve()), "mcp"]


def test_projected_mcp_uses_same_plan_without_generator_environment(
    tmp_path, workspace, operator_environment, monkeypatch,
):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    runtime, config = operator_environment
    initialize_project(workspace, "test")
    service = GovernanceService(workspace)
    work = {"objective": "Synthetic", "scope": ["one.txt"],
            "acceptance_criteria": ["done"], "validation": ["local"]}
    receipt = service.register_plan({
        "schema_version": "1", "plan_id": "sample", "plan_revision": 1,
        "baseline": {"repository": "test", "revision": "initial"}, "decisions": [],
        **work, "tasks": [{**work, "task_id": "one", "review_required": True}],
    })
    output = tmp_path / "out"
    executable = Path(sysconfig.get_path("scripts")) / ("aag.exe" if os.name == "nt" else "aag")
    render_bundle(workspace, "copilot-jetbrains", output, host_version="unknown",
                  executable=executable, runtime_dir=None, config_file=None)
    entry = json.loads((output / "jetbrains-mcp.json").read_bytes())["servers"]["aag"]
    for key in list(os.environ):
        if key.startswith("AAG_"):
            monkeypatch.delenv(key)
    # Keep even an unintended fallback inside the fixture. Never open a personal runtime.
    fallback = tmp_path / "fallback"
    env = dict.fromkeys(("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
                         "WIN_PD_OVERRIDE_LOCAL_APPDATA", "LOCALAPPDATA"), str(fallback))
    assert str(config.resolve()) in entry["args"] and str(runtime.resolve()) in entry["args"]
    params = StdioServerParameters(command=entry["command"], args=entry["args"], cwd=str(tmp_path), env=env)

    async def inspect():
        async with stdio_client(params, errlog=sys.stderr) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "plan_list", "plan_status", "plan_record", "plan_register",
            }
            listing = await client.call_tool("plan_list", {})
            assert not listing.isError
            plans = listing.structuredContent["plans"]
            assert [(p["plan_id"], p["plan_digest"]) for p in plans] == [("sample", receipt["plan_digest"])]

    asyncio.run(inspect())
    assert list(tmp_path.rglob("runs.sqlite3")) == [service.store.database]


def test_staging_must_be_disjoint_even_before_creating_parents(workspace, tmp_path):
    for output in (workspace, workspace / ".config" / "bundle", tmp_path):
        with pytest.raises(GovernanceError) as exc:
            project_bundle(workspace, "codex", output)
        assert exc.value.code == "staging_output_required"
    assert not list(workspace.iterdir())
    assert list(tmp_path.iterdir()) == [workspace]


@pytest.mark.parametrize("ecosystem", [False, True])
@pytest.mark.parametrize("host,location,section", HOST_LAUNCH)
def test_expected_host_and_unicode_command(workspace, tmp_path, executable, ecosystem, host, location, section):
    output = tmp_path / "projeção"
    options = {"executable": executable, "host_version": "fixture"}
    if ecosystem:
        project = "seguros"
        generate = ecosystem_bundle
        options["config_file"] = tmp_path / "configuração local.toml"
        if host in {"copilot-cli", "copilot-vscode"}:
            location = "mcp-config.json"
    else:
        project = workspace
        generate = project_bundle
    assert generate(project, host, output, **options)["status"] == "rendered"
    data = (output / location).read_text(encoding="utf-8")
    entry = (tomllib.loads(data) if host == "codex" else json.loads(data))[section]["aag"]
    assert entry["command"] == str(executable)
    assert isinstance(entry["args"], list) and entry["args"][-1] == "mcp"
    assert generate(project, host, output, verify=True, **options)["status"] == "verified"
    for other, command in [(host, None), ("codex" if host != "codex" else "claude", executable)]:
        with pytest.raises(GovernanceError, match="Expected resource"):
            generate(project, other, output, verify=True, **dict(options, executable=command))


def test_no_command_expansion_or_implicit_executable_search(workspace, tmp_path):
    destination = tmp_path / "out"
    placeholder = tmp_path / "${FOO}.exe"
    placeholder.write_bytes(b"")
    placeholder.chmod(0o755)
    invalid = [Path("aag"), workspace, tmp_path / "missing", placeholder]
    if os.name != "nt":
        inert = tmp_path / "inert"
        inert.touch(mode=0o600)
        invalid.append(inert)
    for command in invalid:
        with pytest.raises(GovernanceError) as exc:
            project_bundle(workspace, "claude", destination, executable=command)
        assert exc.value.code == "invalid_host_executable"
    assert not destination.exists()


@pytest.mark.parametrize("attack", ["launch", "args", "reference", "incomplete", "missing", "extra", "residue"])
def test_untrusted_bundle_cannot_authorize_its_own_files(tmp_path, workspace, attack):
    output = tmp_path / "out"
    project_bundle(workspace, "copilot-jetbrains", output)
    receipt = output / "bundle-manifest.json"
    document = json.loads(receipt.read_bytes())
    hashes = document["generated_file_sha256"]
    reference = ".github/skills/planning/references/plan-contract.md"
    launch = "jetbrains-mcp.json"
    if attack in {"launch", "args"}:
        entry = json.loads((output / launch).read_bytes())
        if attack == "launch":
            entry["servers"]["aag"]["command"] = sys.executable
        else:
            entry["servers"]["aag"]["args"] = ["--workspace", str(tmp_path), "mcp"]
        (output / launch).write_bytes(json.dumps(entry).encode())
        hashes[launch] = hashlib.sha256((output / launch).read_bytes()).hexdigest()
    elif attack == "reference":
        (output / reference).write_bytes(b"untrusted")
        hashes[reference] = hashlib.sha256(b"untrusted").hexdigest()
    elif attack == "incomplete":
        del hashes[reference]
    elif attack == "missing":
        (output / reference).unlink()
    elif attack == "extra":
        (output / "other.md").write_bytes(b"extra")
    else:
        (output / reference).with_name("extra.md").write_bytes(b"new")
    if attack not in {"missing", "extra", "residue"}:
        receipt.write_bytes((json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
    before = {p: p.read_bytes() for p in output.rglob("*") if p.is_file()}
    for destination in (None, workspace):
        with pytest.raises(GovernanceError) as exc:
            project_bundle(workspace, "copilot-jetbrains", output, verify=True, destination=destination)
        assert exc.value.code in {"host_bundle_modified", "host_bundle_missing", "host_bundle_unexpected",
                                  "skill_bundle_conflict"}
    assert not list(workspace.iterdir())
    assert {p: p.read_bytes() for p in output.rglob("*") if p.is_file()} == before


def test_diff_preserves_custom_content_without_enumerating_real_project(tmp_path, workspace, monkeypatch):
    output = tmp_path / "out"
    project_bundle(workspace, "codex", output)
    installed = shutil.copytree(output, workspace, dirs_exist_ok=True)
    private = installed / ".agents/skills/third-party/SKILL.md"
    private.parent.mkdir(parents=True)
    private.write_bytes(b"private")
    assert project_bundle(workspace, "codex", output, destination=installed)["status"] == "identical"
    (installed / "AGENTS.md").write_bytes(b"private")
    (installed / ".codex/config.toml").unlink()
    result = project_bundle(workspace, "codex", output, destination=installed)
    assert result["status"] == "differences"
    assert result["differences"] == [{"path": ".codex/config.toml", "state": "missing"},
                                     {"path": "AGENTS.md", "state": "modified"}]
    assert "private" not in str(result) and "third-party" not in str(result)
    assert private.read_bytes() == (installed / "AGENTS.md").read_bytes() == b"private"
    assert not (installed / ".codex/config.toml").exists()
    original = Path.is_junction
    for root in (installed, output):
        with monkeypatch.context() as m:
            m.setattr(Path, "is_junction", lambda path: path == root / ".agents" or original(path))
            with pytest.raises(GovernanceError) as exc:
                project_bundle(workspace, "codex", output, destination=installed)
            assert exc.value.code in {"host_bundle_unsafe", "host_destination_unsafe"}


@pytest.mark.parametrize("ecosystem", [False, True])
def test_cli_uses_operator_settings_for_allowlist_and_verification(
    workspace, tmp_path, executable, capsys, ecosystem, monkeypatch,
):
    config = tmp_path / "operator.toml"
    settings = 'runtime_dir = "runtime"\n[ecosystems.lab.projects]\na="orçamento local"\n'
    config.write_text(settings + '[mcp]\ncapabilities=["collaboration","ecosystem"]', encoding="utf-8")
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    for name in ("skills.storage", "skills.github", "skills.seeds"):
        monkeypatch.setitem(sys.modules, "aag.adapters." + name, None)
    output = tmp_path / "out"
    scope = ["--config", str(config), *(["--ecosystem", "lab"] if ecosystem else ["--workspace", str(workspace)])]
    options = ["--host", "copilot-cli", "--executable", str(executable)]
    assert main([*scope, "render", *options, "--output", str(output)]) == 0
    capsys.readouterr()
    launch = output / ("mcp-config.json" if ecosystem else ".github/mcp.json")
    entry = json.loads(launch.read_bytes())["mcpServers"]["aag"]
    assert entry["command"] == str(executable)
    expected = {"plan_register", "plan_list", "plan_status", "plan_record"}
    if ecosystem:
        expected.update({"ecosystem_projects", "project_resolve", "ecosystem_plan_status"})
    assert set(entry["tools"]) == expected
    notes = (output / "BUNDLE.md").read_text(encoding="utf-8")
    assert "task_prepare" not in notes and "plan_list" in notes
    check = [*scope, "host", "verify", *options, "--bundle", str(output)]
    assert main(check) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    assert main([*scope, "host", "diff", *options, "--bundle", str(output),
                 "--destination", str(workspace)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "differences"
    assert not list(workspace.iterdir())
    config.write_text(settings, encoding="utf-8")
    assert main(check) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "host_bundle_modified"
    assert not (tmp_path / "runtime").exists()
