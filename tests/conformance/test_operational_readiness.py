"""Operator regression tests using isolated real SQLite, SDK and CLI contexts."""

import asyncio
import hashlib
import json
import sqlite3
import sys
from contextlib import closing

import pytest

from aag.application.service import Ecosystem, GovernanceService, doctor, initialize_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.interfaces import cli
from aag.interfaces.mcp import create_server, probe_transport


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.delenv("AAG_CONFIG_FILE", raising=False)
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    root = tmp_path.resolve() / "Módulo de testes"
    root.mkdir()
    config = root.parent / "operator.toml"
    config.write_text(f"runtime_dir='runtime'\n[ecosystems.demo.projects]\na='{root.name}'\n",
                      encoding="utf-8-sig")
    return root, root.parent / "runtime", config


def test_invalid_selection_has_no_probe_effect(context, capsys):
    root, runtime, config = context
    for path, dest, code in [(root, root / "rt", "runtime_inside_workspace"),
                             (root / "missing", runtime, "workspace_unavailable")]:
        assert cli.main(["--workspace", str(path), "--config", str(config),
                         "--runtime-dir", str(dest), "doctor", "--probe"]) == 2
        assert json.loads(capsys.readouterr().err)["error"]["code"] == code
        assert not dest.exists()
    assert not list(root.iterdir())


def test_doctor_checks_manifest_executable_and_pack_without_writing(context):
    root, runtime, config = context
    initialize_project(root, "demo")
    manifest = root / ".aag/project.yaml"
    manifest.write_text(manifest.read_text().replace("checks: {}", "checks:\n  unit:\n"
                        "    argv: [nonexistent-1234-aag, privateArgument]"))
    report = doctor(None, config, probe=False, workspace=root, host="copilot-jetbrains")
    assert validate("doctor", report)["status"] == "warning"
    assert {"check_unavailable", "pack_valid", "manifest_valid", "native_host_pending"} <= {
        item["code"] for item in report["items"]
    }
    assert "privateArgument" not in json.dumps(report) and not runtime.exists()
    report["items"][0]["status"] = "green"
    with pytest.raises(GovernanceError, match="Invalid doctor"):
        validate("doctor", report)


def test_doctor_keeps_unknown_executable_distinct_from_unavailable(context, monkeypatch):
    root, runtime, config = context
    initialize_project(root, "demo")
    manifest = root / ".aag/project.yaml"
    manifest.write_text(manifest.read_text().replace(
        "checks: {}", "checks:\n  unit:\n    argv: ['.\\tool.exe', privateArgument]"))
    if sys.platform != "win32":
        monkeypatch.setattr("aag.adapters.storage.preflight.command_available", lambda *_: None)
    report = doctor(None, config, probe=False, workspace=root)
    check, = [entry for entry in report["items"] if entry["component"] == "checks"]
    assert check["code"] == "check_not_verified" and check["status"] == "not_verified"
    assert "tool.exe" not in json.dumps(check) and "privateArgument" not in json.dumps(check)
    assert not runtime.exists()


def test_identity_replacement_and_legacy_diagnosis(context):
    root, runtime, config = context
    initialize_project(root, "app")
    db = GovernanceService(root, config_file=config).store.database
    root.rename(root.parent / "archived")
    root.mkdir()
    initialize_project(root, "app")
    eco = Ecosystem("demo", None, config)
    project = eco.projects()["projects"][0]
    assert not project["available"] and not project["initialized"]
    assert project["reason"]["code"] == "workspace_identity_mismatch"
    for mode in [{"workspace": root}, {"ecosystem": eco}]:
        result = doctor(None, config, **mode, probe=False)
        assert result["status"] == "failed"
        assert any(i["code"] == "workspace_identity_mismatch" for i in result["items"])
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA user_version=3")
    before = db.read_bytes()
    assert eco.projects()["projects"][0]["reason"]["code"] == "workspace_identity_required"
    assert doctor(None, config, probe=True, ecosystem=eco)["status"] == "failed"
    assert db.read_bytes() == before
    assert not list(db.parent.glob("*-journal"))


def test_invalid_id_cannot_publish_or_replace_metadata(context, capsys):
    root, _, _ = context
    for bad in ("   ", "", "x" * 129):
        assert cli.main(["--workspace", str(root), "init", "--project-id", bad]) == 2
        assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_project_id"
        assert not (root / ".aag").exists()
    initial = initialize_project(root, "valid")
    assert initialize_project(root, "  ")["digest"] == initial["digest"]


def test_toml_errors_and_bom_are_distinct(context, capsys):
    root, runtime, config = context
    assert doctor(None, config, probe=False)["paths"]["source"] == "local_config"
    config.unlink()
    messages = set()
    for data in (None, b"secret = ???", b"\xff\xfe", b"[mcp]\ncapabilities=['bad']"):
        if data:
            config.write_bytes(data)
        assert cli.main(["--config", str(config), "doctor"]) == 2
        error = json.loads(capsys.readouterr().err)["error"]
        assert error["code"] == "invalid_local_config" and "secret" not in str(error)
        messages.add(error["message"])
    assert len(messages) == 4 and not runtime.exists()


def test_collaboration_only_and_cli_error_equivalence(context, capsys):
    pytest.importorskip("mcp")
    root, _, config = context
    initialize_project(root, "example")
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[mcp]\ncapabilities=['collaboration']\n")
    assert cli.main(["--config", str(config), "--workspace", str(root), "plan", "status", "secret-id"]) == 2
    expected = json.loads(capsys.readouterr().err)["error"]
    assert "secret-id" not in str(expected)
    server = create_server(root, config_file=config)

    async def scenario():
        assert {t.name for t in await server.list_tools()} == {
            "plan_status", "plan_register", "plan_record", "plan_list",
        }
        assert "consultation_" not in server.instructions and "task_prepare" not in server.instructions
        result = await server.call_tool("plan_status", {"plan_id": "secret-id"})
        assert result.isError
        actual = result.structuredContent["error"]
        assert actual["code"] == "plan_not_found"
        assert actual.pop("correlation_id") != expected.pop("correlation_id")
        assert actual == expected

    asyncio.run(scenario())
    with pytest.raises(GovernanceError, match="Enable ecosystem"):
        create_server(ecosystem=Ecosystem("demo", None, config))


@pytest.mark.parametrize("eco", [False, True])
def test_real_synthetic_probe_with_cleanup(context, eco):
    pytest.importorskip("mcp")
    root, runtime, config = context
    initialize_project(root, "example")
    selection = {"ecosystem": Ecosystem("demo", None, config)} if eco else {"workspace": root}
    report = doctor(None, config, probe=True, mcp=True, **selection)
    probe_transport(report, timeout=60)
    assert report["status"] == "ok" and report["items"][-1]["code"] == "mcp_stdio"
    assert not report["native_hosts_validated"]
    assert not list((runtime / "tmp").iterdir())
    assert not list((runtime / "state").iterdir())


def test_probe_timeout_and_invalid_bundle_do_not_leave_effects(context, monkeypatch):
    from aag.interfaces import mcp

    root, runtime, config = context
    initialize_project(root, "example")
    report = doctor(None, config, workspace=root, probe=True, host="codex", bundle=root.parent / "absent")
    assert report["status"] == "failed" and not runtime.exists()

    async def timeout(*_args):
        raise TimeoutError

    monkeypatch.setattr(mcp, "_probe", timeout)
    report = doctor(None, config, workspace=root, probe=True)
    probe_transport(report)
    assert report["status"] == "failed" and report["items"][-1]["code"] == "mcp_probe_timeout"
    assert not list((runtime / "tmp").iterdir())


def test_task_inspect_reports_commands_and_staleness_without_approval(context, capsys):
    root, _, config = context
    initialize_project(root, "example")
    manifest = root / ".aag/project.yaml"
    manifest.write_text(manifest.read_text().replace("checks: {}", "checks:\n  unit:\n"
                        "    argv: ['{python}', '-c', 'raise SystemExit(5)']"))
    target = root / "example.txt"
    target.write_bytes(b"old\n")
    service = GovernanceService(root, config_file=config)
    original = service.prepare_task({
        "schema_version": "1", "task_id": "update", "proposal_revision": 1,
        "workflow": "bounded-change", "objective": "update source",
        "changes": [{"path": target.name, "content": "new\n",
                     "before_sha256": hashlib.sha256(target.read_bytes()).hexdigest()}],
        "checks": [{"name": "unit", "inputs": [target.name]}],
    })
    cmd = ["--config", str(config), "--workspace", str(root), "task", "inspect", "update", "--revision", "1"]
    assert cli.main(cmd) == 0
    details = json.loads(capsys.readouterr().out)
    assert details["readiness"] == original["readiness"]
    assert details["readiness"]["checks"][0]["executable"] == "available"
    assert details["checks"][0]["argv"][0] == sys.executable
    assert "-old\n+new" in details["changes"][0]["diff"]
    assert cli.main([*cmd, "--format", "human"]) == 0
    text = capsys.readouterr().out
    assert original["proposal_digest"] in text and "raise SystemExit(5)" in text
    assert target.read_bytes() == b"old\n"
    target.write_text("changed")
    cli.main(cmd)
    changed = json.loads(capsys.readouterr().out)
    assert changed["changes"][0]["status"] == "preimage_changed"
    assert changed["inputs_changed"] and changed["approval"] is None
    assert service.task_status("update", 1)["approval"] is None


def test_configured_knowledge_and_skills_stay_local(context, monkeypatch):
    from aag.application.service import import_seeds, render_bundle, skill_library

    root, runtime, config = context
    initialize_project(root, "demo")
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[knowledge.connections.disabled]\nenabled=false\n"
                     "[knowledge.connections.example]\ndestination_id='offline'\n"
                     "provider={adapter='notebooklm-mcp'}\n"
                     "catalog={adapter='notebooklm-codebase-sync'}\n")
    monkeypatch.setitem(sys.modules, "aag.adapters.knowledge.notebooklm", None)
    monkeypatch.setitem(sys.modules, "aag.adapters.evidence.sync", None)
    kwargs = {"runtime_dir": runtime, "config_file": config, "workspace": root}
    assert doctor(**kwargs, probe=False)["status"] == "ok"
    assert not runtime.exists()
    library = skill_library(runtime, config, root)
    name = "mattpocock-tdd"
    digest = import_seeds(library, name)["versions"][0]["digest"]
    selection = [name + "@" + digest]
    library.approve(name, digest, reviewed=True, accept_risks=True)
    bundle = root.parent / "offline-bundle"
    render_bundle(**kwargs, target="codex", output=bundle, host_version="unknown", skills=selection)
    state = runtime / "state" / "skills"
    snapshot = {f: f.stat().st_mtime_ns for f in state.rglob("*")}
    assert doctor(**kwargs, probe=False, host="codex", bundle=bundle, skills=selection)["status"] == "ok"
    assert snapshot == {f: f.stat().st_mtime_ns for f in state.rglob("*")}
    library.revoke(name, digest, "retired")
    report = doctor(**kwargs, probe=False, skills=selection)
    assert any(i["code"] == "skill_revoked" for i in report["items"])


def test_reject_untrusted_groups_and_invalid_combinations(context):
    root, _, config = context
    initialize_project(root, "example")
    unsafe = root / "consumer.toml"
    unsafe.write_text("[mcp]\ncapabilities=['knowledge']\n")
    with pytest.raises(GovernanceError, match="outside the workspace"):
        doctor(None, unsafe, probe=False, workspace=root)
    for groups in ("[]", "['tasks','tasks']", "['ecosystem']", "[true]"):
        config.write_text(f"[mcp]\ncapabilities={groups}\n")
        with pytest.raises(GovernanceError):
            doctor(None, config, probe=False, workspace=root)


def test_real_sdk_timeout_exits_transport_and_removes_fixture(context, monkeypatch):
    sdk = pytest.importorskip("mcp")
    root, runtime, config = context
    initialize_project(root, "example")
    report = doctor(None, config, workspace=root, probe=True, mcp=True)
    entered, cancelled = [], []

    async def stalled(*args, **kwargs):
        entered.append(True)
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    monkeypatch.setattr(sdk.ClientSession, "initialize", stalled)
    probe_transport(report, timeout=5)
    assert entered and cancelled
    assert report["items"][-1]["code"] == "mcp_probe_timeout"
    assert not list((runtime / "tmp").iterdir())
