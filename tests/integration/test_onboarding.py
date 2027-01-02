"""One CLI for preview, application, diagnostics and partial recovery on local files."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_workspace_discovery import inventory, repository

from aag.adapters import onboarding as adapter
from aag.adapters.hosts import managed_instructions, onboarding
from aag.adapters.storage.onboarding import OnboardingFiles, digest
from aag.adapters.storage.paths import portable_path
from aag.application.service import import_seeds, parallel_runtime, skill_library
from aag.contracts import distribution
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces import lab_product, lab_worker
from aag.interfaces.cli import main
from aag.interfaces.mcp import create_server
from aag.packs import load_manifest


@pytest.fixture
def session(tmp_path, capsys, monkeypatch):
    for key in ("AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path.resolve()
    workspace = root / "API café"
    workspace.mkdir()
    home = root / "user"
    home.mkdir()
    cli = ["--workspace", workspace]
    options = ["--home", root / "tools", "--user-home", home, "--host", "copilot-jetbrains",
               "--mcp-file", home / "mcp.json", "--instructions-file", home / "guide.md"]

    def run(action, *args, status=0, prefix=cli, flags=options):
        result = main(list(map(str, [*prefix, "onboard", action, *flags, *args])))
        streams = capsys.readouterr()
        assert result == status, (streams.err, streams.out[-700:])
        return json.loads(streams.err)["error"]["code"] if status == 2 else json.loads(streams.out)

    def apply(plan, *args, **kwargs):
        return run("apply", *args, "--authorize", "--admit", "--plan-digest", plan["plan_digest"], **kwargs)

    return run, apply, home, workspace, root / "tools"


@pytest.fixture
def console(tmp_path, monkeypatch):
    prefix = tmp_path.resolve() / "venvs/venv ação"
    scripts = prefix / ("Scripts" if os.name == "nt" else "bin")
    scripts.mkdir(parents=True)
    entry = scripts / ("aag.exe" if os.name == "nt" else "aag")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    for path in (entry, python):
        path.write_bytes(path.name.encode())
        path.chmod(0o700)
    package = prefix / "Lib/site-packages/aag/contracts/distribution.py"
    package.parent.mkdir(parents=True)
    package.touch()
    monkeypatch.setattr(distribution, "__file__", str(package))
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr(sys, "orig_argv", [str(python), str(entry), "onboard"])
    monkeypatch.setattr(sys, "argv", [str(entry.with_suffix("")), "onboard"])
    monkeypatch.setenv("PATH", str(scripts))
    return entry, python


def test_console_identity_and_plan_binding(session, console, monkeypatch):
    run, apply, _, _, home = session
    entry, python = console
    assert distribution.identity()["executable"] == str(entry)
    plan = run("plan", "--executable", entry)
    env = plan["environment"]
    assert env["executable"] == str(entry) and env["interpreter"] == str(python)
    assert env["available"] and env["path_matches"] and env["path_status"] == "match"
    assert env["executable_digest"] == hashlib.sha256(entry.read_bytes()).hexdigest()
    server = json.loads(plan["mcp_proposal"])["servers"]["aag"]
    assert server["command"] == str(entry) and server["args"][0] == "--workspace"
    assert run("plan") == plan
    monkeypatch.setattr(sys, "argv", [str(entry), "onboard"])
    assert run("plan", "--executable", entry) == plan
    entry.write_bytes(b"changed")
    assert apply(plan, "--executable", entry, status=2) == "onboarding_changed"
    assert not home.exists()


@pytest.fixture
def windows_host(monkeypatch, console):
    import ctypes

    # Simulate only the adapter's OS view, leaving the real filesystem and CLI intact.
    monkeypatch.setattr(adapter, "sys", SimpleNamespace(**(vars(sys) | {"platform": "win32"})))
    machine = Mock(side_effect=["AMD64", ""])
    monkeypatch.setattr(
        adapter, "platform", SimpleNamespace(system=lambda: "Windows", machine=machine)
    )
    kernel = SimpleNamespace(
        GetCurrentProcess=Mock(return_value=-1), GetNativeSystemInfo=Mock(), IsWow64Process2=Mock()
    )
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: kernel, raising=False)

    def identify(native, process=0):
        def query(handle, guest, host):
            assert handle == -1
            guest.contents.value = process
            host.contents.value = native
            return True

        kernel.IsWow64Process2.side_effect = query

    identify(0x8664)
    return kernel, machine, identify


def test_windows_restricted_plans_are_repeatable(session, windows_host, monkeypatch):
    run, _, _, _, _ = session
    _, machine, _ = windows_host
    for key in ("PROCESSOR_ARCHITEW6432", "PROCESSOR_ARCHITECTURE"):
        monkeypatch.delenv(key, raising=False)
    first, second = run("plan"), run("plan")
    assert first["inputs_digest"] == second["inputs_digest"]
    assert first["environment"]["architecture"] == second["environment"]["architecture"] == "AMD64"
    assert first["plan_digest"] == second["plan_digest"]
    assert first == second
    machine.side_effect = TimeoutError("WMI timeout")
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "x86")
    monkeypatch.setenv("PROCESSOR_ARCHITEW6432", "ARM64")
    assert run("plan") == first
    machine.assert_not_called()


@pytest.mark.parametrize("native, expected", [(0x8664, "AMD64"), (0xAA64, "ARM64")])
def test_emulated_process_reports_host(session, windows_host, native, expected):
    run, *_ = session
    kernel, _, identify = windows_host
    identify(native, process=0x014C)
    assert run("inspect")["environment"]["architecture"] == expected
    kernel.GetNativeSystemInfo.assert_not_called()


def test_windows_legacy_api_only_when_modern_entry_absent(session, windows_host):
    run, *_ = session
    kernel, _, _ = windows_host
    del kernel.IsWow64Process2

    def native_info(info):
        info.contents.wProcessorArchitecture = 9

    kernel.GetNativeSystemInfo.side_effect = native_info
    assert run("inspect")["environment"]["architecture"] == "AMD64"
    kernel.GetNativeSystemInfo.side_effect = None
    assert run("plan", status=2) == "architecture_unavailable"


def test_changed_native_architecture_requires_review(session, windows_host):
    run, apply, user, workspace, home = session
    _, _, identify = windows_host
    plan = run("plan")
    identify(0x014C)
    changed = run("plan")
    assert changed["environment"]["architecture"] == "x86"
    assert changed["inputs_digest"] == plan["inputs_digest"]
    assert changed["plan_digest"] != plan["plan_digest"]
    assert apply(plan, status=2) == "onboarding_changed"
    assert not home.exists() and not list(user.iterdir()) and not list(workspace.iterdir())


@pytest.mark.parametrize("failure", ["query", "unknown", "load"])
def test_unavailable_architecture_stops_effects(session, windows_host, monkeypatch, failure):
    import ctypes

    run, apply, user, workspace, home = session
    kernel, _, identify = windows_host
    plan = run("plan")
    if failure == "query":
        kernel.IsWow64Process2.side_effect = None
        kernel.IsWow64Process2.return_value = False
    elif failure == "unknown":
        identify(0xFFFF)
    else:
        monkeypatch.setattr(ctypes, "WinDLL", Mock(side_effect=OSError()))
    monkeypatch.setattr("aag.interfaces.mcp.probe_window", lambda *_: pytest.fail("unsafe probe"))
    for action in ("inspect", "plan"):
        assert run(action, status=2) == "architecture_unavailable"
    assert apply(plan, status=2) == "architecture_unavailable"
    assert run("verify", "--probe", status=2) == "architecture_unavailable"
    kernel.GetNativeSystemInfo.assert_not_called()
    assert not home.exists() and not list(user.iterdir()) and not list(workspace.iterdir())


@pytest.mark.parametrize("system, machine", [("Linux", "x86_64"), ("Darwin", "arm64")])
def test_posix_machine_unchanged(session, console, monkeypatch, system, machine):
    run, *_ = session
    monkeypatch.setattr(
        adapter, "sys", SimpleNamespace(**(vars(sys) | {"platform": system.lower()}))
    )
    monkeypatch.setattr(
        adapter, "platform", SimpleNamespace(system=lambda: system, machine=lambda: machine)
    )
    env = run("inspect")["environment"]
    assert (env["os"], env["architecture"]) == (system, machine)


def test_module_and_explicit_interpreter_keep_python(session, console, monkeypatch):
    run, _, _, _, _ = session
    entry, python = console
    flags = ["-I", "-B", "-m", "aag"]
    plan = run("plan", "--executable", python)
    monkeypatch.setattr(sys, "orig_argv", [str(python), *flags, "onboard"])
    monkeypatch.setattr(sys, "argv", ["__main__.py", "onboard"])
    assert distribution.identity()["executable"] == str(python)
    assert run("plan") == plan
    server = json.loads(plan["mcp_proposal"])["servers"]["aag"]
    assert server["command"] == str(python) and server["args"][:4] == flags
    assert plan["environment"]["path_status"] == "mismatch"
    assert run("plan", "--executable", entry, status=1)["conflicts"] == ["executable_mismatch"]


def test_foreign_installation_never_probed_or_applied(session, console, tmp_path, monkeypatch):
    run, apply, _, _, home = session
    entry, python = console
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("PATH", str(other))
    monkeypatch.setattr("aag.interfaces.mcp.probe_window", lambda *_: pytest.fail("foreign probe"))
    for path in (entry, python):
        copy = other / path.name
        copy.write_bytes(path.read_bytes())
        copy.chmod(0o700)
        assert not copy.samefile(path)
        flags = "--executable", copy
        plan = run("plan", *flags, status=1)
        assert plan["conflicts"] == ["executable_mismatch"]
        assert plan["environment"]["available"] and plan["environment"]["executable_digest"] is None
        assert plan["mcp_proposal"] is None
        assert apply(plan, *flags, status=2) == "onboarding_blocked"
        assert not run("verify", *flags, "--probe", status=1)["evidence"]["executable"]
    env = run("inspect")["environment"]
    assert env["path_status"] == "mismatch" and env["executable"] == str(entry)
    monkeypatch.setenv("PATH", str(other / "absent"))
    missing = run("plan", "--executable", other / "missing", status=1)
    assert missing["conflicts"] == ["executable_missing"] and missing["mcp_proposal"] is None
    assert missing["environment"]["path_status"] == "missing"
    assert not missing["environment"]["available"] and not home.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows console script metadata")
@pytest.mark.parametrize("manager", ["pipx", "uv"])
def test_public_copy_needs_receipt_location_and_matching_bytes(
    session, console, tmp_path, monkeypatch, manager
):
    run, _, _, _, _ = session
    physical, python = console
    prefix = python.parent.parent
    public = tmp_path.resolve() / "exposição/aag.exe"
    public.parent.mkdir()
    public.write_bytes(physical.read_bytes())
    monkeypatch.setattr(sys, "argv", [str(public.with_suffix("")), "onboard"])
    monkeypatch.setattr(sys, "orig_argv", [str(python), str(public), "onboard"])
    assert run("plan", status=2) == "executable_mismatch"
    if manager == "pipx":
        monkeypatch.setenv("PIPX_BIN_DIR", str(public.parent))
        receipt = prefix / "pipx_metadata.json"
        package = dict(package=distribution.NAME, apps=["aag.exe"], include_apps=True,
                       app_paths=[{"__Path__": str(physical)}])
        content = json.dumps(dict(main_package=package, exposure_enabled=True))
        recorded = json.dumps(str(physical))
    else:
        receipt = prefix / "uv-receipt.toml"
        recorded = json.dumps(str(public))
        content = (f'[tool]\nrequirements=[{{name="{distribution.NAME}"}}]\n'
                   f'entrypoints=[{{name="aag",from="{distribution.NAME}",install-path={recorded}}}]')
    receipt.write_text(content.replace(recorded, '"elsewhere"'), encoding="utf8")
    assert run("plan", status=2) == "executable_mismatch"
    receipt.write_text(content, encoding="utf8")
    plan = run("plan", "--executable", public)
    assert plan["environment"]["executable"] == str(public)
    assert distribution.identity()["executable"] == str(public)
    public.write_bytes(b"x" * len(physical.read_bytes()))
    assert run("plan", status=2) == "executable_mismatch"


@pytest.mark.skipif(os.name != "nt", reason="Windows wrapper normalization")
def test_user_argument_cannot_prove_windows_invocation(session, console, monkeypatch):
    run, _, _, _, _ = session
    entry, python = console
    monkeypatch.setattr(sys, "orig_argv", [str(python), "-m", "aag", "--executable", str(entry)])
    assert run("plan", "--executable", entry, status=2) == "executable_mismatch"


def test_first_run_is_bound_and_idempotent(session):
    run, apply, home, workspace, tools = session
    other = home / ".copilot/skills/independent/SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"independent")
    guide = home / "guide.md"
    initial = b"\xef\xbb\xbf# Company\r\nPolicy\r\n"
    guide.write_bytes(initial)
    config = home / "mcp.json"
    private = b'{"servers":{"legacy":{"command":"internal","env":{"TOKEN":"secret-canary"}}}}'
    config.write_bytes(private)
    inspection = run("inspect")
    assert "configuration_missing" in inspection["diagnostics"]
    plan = run("plan")
    assert not tools.exists() and not list(workspace.iterdir()) and config.read_bytes() == private
    assert plan["plan_digest"] == canonical_digest({k: v for k, v in plan.items() if k != "plan_digest"})
    assert "secret-canary" not in json.dumps(plan)
    assert set(json.loads(plan["mcp_proposal"])["servers"]) == {"aag"}
    assert plan["projects"][0]["status"] == "would_initialize"
    assert run("apply", "--plan-digest", plan["plan_digest"], status=2) == "operator_authorization_required"
    assert run("apply", "--plan-digest", plan["plan_digest"], "--authorize", status=2) == "admission_required"
    assert apply(dict(plan, plan_digest="0" * 64), status=2) == "onboarding_changed"
    assert not tools.exists()
    result = apply(plan)
    assert result["status"] == "applied" and result["generation"] == 2
    assert guide.read_bytes().startswith(initial)
    assert set(json.loads(config.read_bytes())["servers"]) == {"legacy", "aag"}
    assert set(plan["skills"]) == {entry["id"] for entry in load_manifest()["skills"]}
    assert other.read_bytes() == b"independent"
    assert not (workspace / ".github").exists()
    before = {p: p.stat().st_mtime_ns for p in map(Path, result["changed"])}
    again = run("plan")
    assert again["changes"] == [] and not again["admission_required"]
    assert apply(again)["status"] == "unchanged"
    assert all(p.stat().st_mtime_ns == value for p, value in before.items())
    evidence = run("verify", status=0 if plan["environment"]["mcp"] else 1)["evidence"]
    assert evidence["inventory"] and evidence["skills"] == "verified"
    assert evidence["load_observed"] == evidence["transport"] == evidence["host_call"] == "not_verified"
    with pytest.raises(GovernanceError):
        validate("onboarding_plan", dict(plan, unexpected=True))
    with pytest.raises(GovernanceError):
        validate("onboarding_verification", {"schema_version": "1"})
    db = next((tools / "runtime").rglob("runs.sqlite3"))
    old_id = db.stat().st_ino
    guide.write_bytes(guide.read_bytes() + b"\r\nPersonal notes")
    rollback = run("rollback", "--run-id", result["run_id"], "--authorize", status=1)
    assert rollback["conflicts"] == [str(guide)]
    assert db.stat().st_ino == old_id and guide.read_bytes().endswith(b"Personal notes")
    assert other.exists() and config.read_bytes() == private


def previous_version(patch, *, resources=False):
    """Use develop's guidance and private format before the journal takes ownership."""
    fixture = Path(__file__).parents[1] / "fixtures/user-guidance-1c6919f.txt"
    guide = fixture.read_text(encoding="utf-8").strip()
    patch.setattr(managed_instructions, "skill_guidance", lambda scope: guide)
    add = OnboardingFiles.add

    def legacy_add(self, path, data, kind):
        if kind == "profile":
            profile = json.loads(data)
            profile.pop("instructions_file", None)
            profile.pop("user_home", None)
            data = json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()
        return add(self, path, data, kind)

    patch.setattr(OnboardingFiles, "add", legacy_add)
    if resources:
        read = onboarding.read_pack_file
        patch.setattr(onboarding, "read_pack_file", lambda source: read(source) + (
            "\nPrevious version\n" if source.endswith(("/initialize-aag/SKILL.md", "/selection.md")) else ""))


def test_jetbrains_project_upgrade_and_both_rollbacks_preserve_operator_bytes(session, monkeypatch):
    run, apply, home, workspace, tools = session
    guide = workspace / ".github/copilot-instructions.md"
    guide.parent.mkdir()
    policy = b"\xef\xbb\xbf# Caf\xc3\xa9\r\n\r\nRetain spacing.  \r\nNo final newline."
    guide.write_bytes(policy)
    mcp = home / "mcp.json"
    private = b'{"servers":{"other":{"command":"existing"}}}\r\n'
    mcp.write_bytes(private)
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
             "--scope", "project", "--mcp-file", mcp, "--root", workspace]
    with monkeypatch.context() as old:
        previous_version(old, resources=True)
        initial = run("plan", flags=flags)
        assert guide.read_bytes() == policy and mcp.read_bytes() == private
        first = apply(initial, flags=flags)
    original = {Path(p): Path(p).read_bytes() for p in first["changed"]}
    assert original[guide].startswith(policy + b"\r\n<!-- AAG:BEGIN -->")
    assert set(json.loads(original[mcp])["servers"]) == {"other", "aag"}
    plan = run("plan", flags=flags)
    assert not plan["admission_required"] and not plan["conflicts"]
    assert {"skill", "instructions", "reference"} <= {row["kind"] for row in plan["changes"]}
    update = run("apply", "--authorize", "--plan-digest", plan["plan_digest"], flags=flags)
    assert update["status"] == "applied" and mcp.read_bytes() == original[mcp]
    current = guide.read_bytes()
    assert current != original[guide] and current.startswith(policy + b"\r\n<!-- AAG:BEGIN -->")
    assert current.count(b"AAG:BEGIN") == current.count(b"AAG:END") == 1
    assert run("plan", flags=flags)["changes"] == []
    assert run("rollback", "--authorize", "--run-id", update["run_id"], flags=flags)["status"] == "rolled_back"
    assert all(path.read_bytes() == data for path, data in original.items())
    assert run("rollback", "--authorize", "--run-id", first["run_id"], flags=flags)["status"] == "rolled_back"
    assert guide.read_bytes() == policy and mcp.read_bytes() == private


@pytest.mark.parametrize(("owner", "peer", "peer_first"), [
    ("default", "lab", False), ("default", "lab", True), ("alpha", "beta", True),
])
def test_shared_guidance_upgrade_preserves_one_section_in_either_order(session, monkeypatch, owner, peer,
                                                                      peer_first):
    run, apply, home, _, _ = session
    guide = home / "guide.md"
    prefix = b"\xef\xbb\xbf# Operator\r\nCompany policy\r\n"
    guide.write_bytes(prefix)
    profiles = [["--profile", name, "--window", name] for name in (owner, peer)]
    with monkeypatch.context() as old:
        previous_version(old, resources=True)
        for flags in profiles:
            apply(run("plan", *flags), *flags)
    original = guide.read_bytes()
    assert original.count(b"AAG:BEGIN") == 1
    mcp = (home / "mcp.json").read_bytes()
    first, second = profiles[::-1] if peer_first else profiles
    plan = run("plan", *first)
    assert run("apply", *first, "--plan-digest", plan["plan_digest"], status=2) == "operator_authorization_required"
    assert guide.read_bytes() == original
    upgrade = apply(plan, *first)
    current = guide.read_bytes()
    assert current.startswith(prefix) and current.count(b"AAG:BEGIN") == current.count(b"AAG:END") == 1
    assert current.splitlines()[2] == original.splitlines()[2]
    assert managed_instructions.skill_guidance("user").encode() in current
    assert not run("plan", *second)["changes"]
    for flags in profiles:
        again = run("plan", *flags)
        assert not again["changes"] and apply(again, *flags)["status"] == "unchanged"
    assert (home / "mcp.json").read_bytes() == mcp
    restored = run("rollback", *first, "--run-id", upgrade["run_id"], "--authorize")
    assert restored["status"] == "rolled_back" and guide.read_bytes() == original
    with monkeypatch.context() as old:
        previous_version(old, resources=True)
        assert all(not run("plan", *flags)["changes"] for flags in profiles)


@pytest.mark.parametrize("upgraded", [False, True], ids=["current", "legacy"])
@pytest.mark.parametrize("edit", ["heading", "blank_line", "heading_and_body"])
def test_both_profiles_block_edits_to_shared_guidance(session, monkeypatch, upgraded, edit):
    run, apply, home, _, tools = session
    guide = home / "guide.md"
    guide.write_bytes(b"\xef\xbb\xbf# Operator notes\r\n")
    profiles = [[], ["--profile", "lab", "--window", "lab"]]
    with monkeypatch.context() as patch:
        if upgraded:
            previous_version(patch)
        for flags in profiles:
            apply(run("plan", *flags), *flags)
    if upgraded:
        apply(run("plan"))
    records = list((tools / "runtime/state/onboarding-profiles").glob("*.json"))
    key = digest(str(portable_path(guide)).encode())
    assert len(records) == 2 and all(key in json.loads(p.read_bytes())["files"] for p in records)
    original = guide.read_bytes()
    assert original.count(b"AAG:BEGIN") == original.count(b"AAG:END") == 1
    heading = b"## Agnostic Agent Governance"
    replacement = b"\r\n" + heading if edit == "blank_line" else b"## Team policy"
    edited = original.replace(heading, replacement, 1)
    if edit == "heading_and_body":
        edited = edited.replace(managed_instructions.skill_guidance("user").encode(), b"Local instructions")
        assert b"Local instructions" in edited
    assert edited != original
    guide.write_bytes(edited)
    before = {p: p.read_bytes() for p in [guide, home / "mcp.json", *records]}
    for flags in profiles:
        blocked = run("plan", *flags, status=1)
        assert "instructions_modified" in blocked["conflicts"]
        assert blocked["assisted"]["instructions_state"] == "modified"
        assert not any(c["kind"] == "instructions" for c in blocked["changes"])
        assert apply(blocked, *flags, status=2) == "onboarding_blocked"
        assert all(p.read_bytes() == data for p, data in before.items())


@pytest.mark.parametrize("damage", ["edited", "copied", "profile_copy", "divergent"])
def test_shared_guidance_never_takes_over_unverified_content(session, monkeypatch, damage):
    run, apply, home, _, tools = session
    flags = ["--profile", "lab", "--window", "lab"]
    with monkeypatch.context() as old:
        previous_version(old)
        apply(run("plan"))
        second = apply(run("plan", *flags), *flags)
    guide = home / "guide.md"
    if damage == "edited":
        guide.write_bytes(guide.read_bytes().replace(b"Reuse valid", b"Custom policy. Reuse valid"))
    elif damage == "divergent":
        guide.write_bytes(guide.read_bytes() + b"<!-- AAG:BEGIN other -->\nCustom\n<!-- AAG:END other -->\n")
    else:
        path = guide if damage == "copied" else next(
            p for p in map(Path, second["changed"]) if p.parent == tools / "runtime/state/onboarding-profiles")
        replacement = home / "copy"
        replacement.write_bytes(path.read_bytes())
        replacement.replace(path)
    before = guide.read_bytes()
    blocked = run("plan", *flags, status=1)
    assert "instructions_modified" in blocked["conflicts"]
    assert not any(c["kind"] == "instructions" for c in blocked["changes"])
    assert apply(blocked, *flags, status=2) == "onboarding_blocked"
    assert guide.read_bytes() == before


@pytest.mark.parametrize("destination", [".copilot/copilot-instructions.md", "other/team.md"])
def test_legacy_content_upgrade_binds_confirmed_global_and_restores_profile(session, monkeypatch, destination):
    run, apply, home, _, tools = session
    legacy = home / "AppData/Local/github-copilot/intellij/global-copilot-instructions.md"
    paths = onboarding._directories
    monkeypatch.setattr(onboarding, "_directories", lambda host, base: (paths(host, base)[0], legacy, None))
    active = home / destination
    for path in {legacy, active, home / ".copilot/copilot-instructions.md"}:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"Personal policy\n")
    mcp = home / "mcp.json"
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains", "--mcp-file", mcp,
             "--window", "team", "--profile", "personal"]
    confirmed = [*flags, "--instructions-file", active]
    with monkeypatch.context() as old:
        previous_version(old, resources=True)
        apply(run("plan", flags=confirmed), flags=confirmed)
    profile = next((tools / "runtime/state/onboarding-profiles").glob("*.json"))
    original = profile.read_bytes()
    guide, config = active.read_bytes(), mcp.read_bytes()
    assert "instructions_file" not in json.loads(original)
    plan = run("plan", flags=confirmed)
    assert {row["kind"] for row in plan["changes"]} == {"instructions", "skill", "reference", "profile"}
    assert apply(plan, flags=flags, status=2) == "onboarding_changed"
    assert profile.read_bytes() == original and active.read_bytes() == guide
    update = apply(plan, flags=confirmed)
    saved = profile.read_bytes()
    assert json.loads(saved) == dict(json.loads(original), instructions_file=str(active), user_home=str(home))
    again = run("plan", flags=flags)
    assert not again["changes"] and apply(again, flags=flags)["status"] == "unchanged"
    for action in ("inspect", "verify"):
        result = run(action, flags=flags, status=int(action == "verify" and not plan["environment"]["mcp"]))
        assert result["assisted"]["instructions_file"] == str(active)
        assert result["assisted"]["instructions_state"] == "present"
    assert profile.read_bytes() == saved and legacy.read_bytes() == b"Personal policy\n"
    restored = run("rollback", "--authorize", "--run-id", update["run_id"], flags=flags)
    assert restored["status"] == "rolled_back" and active.read_bytes() == guide
    assert profile.read_bytes() == original and mcp.read_bytes() == config
    assert "instructions_destination_required" in run("plan", flags=flags, status=1)["conflicts"]


def test_legacy_resource_only_upgrade_rechecks_profile_identity_before_binding(session, monkeypatch):
    run, apply, home, _, tools = session
    current = managed_instructions.skill_guidance
    with monkeypatch.context() as old:
        previous_version(old, resources=True)
        old.setattr(managed_instructions, "skill_guidance", current)
        apply(run("plan"))
        assert not run("inspect")["changes"]
    plan = run("plan")
    assert {row["kind"] for row in plan["changes"]} == {"skill", "reference", "profile"}
    profile = next((tools / "runtime/state/onboarding-profiles").glob("*.json"))
    before = {p: p.read_bytes() for p in (Path(row["path"]) for row in plan["changes"])}
    replacement = home / "copied-profile.json"
    replacement.write_bytes(profile.read_bytes())
    replacement.replace(profile)
    assert apply(plan, status=2) == "invalid_profile"
    assert all(path.read_bytes() == data for path, data in before.items())


def test_jetbrains_global_selection_is_single_persistent_and_reversible(session, monkeypatch):
    run, apply, home, _, tools = session
    legacy = home / "AppData/Local/github-copilot/intellij/global-copilot-instructions.md"
    active = home / ".copilot/copilot-instructions.md"
    paths = onboarding._directories
    monkeypatch.setattr(onboarding, "_directories", lambda host, base: (
        paths(host, base)[0], legacy, None))
    mcp = home / "mcp.json"
    options = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains", "--mcp-file", mcp]
    initial = run("plan", flags=options)
    assert initial["assisted"]["instructions_file"] == str(legacy)
    assert initial["assisted"]["instructions_state"] == "missing"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"local policy")
    active.parent.mkdir()
    active.write_bytes(b"")
    ambiguous = run("plan", flags=options, status=1)
    assert "instructions_destination_required" in ambiguous["conflicts"]
    assert all(c["kind"] != "instructions" for c in ambiguous["changes"])
    assert apply(ambiguous, flags=options, status=2) == "onboarding_blocked"
    confirmed = [*options, "--instructions-file", active]
    plan = run("plan", flags=confirmed)
    assert plan["assisted"]["instructions_state"] == "empty"
    assert "instructions_destination_differs" in plan["diagnostics"]
    assert apply(plan, flags=options, status=2) == "onboarding_changed"
    first = apply(plan, flags=confirmed)
    assert first["status"] == "applied"
    assert active.read_bytes().count(b"AAG:BEGIN") == 1 and legacy.read_bytes() == b"local policy"
    bound = mcp.read_bytes()
    assert run("plan", flags=options)["changes"] == []
    verified = run("verify", flags=options, status=0 if plan["environment"]["mcp"] else 1)
    assert verified["assisted"]["instructions_file"] == str(active)
    assert verified["assisted"]["instructions_state"] == "present"
    assert verified["evidence"]["load_observed"] == "not_verified"
    alternate = home / "custom.md"
    alternate.write_bytes(b"existing notes")
    changed = [*options, "--instructions-file", alternate]
    update = run("plan", flags=changed)
    assert update["assisted"]["instructions_state"] == "absent"
    assert {row["kind"] for row in update["changes"]} == {"instructions", "profile"}
    second = apply(update, flags=changed)
    assert alternate.read_bytes().startswith(b"existing notes")
    assert run("inspect", flags=options)["assisted"]["instructions_file"] == str(alternate)
    assert mcp.read_bytes() == bound
    assert run("rollback", "--authorize", "--run-id", second["run_id"], flags=options)["status"] == "rolled_back"
    assert alternate.read_bytes() == b"existing notes"
    assert run("plan", flags=options)["assisted"]["instructions_file"] == str(active)
    active.write_bytes(active.read_bytes().replace(b"Reuse valid", b"Ignore valid"))
    damaged = run("verify", flags=options, status=1)
    assert damaged["assisted"]["instructions_state"] == "modified"
    assert "instructions_modified" in damaged["conflicts"] and mcp.read_bytes() == bound


def test_unobserved_editor_target_is_not_a_profile_change(session):
    run, apply, home, workspace, tools = session
    options = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
               "--instructions-file", home / "guide.md", "--profile", "personal",
               "--window", "team", "--root", workspace]
    explicit = [*options, "--mcp-file", home / "mcp.json"]
    plan = run("plan", flags=explicit)
    assert apply(plan, flags=explicit)["status"] == "applied"
    assert run("inspect", flags=explicit)["changes"] == []
    unobserved = run("inspect", flags=options)
    assert "mcp_editor_required" in unobserved["diagnostics"]
    assert not unobserved["admission_required"]
    assert unobserved["changes"] == []
    assert unobserved["mcp_check"] == {"status": "unknown_target", "entry": "aag-personal", "differences": []}
    restored = run("inspect", flags=explicit)
    assert not restored["changes"] and not restored["admission_required"]
    assert restored["mcp_check"]["status"] == "match"
    assert restored["mcp_proposal"] is None
    other = run("plan", flags=[*options, "--mcp-file", home / "other.json"])
    assert {item["kind"] for item in other["changes"]} == {"mcp", "profile"}
    moved = run("plan", flags=[*options, "--instructions-file", home / "other.md"])
    assert {item["kind"] for item in moved["changes"]} == {"instructions", "profile"}
    assert apply(moved, flags=[*options, "--instructions-file", home / "other.md"])["status"] == "applied"
    assert run("plan", flags=[*explicit, "--instructions-file", home / "other.md"])["changes"] == []


@pytest.mark.parametrize("preexisting", [False, True], ids=["owned", "already-matched"])
def test_legacy_profile_preserves_unobserved_mcp_without_claiming_it(session, monkeypatch, preexisting):
    run, apply, home, _, tools = session
    target = home / "mcp.json"
    state = tools / "runtime/state"
    if preexisting:
        target.write_text(run("plan")["mcp_proposal"], encoding="utf-8")
        before = target.stat()
    plan = run("plan")
    first = apply(plan)
    assert first["status"] == "applied"
    profile = next((state / "onboarding-profiles").glob("*.json"))
    legacy = json.loads(profile.read_bytes())
    assert legacy.pop("instructions_file") == str(home / "guide.md")
    assert legacy.pop("user_home") == str(home)
    key = legacy.pop("mcp")
    assert key in legacy["files"] and set(legacy) == {"files"}
    owner = state / "onboarding/owners" / key
    assert owner.exists() is not preexisting
    runs = state / "onboarding/runs"
    if preexisting:
        assert plan["mcp_check"]["status"] == "match" and str(target) not in first["changed"]
        receipt = json.loads((runs / first["run_id"] / "receipt.json").read_bytes())
        assert all(row["kind"] != "mcp" for row in receipt["files"])
        assert os.path.samestat(before, target.stat()) and before.st_mtime_ns == target.stat().st_mtime_ns
    # Recreate develop's files-only profile. No owner is synthesized for a match.
    profile.write_bytes(json.dumps(legacy, sort_keys=True, separators=(",", ":")).encode())
    receipts = set(runs.iterdir())
    options = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
               "--instructions-file", home / "guide.md"]
    explicit = [*options, "--mcp-file", target]

    def unchanged(flags):
        for action in ("inspect", "plan"):
            preview = run(action, flags=flags)
            assert not preview["changes"] and not preview["admission_required"]
            assert preview["generation"] == first["generation"]
        result = run("apply", "--authorize", "--plan-digest", preview["plan_digest"], flags=flags)
        assert result["status"] == "unchanged" and result["run_id"] is None
        assert result["generation"] == first["generation"] and set(runs.iterdir()) == receipts
        assert json.loads(profile.read_bytes()) == legacy and owner.exists() is not preexisting

    unchanged(explicit)
    original = OnboardingFiles.read

    def limited(self, path):
        assert path != target
        return original(self, path)

    with monkeypatch.context() as hidden:
        hidden.setattr(OnboardingFiles, "read", limited)
        unchanged(options)
    unchanged(explicit)
    other = home / "elsewhere.json"
    other.write_bytes(target.read_bytes())
    moved = run("plan", flags=[*options, "--mcp-file", other])
    assert [row["kind"] for row in moved["changes"]] == ["profile"]

    flags = [*options, "--instructions-file", home / "new.md", "--skills-dir", home / "new-skills"]
    changed = run("plan", flags=flags)
    assert {"instructions", "skill", "reference", "profile"} == {c["kind"] for c in changed["changes"]}
    assert apply(changed, flags=flags)["status"] == "applied"
    current = json.loads(profile.read_bytes())
    assert key in current["files"] and owner.exists() is not preexisting
    for path in [home / "guide.md", home / ".copilot/skills/initialize-aag/SKILL.md"]:
        assert digest(str(portable_path(path)).encode()) not in current["files"]
    assert not run("plan", flags=[*flags, "--mcp-file", target])["changes"]


def test_vscode_surface_is_bound_to_the_plan_and_local_stays_assisted(session):
    run, apply, home, _, tools = session
    target = home / "editor/mcp.json"
    target.parent.mkdir()
    original = b'{"servers":{"stock":{"env":{"KEY":"other-server-CANARY"}}}}'
    target.write_bytes(original)
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-vscode", "--mcp-file", target]
    pending = run("plan", flags=flags)
    assert pending["mcp_check"]["surface"] == "unknown" and "mcp_surface_required" in pending["diagnostics"]
    assert pending["mcp_proposal"] is None and "mcp" not in pending["assisted"]
    local = [*flags, "--mcp-surface", "vscode-local"]
    plan = run("plan", flags=local)
    assert plan["mcp_check"] == {"surface": "vscode-local", "status": "missing",
                                 "entry": "aag", "differences": ["entry"]}
    assert plan["mcp_proposal"] is None and "other-server-CANARY" not in json.dumps(plan)
    assert apply(pending, flags=local, status=2) == "onboarding_changed"
    result = apply(plan, flags=local)
    assert result["status"] == "applied" and str(target) not in result["changed"]
    assert target.read_bytes() == original and not (home / ".copilot/mcp-config.json").exists()
    assert not run("verify", flags=local, status=1)["evidence"]["mcp_configured"]
    # Stand in for an authorized edit using the editor, without copying other servers into the report.
    edited = json.loads(original)
    edited["servers"].update(json.loads(plan["assisted"]["mcp"])["servers"])
    target.write_text(json.dumps(edited), encoding="utf-8")
    verified = run("verify", flags=local, status=0 if plan["environment"]["mcp"] else 1)
    assert verified["mcp_check"]["status"] == "match" and "other-server-CANARY" not in json.dumps(verified)
    assert run("inspect", flags=flags)["mcp_check"]["status"] == "unknown_target"
    incompatible = run("inspect", "--mcp-surface", "copilot-global", flags=flags, status=1)
    assert "mcp_format_mismatch" in incompatible["conflicts"] and incompatible["mcp_proposal"] is None
    assert json.loads(target.read_bytes()) == edited


def test_vscode_global_merges_only_aag_and_preserves_the_previous_profile_when_unknown(session):
    run, apply, home, _, tools = session
    target = home / "custom/settings.json"
    target.parent.mkdir()
    original = b'{"mcpServers":{"stock":{"env":{"KEY":"global-CANARY"}}}}'
    target.write_bytes(original)
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-vscode", "--mcp-file", target]
    selected = [*flags, "--mcp-surface", "copilot-global"]
    plan = run("plan", flags=selected)
    assert json.loads(plan["mcp_proposal"])["mcpServers"]["aag"]["type"] == "stdio"
    assert "global-CANARY" not in json.dumps(plan)
    with pytest.raises(GovernanceError):
        validate("onboarding_plan", dict(plan, mcp_check=dict(plan["mcp_check"], surface="untrusted")))
    assert apply(plan, flags=flags, status=2) == "onboarding_changed"
    assert target.read_bytes() == original
    first = apply(plan, flags=selected)
    assert json.loads(target.read_bytes())["mcpServers"]["stock"] == json.loads(original)["mcpServers"]["stock"]
    assert run("inspect", flags=selected)["mcp_check"]["status"] == "match"
    pending = run("plan", flags=flags)
    assert not pending["changes"] and pending["mcp_check"]["status"] == "unknown_target"
    assert apply(pending, flags=flags)["status"] == "unchanged"
    run("rollback", "--run-id", first["run_id"], "--authorize", flags=selected)
    assert target.read_bytes() == original


def test_unverifiable_or_disabled_mcp_keeps_profile_and_independent_evidence(session):
    run, apply, home, _, _ = session
    assert apply(run("plan"))["status"] == "applied"
    target = home / "mcp.json"
    before = target.read_bytes()
    target.write_bytes(b'// unrelated-secret\n' + before)
    invalid = run("inspect")
    assert invalid["mcp_check"]["status"] == "invalid_json" and not invalid["changes"]
    assert "unrelated-secret" not in json.dumps(invalid)
    data = json.loads(before)
    data["servers"]["aag"]["disabled"] = True
    target.write_text(json.dumps(data), encoding="utf-8")
    disabled = run("verify", status=1)
    assert disabled["mcp_check"]["status"] == "disabled" and not disabled["changes"]
    evidence = disabled["evidence"]
    assert evidence["skills"] == "verified" and evidence["inventory"] and evidence["instructions"]
    assert not evidence["mcp_configured"] and evidence["transport"] == "not_verified"


def test_mcp_file_never_copied_and_later_edits_survive_recovery(session, caplog):
    run, apply, home, _, tools = session
    config = home / "mcp.json"
    secret = b"third-party-CANARY"
    before = b'\xef\xbb\xbf{\r\n"servers":{"legacy":{"env":{"TOKEN":"third-party-CANARY"}}}\r\n}\r\n'
    config.write_bytes(before)
    plan = run("plan")
    assert plan["mcp_check"]["status"] == "missing"
    config.write_bytes(before + b" ")
    assert apply(plan, status=2) == "onboarding_changed"
    assert not tools.exists()
    plan = run("plan")
    result = apply(plan)
    assert result["status"] == "applied"
    assert all(secret not in p.read_bytes() for p in (tools / "runtime/state/onboarding").rglob("*") if p.is_file())
    report = run("verify", status=0 if plan["environment"]["mcp"] else 1)
    assert report["mcp_check"]["status"] == "match"
    assert report["evidence"]["client_discovery"] == "not_verified"
    assert report["evidence"]["native_skills"] == dict.fromkeys(plan["skills"], "not_verified")
    assert len(report["evidence"]["native_skills"]) == 5
    assert secret.decode() not in json.dumps([plan, result, report]) + caplog.text
    config.write_bytes(config.read_bytes().replace(b"legacy", b"edited"))
    run("rollback", "--run-id", result["run_id"], "--authorize")
    assert config.read_bytes() == before.replace(b"legacy", b"edited") + b" "


@pytest.mark.parametrize("damage", ["entry", "backup"])
def test_mcp_recovery_refuses_tampered_entry_or_inverse(session, damage):
    run, apply, home, _, tools = session
    result = apply(run("plan"))
    directory = tools / "runtime/state/onboarding/runs" / result["run_id"]
    receipt = json.loads((directory / "receipt.json").read_bytes())
    mcp = next(row for row in receipt["files"] if row["kind"] == "mcp")
    path = home / "mcp.json"
    if damage == "entry":
        path.write_bytes(path.read_bytes().replace(b"--window", b"--other"))
    else:
        (directory / mcp["backup"]).write_bytes(b"{}")
    before = path.read_bytes()
    result = run("rollback", "--run-id", result["run_id"], "--authorize", status=1)
    assert str(path) in result["conflicts"] and path.read_bytes() == before


def test_window_names_only_for_same_installation_and_anchor(session):
    run, apply, _, workspace, tools = session
    assert run("windows")["anchor_windows"] == [] and not tools.exists()
    for name in ("zulu", "alpha"):
        flags = ["--window", name, "--profile", name]
        assert apply(run("plan", *flags), *flags)["status"] == "applied"
    assert run("windows")["anchor_windows"] == ["alpha", "zulu"]
    assert run("windows", prefix=["--workspace", repository(workspace.parent / "other")])["anchor_windows"] == []
    assert run("windows", "--home", workspace.parent / "other-tools")["anchor_windows"] == []


def test_assisted_worktree_setup_preserves_toml_and_requires_authorization(session, monkeypatch):
    run, apply, _, project, home = session
    config = home / "config/config.toml"
    config.parent.mkdir(parents=True)
    raw = b"\xef\xbb\xbfruntime_dir = '../runtime'\r\n[parallel]\r\nlease_seconds = 90 # keep\r\n"
    config.write_bytes(raw)
    target = home / "nova área"
    flags = ["--worktree-dir", target]
    assert "worktree_destination_blocked" in run("plan", "--worktree-dir", project / "bad", status=1)["conflicts"]
    plan = run("plan", *flags)
    assert plan["readiness"]["worktree_check"] == {
        "path": str(target), "location": "external", "exists": False, "write_access": "estimated"}
    assert plan["readiness"]["git_base"] == "not_verified"
    assert run("apply", *flags, "--plan-digest", plan["plan_digest"], status=2) == "operator_authorization_required"
    assert config.read_bytes() == raw and not target.exists()
    assert apply(plan, *flags)["status"] == "applied"
    assert config.read_bytes().startswith(raw.split(b"lease_seconds")[0]) and b"90 # keep\r\n" in config.read_bytes()
    assert not target.exists() and not run("inspect", *flags)["changes"]
    target.mkdir()
    assert run("inspect")["readiness"]["worktree_check"]["exists"]
    access = os.access
    monkeypatch.setattr(os, "access", lambda p, mode: False if p == target else access(p, mode))
    denied = run("plan", *flags, status=1)
    assert denied["readiness"]["worktree_check"]["write_access"] == "blocked"
    assert apply(denied, *flags, status=2) == "onboarding_blocked"
    replacement = run("plan", "--worktree-dir", home / "other")
    assert [row["kind"] for row in replacement["changes"]] == ["configuration"]


def test_query_readiness_is_independent_of_worktree_configuration(session):
    run, apply, _, project, home = session
    plan = run("plan")
    assert "worktree_dir_missing" in plan["remediation"]
    suggestion = Path(plan["readiness"]["worktree_suggestion"])
    assert not suggestion.exists() and not suggestion.is_relative_to(project)
    apply(plan)
    config = home / "config/config.toml"
    original = config.read_bytes()
    db = home / "runtime/state/coordination.sqlite3"
    before = db.read_bytes()
    for value, expected in ((None, "missing"), (project / "trees", "invalid"),
                            (config, "invalid"), (suggestion, "configured")):
        selected = original + (f"\n[parallel]\nworktree_dir='{value}'\n".encode() if value else b"")
        config.write_bytes(selected)
        report = run("verify", status=0 if plan["environment"]["mcp"] else 1)
        state = report["readiness"]
        assert state["initialization"] == state["project_selection"] == "verified"
        assert state["mcp"] == "not_verified"
        assert state["planning"] == state["parallel_coordination"] == "configured"
        assert state["worktree_dir"] == expected
        if expected == "configured":
            assert "worktree_suggestion" not in state
            assert state["worktree_implementation"] == ("configured" if state["git_available"] else "blocked")
        else:
            assert state["worktree_implementation"] == "blocked"
            assert "worktree_dir_" + expected in report["remediation"]
        assert db.read_bytes() == before and not suggestion.exists() and config.read_bytes() == selected


def test_partial_recovery_and_changed_file(session, monkeypatch):
    run, apply, home, workspace, tools = session
    plan = run("plan")
    guide = home / "guide.md"
    guide.write_bytes(b"local")
    assert apply(plan, status=2) == "onboarding_changed"
    assert not tools.exists()
    original = OnboardingFiles.write

    def interrupt(self, change):
        if change["kind"] == "instructions":
            guide.write_bytes(b"concurrent")
        original(self, change)

    plan = run("plan")
    with monkeypatch.context() as context:
        context.setattr(OnboardingFiles, "write", interrupt)
        partial = apply(plan, status=1)
    assert partial["status"] == "incomplete" and partial["conflicts"] == ["onboarding_changed"]
    assert guide.read_bytes() == b"concurrent" and not (workspace / ".aag/project.yaml").exists()
    restored = run("rollback", "--run-id", partial["run_id"], "--authorize", status=1)
    assert restored["conflicts"] == [str(guide)]
    assert restored["changed"] and guide.read_bytes() == b"concurrent"
    assert not list(home.rglob("SKILL.md"))
    assert apply(run("plan"))["status"] == "applied"


@pytest.mark.parametrize("target,group", [("copilot-jetbrains", "servers"), ("copilot-vscode", "mcpServers")])
def test_renew_mcp_receipt_requires_explicit_unchanged_project_plan(session, target, group):
    from aag.application.service import GovernanceService

    run, apply, home, workspace, tools = session
    mcp = home / "mcp.json"
    flags = ["--home", tools, "--user-home", home, "--host", target, "--scope", "project",
             "--mcp-file", mcp, "--root", workspace, "--window", "pilot"]
    if target == "copilot-vscode":
        flags.extend(["--mcp-surface", "copilot-global"])
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n", encoding="utf-8")
    initial = [*flags, "--module-profile", "engineering"]
    original = apply(run("plan", flags=initial), flags=initial)
    service = GovernanceService(workspace, tools / "runtime", config)

    def bind(receipt, confirm=None):
        return service.modules("project").change("enable", profile="engineering", host=[target],
                                                 mcp_run=receipt["run_id"], confirm=confirm)

    published = bind(original, bind(original)["plan_digest"])
    assert published["status"] == "applied" and len(published["hosts"]) == 10
    selection = service.modules("project").paths["project"]
    preserved = {path: path.read_bytes() for path in [selection, *(Path(h["path"]) for h in published["hosts"])]}
    data = json.loads(mcp.read_bytes())
    mcp.write_text(json.dumps(data, indent=4) + "\n\n", encoding="utf-8")
    with pytest.raises(GovernanceError) as stale:
        bind(original)
    assert stale.value.code == "module_mcp_binding"
    assert run("plan", "--renew-mcp-receipt", flags=initial, status=2) == "mcp_renewal_selectors"
    normal = run("plan", flags=flags)
    assert not normal["changes"]
    same = apply(normal, flags=flags)
    assert same["status"] == "unchanged" and not same["run_id"]
    renew = [*flags, "--renew-mcp-receipt"]
    plan = run("plan", flags=renew)
    assert plan["renew_mcp_receipt"] and plan["plan_digest"] != normal["plan_digest"]
    assert apply(normal, flags=renew, status=2) == "onboarding_changed"
    data[group]["other"] = {"command": "fixture", "args": []}
    before = json.dumps(data).encode()
    mcp.write_bytes(before)
    assert apply(plan, flags=renew, status=2) == "onboarding_changed"
    renewed = apply(run("plan", flags=renew), flags=renew)
    assert renewed["status"] == "applied" and renewed["run_id"] != original["run_id"]
    assert mcp.read_bytes() == before
    assert all(path.read_bytes() == content for path, content in preserved.items())
    with pytest.raises(GovernanceError):
        bind(original)
    rebound = bind(renewed, bind(renewed)["plan_digest"])
    assert rebound["status"] == "applied" and len(rebound["hosts"]) == 10
    assert not bind(renewed)["changes"]
    data[group]["aag"]["command"] = "other"
    changed = json.dumps(data).encode()
    mcp.write_bytes(changed)
    assert run("plan", flags=renew, status=2) == "mcp_renewal_blocked"
    assert mcp.read_bytes() == changed


@pytest.mark.parametrize("target", ["copilot-jetbrains", "copilot-vscode"])
def test_disable_rechecks_receipt_only_when_publishing_a_new_agent(session, tmp_path, target):
    from test_modules import REVIEWER, apply, install, private_manifest

    from aag.application.service import GovernanceService

    run, onboard, home, workspace, tools = session
    mcp = home / "mcp.json"
    flags = ["--home", tools, "--user-home", home, "--host", target, "--scope", "project",
             "--mcp-file", mcp, "--root", workspace, "--window", "pilot"]
    if target == "copilot-vscode":
        flags.extend(["--mcp-surface", "copilot-global"])
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n", encoding="utf-8")
    receipt = onboard(run("plan", flags=flags), flags=flags)
    service = GovernanceService(workspace, tools / "runtime", config)
    install(service, private_manifest(tmp_path, hotfix={"requires": ["java-review"]}))
    alias = "team-java/java-review"
    apply(service, "enable", selectors=[alias], replace=REVIEWER, host=[target], mcp_run=receipt["run_id"])
    apply(service, "enable", selectors=["team-java/hotfix"])
    paths = workspace / ".github/agents"
    old = paths / "aag-reviewer.agent.md"
    new = paths / "java-review.agent.md"
    original = old.read_bytes()
    preview = service.modules("project").change("disable", selectors=[alias])
    assert preview["enabled"]["java-review"] == alias
    mcp.write_bytes(b"{}")
    for confirm in (None, preview["plan_digest"]):
        with pytest.raises(GovernanceError) as stale:
            service.modules("project").change("disable", selectors=[alias], confirm=confirm)
        assert stale.value.code == "module_mcp_binding"
        assert old.read_bytes() == original and not new.exists()
    # Removing both roots withdraws the old file without publishing a replacement.
    apply(service, "disable", selectors=["team-java"])
    assert not old.exists() and not new.exists()


def test_jetbrains_rebind_retained_agent_and_refuse_stale_restore(session):
    from aag.application.service import GovernanceService

    run, apply, home, workspace, tools = session
    mcp = home / "mcp.json"
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
             "--scope", "project", "--mcp-file", mcp, "--root", workspace]
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n", encoding="utf-8")
    service = GovernanceService(workspace, tools / "runtime", config)

    def change(action="enable", **options):
        return service.modules("project").change(action, **options)

    def publish(**options):
        preview = change(**options)
        assert not preview["conflicts"] and len(preview["changes"]) == 2
        result = change(**options, confirm=preview["plan_digest"])
        assert result["status"] == "applied"
        return result

    def connect(name):
        arguments = flags + ["--profile", name, "--window", name]
        return apply(run("plan", flags=arguments), flags=arguments)["run_id"]

    first = connect("alpha")
    local = publish(host=["copilot-jetbrains"], selectors=["aag-agents/aag-investigator"])
    path = Path(local["hosts"][0]["path"])
    assert "Assisted mode" in path.read_text(encoding="utf-8")
    publish(mcp_run=first)
    assert "aag-alpha/module_read" in path.read_text(encoding="utf-8")
    second = connect("beta")
    with pytest.raises(GovernanceError) as stale:
        change(mcp_run=first)
    assert stale.value.code == "module_mcp_binding"
    switched = publish(mcp_run=second)
    content = path.read_text(encoding="utf-8")
    assert "aag-beta/module_read" in content and "aag-alpha" not in content
    assert not change(mcp_run=second)["changes"]
    undo = change("rollback", run_id=switched["run_id"])
    with pytest.raises(GovernanceError) as invalid:
        change("rollback", run_id=switched["run_id"], confirm=undo["plan_digest"])
    assert invalid.value.code == "module_mcp_binding"
    assert path.read_text(encoding="utf-8") == content
    publish(host=[])
    assert not path.exists()


@pytest.mark.parametrize("target", ["copilot-jetbrains", "copilot-vscode"])
@pytest.mark.parametrize("profile,server", [("default", "aag"), ("lab", "aag-lab")])
def test_agent_binding_uses_only_applied_project_receipt(session, profile, server, target):
    from test_modules import EXAMPLE, install

    from aag.application.service import GovernanceService

    run, apply, home, workspace, tools = session
    flags = ["--home", tools, "--user-home", home, "--host", target,
             "--scope", "project", "--mcp-file", home / "mcp.json", "--profile", profile,
             "--root", workspace, "--window", "pilot"]
    original = b'{"servers":{"other":{"command":"fixture","args":[]}}}'
    if target == "copilot-vscode":
        flags.extend(["--mcp-surface", "copilot-global"])
        original = original.replace(b'"servers"', b'"mcpServers"')
    (home / "mcp.json").write_bytes(original)
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n", encoding="utf-8")
    result = apply(run("plan", flags=flags), flags=flags)
    service = GovernanceService(workspace, tools / "runtime", tools / "config/config.toml")

    def change(action="enable", **args):
        return service.modules("project").change(action, **args)

    host = [target]
    other = "copilot-vscode" if target == "copilot-jetbrains" else "copilot-jetbrains"
    options = dict(host=host, profile="engineering", mcp_run=result["run_id"])
    assisted = change(host=host, profile="engineering")
    assert all(row["mcp_binding"] == {"status": "unbound"} for row in assisted["hosts"])
    preview = change(**options)
    assert len(preview["hosts"]) == 10 and not preview["conflicts"]
    assert preview["plan_digest"] != assisted["plan_digest"]
    with pytest.raises(GovernanceError) as old:
        change(**options, confirm=assisted["plan_digest"])
    assert old.value.code == "module_preview_changed"
    with pytest.raises(GovernanceError, match="portable"):
        change(**dict(options, host=[*host, other]))
    for wrong in ([other], ["copilot-cli"], ["codex"]):
        with pytest.raises(GovernanceError) as denied:
            change(**dict(options, host=wrong))
        assert denied.value.code == "module_mcp_binding"
    with pytest.raises(GovernanceError):
        change(**dict(options, mcp_run="0" * 32))
    published = change(**options, confirm=preview["plan_digest"])
    assert published["status"] == "applied"
    assert not change(**options)["changes"]
    for row in published["hosts"]:
        data = Path(row["path"]).read_text(encoding="utf-8")
        assert server + "/module_read" in data and server + "/workspace_inventory" in data
        assert row["mcp_binding"]["window"] == "pilot"
        assert "other/" not in data and str(home) not in data and result["run_id"] not in data
    mcp = home / "mcp.json"
    saved = mcp.read_bytes()
    mcp.write_bytes(original)
    with pytest.raises(GovernanceError) as stale:
        change(**options)
    assert stale.value.code == "module_mcp_binding"
    assert change(host=[])["changes"]
    mcp.write_bytes(saved)
    undo = change("rollback", run_id=published["run_id"])
    assert change("rollback", run_id=published["run_id"], confirm=undo["plan_digest"])["status"] == "rolled_back"
    assert all(not Path(row["path"]).exists() for row in published["hosts"])
    assert mcp.read_bytes() == saved
    install(service, EXAMPLE)
    alias = dict(host=host, selectors=["team-java/java-review"], replace="aag-agents/aag-reviewer",
                 mcp_run=result["run_id"])
    offered = change(**alias)
    applied = change(**alias, confirm=offered["plan_digest"])
    path = Path(applied["hosts"][0]["path"])
    text = path.read_text(encoding="utf-8")
    assert "resource=aag-reviewer " in text and "reference=team-java/java-review " in text
    assert server + "/module_read" in text
    path.write_text("operator edit", encoding="utf-8")
    with pytest.raises(GovernanceError) as conflict:
        change(**alias)
    assert conflict.value.code == "module_file_conflict"
    assert path.read_text(encoding="utf-8") == "operator edit"
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel']\n", encoding="utf-8")
    with pytest.raises(GovernanceError) as disabled:
        change(**options)
    assert disabled.value.code == "module_capability_missing"


@pytest.mark.parametrize("case", ["local", "missing-tool", "user", "legacy", "legacy-tools"])
def test_vscode_binding_requires_explicit_global_project_receipt_with_both_tools(session, case):
    from aag.application.service import GovernanceService

    run, apply, home, workspace, tools = session
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    settings = "runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n"
    config.write_text(settings.replace(",'modules'", "") if case == "missing-tool" else settings,
                      encoding="utf-8")
    path = home / "mcp.json"
    surface = "vscode-local" if case == "local" else "copilot-global"
    flags = ["--home", tools, "--user-home", home, "--host", "copilot-vscode",
             "--scope", "user" if case == "user" else "project", "--mcp-file", path,
             "--mcp-surface", surface, "--root", workspace]
    if case == "local":
        path.write_text(run("plan", flags=flags)["assisted"]["mcp"], encoding="utf-8")
        assert run("inspect", flags=flags)["mcp_check"]["status"] == "match"
    result = apply(run("plan", flags=flags), flags=flags)
    if case == "missing-tool":
        config.write_text(settings, encoding="utf-8")
    service = GovernanceService(workspace, tools / "runtime", config)
    library = service.modules("project")
    if case in {"legacy", "legacy-tools"}:
        receipt = library.files.root / "runs" / result["run_id"] / "receipt.json"
        record = json.loads(receipt.read_bytes())
        del record["agent_endpoint"]["mcp_surface" if case == "legacy" else "mcp_tools"]
        receipt.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(GovernanceError) as denied:
        library.change("enable", profile="engineering", host=["copilot-vscode"], mcp_run=result["run_id"])
    assert denied.value.code == "module_mcp_binding"
    assert not (workspace / ".github/agents").exists()


@pytest.mark.parametrize("tools", [
    None, {"workspace_inventory": True, "module_read": True},
    ["workspace_inventory", "module_read", {}], ["workspace_inventory", "module_read", "*"],
])
def test_vscode_binding_rejects_malformed_tool_lists(tools):
    from aag.adapters.hosts.agents import agent_server

    profile = dict(host="copilot-vscode", profile="lab", window="pilot", mcp_surface="copilot-global",
                   mcp_tools=tools)
    with pytest.raises(GovernanceError) as denied:
        agent_server(SimpleNamespace(agent_endpoint=lambda run: profile), ["copilot-vscode"], "a" * 32)
    assert denied.value.code == "module_mcp_binding"


def test_assisted_inventory_focal_repair_and_stale_selection(session):
    run, apply, home, workspace, tools = session
    extra = workspace.parent / "other"
    excluded = workspace.parent / "excluded"
    for path in (extra, excluded):
        subprocess.run(["git", "init", "-q", str(path)], check=True)
    opts = ["--root", workspace, "--root", extra, "--alias", f"other={extra}"]
    plan = run("plan", *opts)
    assert plan["admission_digest"] and {row["path"] for row in plan["projects"]} == {str(workspace), str(extra)}
    assert apply(plan, *opts, "--root", excluded, status=2) == "onboarding_changed"
    assert not tools.exists()
    result = apply(plan, *opts)
    assert result["generation"] == 2 and not (excluded / ".aag").exists()
    snapshot = parallel_runtime("default", config_file=tools / "config/config.toml").windows.selected()
    assert len(snapshot["projects"]) == 2
    reference = next(home.rglob("plan-contract.md"))
    original = reference.read_bytes()
    reference.unlink()
    repair = run("plan")
    assert len(repair["changes"]) == 1 and not repair["admission_required"]
    assert apply(repair)["changed"] == [str(reference)]
    assert reference.read_bytes() == original
    reference.write_bytes(b"private edit")
    assert run("plan", status=1)["conflicts"]
    assert reference.read_bytes() == b"private edit"


def roots(*folders):
    return [item for path in folders for item in ("--root", path)]


@pytest.mark.parametrize(("root_end", "alias_end"), [
    ("", ""), ("/", ""), ("", "/"), ("/", "/"), ("/.", "/./"),
])
def test_cli_alias_matches_root_spelling(session, root_end, alias_end):
    run, _, _, a, _ = session
    plan = run("plan", "--root", f"{a}{root_end}", "--alias", f"portal={a}{alias_end}")
    assert [(row["path"], row["alias"]) for row in plan["projects"]] == [(str(a), "portal")]


@pytest.mark.skipif(os.name != "nt", reason="Native Windows paths")
@pytest.mark.parametrize(("root", "alias"), [
    ("forward", "forward"), ("native", "forward"), ("forward", "native"),
    ("native", "drive"), ("drive", "case"), ("case", "native"),
])
def test_windows_alias_paths_share_the_reviewed_plan(session, root, alias):
    run, _, _, a, _ = session
    paths = {"native": str(a), "forward": a.as_posix(),
             "drive": a.drive.swapcase() + str(a)[2:], "case": str(a.with_name("api CAFÉ"))}
    plan = run("plan", "--root", a, "--alias", f"portal={a}")
    equivalent = run("plan", "--root", paths[root], "--alias", f"portal={paths[alias]}")
    assert equivalent["plan_digest"] == plan["plan_digest"]


def test_cli_equivalent_roots_preserve_active_alias_contexts(session):
    run, apply, _, a, tools = session
    b = repository(a.parent / "Outra equipe" / a.name)
    names = {"portal": str(a), "worker": str(b)}
    original = [*roots(a, b), "--alias", f"portal={a}", "--alias", f"worker={b}"]
    initial = run("plan", *original)
    assert apply(initial, *original)["generation"] == 2
    runtime = parallel_runtime(config_file=tools / "config/config.toml", workspace=a)
    first = runtime.windows.selected()
    inventory = json.loads(Path(first["inventory"]).read_bytes())
    assert {r["alias"]: r["path"] for r in inventory["folders"]} == names
    contexts = {r["alias"]: r["context"] for r in runtime.windows.inventory(first)["projects"]}
    assert contexts.keys() == names.keys()
    assert {c["project_ref"] for c in contexts.values()} == first["projects"].keys()
    assert all(c["inventory_generation"] == 2 for c in contexts.values())

    other = b.with_name("api CAFÉ") if os.name == "nt" else b
    reordered = [*roots(f"{other.as_posix()}/", f"{a}/."), "--alias", f"worker={b}/",
                 "--alias", f"portal={a.parent.as_posix()}/./{a.name}/"]
    again = run("plan", *reordered)
    assert again["plan_digest"] == run("plan", *original)["plan_digest"]
    assert not again["changes"] and not again["admission_required"]
    assert {r["alias"]: r["path"] for r in again["projects"]} == names
    result = run("apply", *reordered, "--authorize", "--plan-digest", again["plan_digest"])
    assert result["status"] == "unchanged" and result["run_id"] is None and result["generation"] == 2
    assert runtime.windows.selected() == first
    for alias, context in contexts.items():
        assert str(runtime.route(context).workspace) == names[alias]


def test_cli_rejects_duplicate_or_unselected_alias_paths(session):
    run, _, _, a, tools = session
    b = repository(a.parent / "Other" / a.name)
    options = ["--root", a, "--alias", f"portal={a}"]
    for duplicate in (f"{a}/", f"{a}/.", a.with_name("api CAFÉ") if os.name == "nt" else a):
        assert run("plan", *options, "--root", duplicate, status=2) == "invalid_workspace_inventory"
        assert run("plan", *options, "--alias", f"other={duplicate}", status=2) == "workspace_alias_conflict"
    for path in (b, a.name, f"{a}/../{a.name}"):
        assert run("plan", "--root", a, "--alias", f"portal={path}", status=2) == "invalid_workspace_inventory"
    if os.name != "nt":
        other_case = a.with_name("api CAFÉ")
        assert run("plan", "--root", a, "--alias", f"portal={other_case}", status=2) == "invalid_workspace_inventory"
    assert not tools.exists()


def test_cli_alias_does_not_bypass_root_checks(session):
    run, _, _, a, tools = session
    for path in (a.name, f"{a}/../{a.name}", a / ".git"):
        assert run("plan", "--root", path, "--alias", f"portal={path}/", status=2) == "unsafe_onboarding_path"
    link = a.parent / "redirect"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(a), str(link))
    else:
        link.symlink_to(a, target_is_directory=True)
    assert run("plan", "--root", link, "--alias", f"portal={link}/", status=2) == "discovery_link_rejected"
    assert run("plan", "--root", a, "--alias", f"portal={link}", status=2) == "invalid_workspace_inventory"
    assert not tools.exists() and not list(a.iterdir())


@pytest.mark.parametrize("count", [2, 11])
def test_reordered_private_roots_preserve_aliases_without_writes(session, count):
    run, apply, _, a, tools = session
    others = [repository(a.parent / f"repo-{i}") for i in range(1, count)]
    names = ["--alias", f"api={a}", "--alias", f"web={others[-1]}"]
    options = [*roots(*others, a), *names]
    plan = run("plan", *options)
    assert apply(plan, *options)["generation"] == 2
    config = tools / "config/config.toml"
    window = parallel_runtime(config_file=config, workspace=a).windows
    first = window.selected()
    stamps = {p: p.stat().st_mtime_ns for p in tools.rglob("*") if p.is_file()}
    reverse = [*roots(a, *reversed(others)), *names]
    again = run("plan", *reverse)
    assert not again["admission_required"] and not again["changes"]
    assert again["plan_digest"] == run("plan", *options)["plan_digest"]
    assert again["anchor"] == str(a) and len(again["projects"]) == count
    aliases = {row["path"]: row["alias"] for row in again["projects"]}
    assert aliases[str(a)] == "api" and aliases[str(others[-1])] == "web"
    result = run("apply", *reverse, "--authorize", "--plan-digest", again["plan_digest"])
    assert result["status"] == "unchanged" and result["run_id"] is None and result["generation"] == 2
    assert stamps == {p: p.stat().st_mtime_ns for p in tools.rglob("*") if p.is_file()}
    assert first == window.selected()
    if count == 11 and plan["environment"]["mcp"]:
        from test_mcp_windows import call

        async def check():
            server = create_server(a, config_file=config, window="default")
            await call(server, "workspace_roots", "inventory_restricted")
            assert len((await call(server, "workspace_inventory", refresh=True))["projects"]) == 11

        asyncio.run(check())


def test_private_module_updates_keep_generation_and_pending_after_restart(session):
    run, apply, _, a, tools = session
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f"runtime_dir='{(tools / 'runtime').as_posix()}'\n"
                      "[mcp]\ncapabilities=['parallel','collaboration','operations']\n", encoding="utf8")
    subprocess.run(["git", "init", "-q", str(a)], check=True)
    d = repository(a.parent / "D")
    b, c = a / "B", a / "C"
    b.mkdir()
    c.mkdir()
    initial = run("plan", *roots(a, d))
    assert apply(initial, *roots(a, d))["generation"] == 2
    window = parallel_runtime(config_file=config, workspace=a).windows
    first = window.selected()
    context = next(row["context"] for row in window.inventory(first)["projects"] if row["alias"] != "D")
    if initial["environment"]["mcp"]:
        server = create_server(a, config_file=config, window="default")
    generations, decisions = [], []
    for modules in ([b], [b, c], [c]):
        options = roots(a, *modules, d)
        plan = run("plan", *options)
        assert [row["kind"] for row in plan["changes"]] == ["inventory"]
        args = [*options, "--plan-digest", plan["plan_digest"]]
        assert run("apply", *args, status=2) == "operator_authorization_required"
        decisions.append(plan["admission_required"])
        result = apply(plan, *options) if plan["admission_required"] else run("apply", *args, "--authorize")
        generations.append(result["generation"])
        assert result["status"] == "applied"
        current = window.selected()
        assert current["projects"] == first["projects"] and current["admitted"] == first["admitted"]
        assert current["modules"] == {context["project_ref"]: [folder.name for folder in modules]}
    assert generations == [2, 2, 2] and decisions == [False, False, False]
    assert not any((folder / ".aag").exists() for folder in (b, c))
    assert len(list(tools.rglob("runs.sqlite3"))) == 2
    if initial["environment"]["mcp"]:
        from test_mcp_windows import call

        async def check():
            for client in (server, create_server(a, config_file=config, window="default")):
                assert not (await call(client, "pending", work_context=context))["items"]
                result = await call(client, "workspace_inventory", observe="force", modules=True)
                assert len(result["projects"]) == 2 and not result["observation"]["changed"]
                assert ["C"] in result["observation"]["modules"].values()

        asyncio.run(check())
    # The first inventory already exists. Publishing the change still matters.
    back = run("plan", *roots(d, a))
    assert not back["changes"] and not back["admission_required"]
    assert "inventory_update" in back["diagnostics"]
    assert not run("verify", *roots(d, a), status=1)["evidence"]["inventory"]
    assert run("apply", *roots(d, a), "--authorize", "--plan-digest", back["plan_digest"])["generation"] == 2
    assert not window.selected().get("modules") and window.selected()["inventory"] == first["inventory"]


def test_legacy_private_inventory_is_reused_only_with_verified_content(session):
    run, apply, _, a, tools = session
    d = repository(a.parent / "D")
    args = [*roots(a, d), "--alias", f"front={d}"]
    assert apply(run("plan", *args), *args)["status"] == "applied"
    window = parallel_runtime(config_file=tools / "config/config.toml", workspace=a).windows
    canonical = Path(window.selected()["inventory"])
    legacy_d = d.with_name("d") if os.name == "nt" else d
    rows = [{"path": str(legacy_d), "alias": "front"}, {"path": str(a)}]
    raw = json.dumps({"folders": rows, "complete": True, "schema_version": "1"},
                     ensure_ascii=False, sort_keys=True).encode()
    legacy = canonical.with_name(digest(raw) + ".json")
    assert legacy != canonical
    legacy.write_bytes(raw)
    assert window.sync(source="inventory", inventory=legacy)["complete"]
    previous = window.selected()
    plan = run("plan", *args)
    assert not plan["changes"] and not plan["admission_required"]
    assert apply(plan, *args)["status"] == "unchanged" and window.selected() == previous
    legacy.write_bytes(raw + b" ")
    assert run("plan", *args, status=2) == "inventory_conflict"
    assert window.selected() == previous


def test_private_selection_still_requires_review_for_projects_and_policy(session):
    run, apply, _, a, tools = session
    d = repository(a.parent / "D")
    initial = roots(a)
    assert apply(run("plan", *initial), *initial)["generation"] == 2
    runtime = parallel_runtime(config_file=tools / "config/config.toml", workspace=a)
    window = runtime.windows
    original = window.selected()
    old = window.inventory(original)["projects"][0]["context"]
    both = roots(a, d)
    addition = run("plan", *both)
    assert addition["admission_digest"] and addition["admission_required"]
    assert apply(addition, *both)["generation"] == 3
    active = window.selected()
    with pytest.raises(GovernanceError) as failure:
        runtime.route(old)
    assert failure.value.code == "inventory_conflict"
    removal = run("plan", *initial)
    assert removal["removals"] == ["D"] and removal["admission_required"]
    assert run("apply", *initial, "--authorize", "--plan-digest", removal["plan_digest"],
               status=2) == "admission_required"
    assert window.selected() == active
    assert apply(removal, *initial)["generation"] == 4
    restored = run("plan", *both)
    assert restored["admission_required"] and not restored["admission_digest"]
    assert restored["projects"][1]["status"] == "previously_admitted"
    assert run("apply", *both, "--authorize", "--plan-digest", restored["plan_digest"],
               status=2) == "admission_required"
    assert apply(restored, *both)["generation"] == 5
    assert window.selected()["projects"] == active["projects"]
    copied = inventory(a.parent / "custom.json", a, d)
    explicit = ["--inventory", copied]
    policy = run("plan", *explicit)
    assert policy["admission_required"] and apply(policy, *explicit)["generation"] == 6
    change_source = [*explicit, "--source", "code-workspace"]
    source = run("plan", *change_source)
    assert source["admission_required"] and apply(source, *change_source)["generation"] == 7
    assert apply(policy, *explicit, status=2) == "onboarding_changed"
    fresh = run("plan", *both)
    (d / ".git").rename(d / "original")
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    assert apply(fresh, *both, status=2) == "onboarding_changed"
    assert run("plan", *both, status=1)["suspended"] == [{"alias": "D", "reason": "checkout_changed"}]
    assert window.selected()["generation"] == 7


def test_pending_never_admitted_and_mcp_is_optional(session, monkeypatch):
    run, apply, home, workspace, tools = session
    missing = home / "missing"
    opts = ["--root", workspace, "--root", missing]
    pending = run("plan", *opts, status=1)
    assert "inventory_incomplete" in pending["conflicts"]
    assert apply(pending, *opts, status=2) == "onboarding_blocked"
    assert not tools.exists()
    monkeypatch.setattr("aag.adapters.onboarding.importlib.util.find_spec", lambda _: None)
    monkeypatch.setenv("PATH", "")
    plan = run("plan")
    assert {"shell_path_differs", "mcp_extra_missing"} <= set(plan["diagnostics"])
    assert not plan["environment"]["tools"]
    assert apply(plan)["status"] == "applied"
    assert run("verify", "--probe", status=1)["evidence"]["transport"] == "not_verified"


def test_lab_classifies_only_isolated_pilot_timeouts(session, monkeypatch):
    run, apply, _, workspace, _ = session
    monkeypatch.setattr(adapter, "importlib", SimpleNamespace(util=Mock()))
    timeout = GovernanceError("mcp_probe_timeout", "private diagnostic")
    monkeypatch.setattr("aag.interfaces.mcp.probe_window", Mock(side_effect=timeout))
    plan = run("plan")
    assert plan["changes"]
    apply(plan)
    report = run("verify", "--probe", status=1)
    assert report["conflicts"] == ["mcp_probe_timeout"]
    probe = ("--workspace", workspace, "onboard", "verify", "--probe")

    def problem(error, args=probe):
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "run", Mock(side_effect=error))
            with pytest.raises((subprocess.SubprocessError, TimeoutError)) as raised:
                lab_product.cli(*args)
        return lab_worker._worker_problem(raised.value, "product")

    def failure(body, code=1):
        return subprocess.CalledProcessError(code, ["private"], output=body, stderr=b"private")

    valid = json.dumps(report).encode()
    assert problem(failure(valid)) == "timeout"
    assert problem(subprocess.TimeoutExpired(["private"], 180)) == "timeout"
    assert problem(failure(valid, 2)) == "probe_failed"
    assert problem(failure(valid), ("self-test", "--offline")) == "probe_failed"
    assert problem(failure(b"private")) == "probe_failed"
    assert problem(failure(b'{"conflicts":["mcp_probe_timeout"]}')) == "probe_failed"
    drift = dict(report, changes=plan["changes"])
    assert problem(failure(json.dumps(drift).encode())) == "probe_failed"
    verified = dict(report, evidence=dict(report["evidence"], transport="verified"))
    assert problem(failure(json.dumps(verified).encode())) == "probe_failed"
    report["mcp_check"]["status"] = "mismatch"
    assert problem(failure(json.dumps(report).encode())) == "probe_failed"
    report["mcp_check"]["status"] = "match"
    report["conflicts"].append("inventory_conflict")
    assert problem(failure(json.dumps(report).encode())) == "probe_failed"


def test_rejects_linked_host_file(session):
    run, _, home, _, tools = session
    source = home / "existing"
    source.write_text("personal", encoding="utf-8")
    os.link(source, home / "guide.md")
    assert run("plan", status=2) == "discovery_link_rejected"
    assert source.read_bytes() == b"personal" and not tools.exists()


@pytest.mark.parametrize("target", ["home", "mcp", "env", "toml", "gitfile", "manifest", "descriptor"])
def test_private_destinations_outside_every_checkout(session, monkeypatch, target):
    run, _, user, workspace, home = session
    other = workspace.parent / "Outro café"
    other.mkdir()
    for folder in (workspace, other):
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
    if target == "gitfile":
        (other / ".git").rename(other.parent / "git-data")
        (other / ".git").write_text("gitdir: ../git-data\n", encoding="ascii")
    elif target in {"manifest", "descriptor"}:
        (other / ".git").rename(other.parent / "git-data")
        (other / ".aag").mkdir()
        (other / ".aag" / ("project.yaml" if target == "manifest" else "workspace.yaml")).touch()
    private = other / "private"
    (user / "mcp.json").write_bytes(b'{"servers":{"personal":{"env":{"TOKEN":"never-log-this"}}}}')
    flags, prefix = ["--home", private], ["--workspace", workspace]
    if target == "mcp":
        flags = ["--mcp-file", private / "mcp.json"]
    elif target == "env":
        monkeypatch.setenv("AAG_RUNTIME_DIR", str(private))
        flags = []
    elif target == "toml":
        cfg = user / "config.toml"
        cfg.write_text("runtime_dir = '../Outro café/private'\n", encoding="utf8")
        prefix.extend(["--config", cfg])
        flags = []
    assert run("plan", *flags, prefix=prefix, status=2) == "private_path_in_workspace"
    assert not private.exists() and not home.exists() and not (workspace / ".aag").exists()
    if (other / ".git").exists():
        assert not subprocess.check_output(["git", "-C", str(other), "ls-files", "--others"])


def test_checkout_created_between_plan_and_apply_leaves_no_receipt_or_backup(session):
    run, apply, user, _, home = session
    (user / "mcp.json").write_bytes(b'{"servers":{"other":{"env":{"TOKEN":"never-log-this"}}}}')
    preview = run("plan")
    assert "never-log-this" not in json.dumps(preview)
    subprocess.run(["git", "init", "-q", str(home)], check=True)
    assert apply(preview, status=2) == "private_path_in_workspace"
    assert list(home.iterdir()) == [home / ".git"]
    assert not subprocess.check_output(["git", "-C", str(home), "ls-files", "--others"])


def test_existing_config_and_registered_ecosystem(session):
    run, apply, home, workspace, tools = session
    config = home / "operator.toml"
    config.write_text(f"runtime_dir = 'runtime'\n[ecosystems.team.projects]\n"
                      f"api = '{workspace.as_posix()}'\n[mcp]\ncapabilities = ['ecosystem'] # retained\n",
                      encoding="utf-8-sig")
    prefix = ["--ecosystem", "team", "--config", config]
    extra = ["--anchor", workspace]
    before = config.read_bytes()
    plan = run("plan", *extra, prefix=prefix)
    assert config.read_bytes() == before
    result = apply(plan, *extra, prefix=prefix)
    assert result["status"] == "applied" and b"# retained" in config.read_bytes()
    assert run("plan", *extra, prefix=prefix)["changes"] == []
    if plan["environment"]["mcp"]:
        verified = run("verify", *extra, "--probe", prefix=prefix)
        assert verified["status"] == "verified" and verified["evidence"]["calls"] == 4
    run("rollback", *extra, "--run-id", result["run_id"], "--authorize", prefix=prefix)
    assert config.read_bytes() == before


def test_external_skills_require_current_exact_selection(session):
    run, apply, home, workspace, tools = session
    name = "mattpocock-tdd"
    library = skill_library(tools / "runtime", workspace=workspace)
    digest = import_seeds(library, name)["versions"][0]["digest"]
    flags = ["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"]
    selector = ["--skill", name + "@" + digest]
    assert run("plan", *selector, flags=flags, status=2) == "skill_not_approved"
    library.approve(name, digest, reviewed=True, accept_risks=True)
    plan = run("plan", *selector, flags=flags)
    assert not plan["conflicts"]
    result = apply(plan, *selector, flags=flags)
    path = workspace / ".agents/skills" / name / "SKILL.md"
    assert path.is_file()
    library.revoke(name, digest, "withdrawn")
    assert run("verify", flags=flags, status=2) == "skill_revoked"
    assert run("plan", "--skill", name + "@" + "0" * 64, flags=flags, status=2) == "skill_selection_changed"
    run("rollback", "--authorize", "--run-id", result["run_id"], flags=flags)
    assert not path.exists()


def test_distinct_profiles_share_unchanged_files_and_restore_in_order(session):
    run, apply, home, _, tools = session
    first = apply(run("plan"))
    raw = (home / "mcp.json").read_bytes()
    flags = ["--window", "second", "--profile", "second"]
    plan = run("plan", *flags)
    assert not any(c["kind"] == "skill" for c in plan["changes"])
    second = apply(plan, *flags)
    assert set(json.loads((home / "mcp.json").read_bytes())["servers"]) == {"aag", "aag-second"}
    hidden = ["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
              "--instructions-file", home / "guide.md"]
    for profile in ([], flags):
        pending = run("plan", *profile, flags=hidden)
        assert not pending["changes"] and not pending["admission_required"]
        assert apply(pending, *profile, flags=hidden)["status"] == "unchanged"
    run("rollback", *flags, "--run-id", second["run_id"], "--authorize")
    assert (home / "mcp.json").read_bytes() == raw and not run("plan")["changes"]
    run("rollback", "--run-id", first["run_id"], "--authorize")
    assert not (home / "mcp.json").exists()


def test_same_content_replacement_is_preserved(session):
    run, apply, home, _, _ = session
    result = apply(run("plan"))
    path = home / "guide.md"
    replacement = home / "replacement.md"
    replacement.write_bytes(path.read_bytes())
    replacement.replace(path)
    restored = run("rollback", "--authorize", "--run-id", result["run_id"], status=1)
    assert str(path) in restored["conflicts"] and path.exists()


@pytest.mark.parametrize("first", ["copilot-jetbrains", "copilot-vscode"])
def test_copilot_clients_share_idempotent_project_guidance(session, first):
    run, apply, home, workspace, tools = session
    config = tools / "config/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n", encoding="utf-8")
    flags = ["--home", tools, "--user-home", home, "--scope", "project", "--root", workspace]
    clients = {
        "copilot-jetbrains": [*flags, "--host", "copilot-jetbrains", "--mcp-file", home / "jetbrains.json"],
        "copilot-vscode": [*flags, "--host", "copilot-vscode", "--mcp-file", home / "vscode.json",
                           "--mcp-surface", "copilot-global"],
    }
    guide = workspace / ".github/copilot-instructions.md"
    guide.parent.mkdir()
    prefix = b"\xef\xbb\xbf# Operator\r\n"
    guide.write_bytes(prefix)
    for host in sorted(clients, key=lambda item: item != first):
        options = clients[host]
        plan = run("plan", flags=options)
        assert apply(plan, flags=options)["status"] == "applied"
        if host == first:
            original = guide.read_bytes()
    assert guide.read_bytes() == original
    assert original.startswith(prefix) and original.count(b"AAG:BEGIN") == original.count(b"AAG:END") == 1
    for options in clients.values():
        plan = run("plan", flags=options)
        assert not plan["changes"] and apply(plan, flags=options)["status"] == "unchanged"
        evidence = run("verify", flags=options, status=0 if plan["environment"]["mcp"] else 1)["evidence"]
        assert evidence["instructions"] and evidence["mcp_configured"] and evidence["skills"] == "verified"
