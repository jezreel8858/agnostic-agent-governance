"""Consultation transports share application methods; no provider or host is simulated as live."""

import asyncio
import copy
import json
import subprocess
import sys

import pytest

from aag.adapters.hosts.projections import project_bundle
from aag.domain.errors import GovernanceError
from aag.interfaces import cli
from aag.interfaces.mcp import create_server


class RecordingService:
    """Small application double: these tests verify delegation, not report-schema conformance."""

    def __init__(self, status="pending_approval", failure=None):
        self.calls = []
        self.failure = failure
        self.report = {"schema_version": "1", "status": status,
                       "run": {"run_id": "consultation-1"},
                       "consultation": {"authority": "consultative_only", "answer": "Review the cited source"}}
        self.verification_report = {
            "schema_version": "1", "run_id": "consultation-1", "request_digest": "a" * 64,
            "proposal_digest": "b" * 64, "authority": "consultative_only",
            "semantic_support": "not_evaluated", "citations": [],
            "observed_at": "2026-12-11T12:00:00+00:00",
        }

    def _record(self, name, value):
        self.calls.append((name, value))
        if self.failure is not None:
            raise self.failure
        return copy.deepcopy(self.report)

    def prepare_consultation(self, request):
        return self._record("prepare_consultation", request)

    def consultation_status(self, run_id):
        return self._record("consultation_status", run_id)

    def execute_consultation(self, run_id):
        return self._record("execute_consultation", run_id)

    def reconcile_consultation(self, run_id):
        return self._record("reconcile_consultation", run_id)

    def verify_consultation_citations(self, run_id, proposals):
        self._record("verify_consultation_citations", (run_id, proposals))
        return copy.deepcopy(self.verification_report)

    def approve(self, run_id, digest):
        return self._record("approve", (run_id, digest))

    def prepare(self, request):
        raise AssertionError("Consultation was incorrectly sent to the local operation path")

    def status(self, run_id):
        raise AssertionError("Consultation status was not delegated to its application method")

    def execute(self, run_id):
        raise AssertionError("Consultation was incorrectly sent to the local executor")

    def reconcile(self, run_id):
        raise AssertionError("Consultation was incorrectly sent to local reconciliation")


def cli_arguments(tmp_path, monkeypatch, service):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runtime = tmp_path / "runtime"
    config = tmp_path / "operator.toml"
    selected = []

    def factory(root, runtime_dir=None, config_file=None):
        selected.append((root, runtime_dir, config_file))
        return service

    monkeypatch.setattr(cli, "GovernanceService", factory)
    return (["--workspace", str(workspace), "--runtime-dir", str(runtime), "--config", str(config)],
            selected, (workspace.resolve(), runtime, config))


@pytest.mark.parametrize("action,method", [
    ("prepare", "prepare_consultation"), ("status", "consultation_status"),
    ("execute", "execute_consultation"), ("reconcile", "reconcile_consultation"),
])
def test_cli_consultation_subcommands_delegate_without_transforming_the_report(tmp_path, monkeypatch,
                                                                            capsys, action, method):
    service = RecordingService()
    arguments, selected, expected = cli_arguments(tmp_path, monkeypatch, service)
    request = {"schema_version": "1", "request_id": "query-1", "question": "Contrato da integração?"}
    if action == "prepare":
        request_file = tmp_path / "query.json"
        request_file.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        arguments += ["consultation", action, "--file", str(request_file)]
        argument = request
    else:
        arguments += ["consultation", action, "consultation-1"]
        argument = "consultation-1"
    assert cli.main(arguments) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == service.report
    assert service.calls == [(method, argument)]
    assert selected == [expected]


def test_consultation_approval_keeps_the_existing_operator_cli_path(tmp_path, monkeypatch, capsys):
    service = RecordingService("ready")
    arguments, _, _ = cli_arguments(tmp_path, monkeypatch, service)
    assert cli.main(arguments + ["approve", "consultation-1", "--digest", "a" * 64]) == 0
    assert service.calls == [("approve", ("consultation-1", "a" * 64))]
    assert json.loads(capsys.readouterr().out)["status"] == "ready"


def test_cli_citation_verification_delegates_run_and_proposals_without_changing_report(
    tmp_path, monkeypatch, capsys,
):
    service = RecordingService()
    arguments, selected, expected = cli_arguments(tmp_path, monkeypatch, service)
    proposals = {"schema_version": "1", "citations": [{
        "source_id": "source-a", "quoted_text": "published excerpt",
        "path": "orders.py", "start_line": 2, "end_line": 2,
    }]}
    proposal_file = tmp_path / "proposals.json"
    proposal_file.write_text(json.dumps(proposals), encoding="utf-8")
    assert cli.main(arguments + ["consultation", "verify", "consultation-1",
                                 "--file", str(proposal_file)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == service.verification_report
    assert service.calls == [("verify_consultation_citations", ("consultation-1", proposals))]
    assert selected == [expected]


@pytest.mark.parametrize("status", ["failed", "needs_reconciliation"])
def test_consultation_preserves_non_success_cli_exit_status(tmp_path, monkeypatch, capsys, status):
    service = RecordingService(status)
    arguments, _, _ = cli_arguments(tmp_path, monkeypatch, service)
    assert cli.main(arguments + ["consultation", "execute", "consultation-1"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == status


def test_consultation_service_error_is_reported_without_fallback(tmp_path, monkeypatch, capsys):
    service = RecordingService(failure=GovernanceError("source_scope_denied", "Configured source scope refused"))
    arguments, _, _ = cli_arguments(tmp_path, monkeypatch, service)
    assert cli.main(arguments + ["consultation", "execute", "consultation-1"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["code"] == "source_scope_denied"
    assert service.calls == [("execute_consultation", "consultation-1")]


@pytest.mark.parametrize("action", ["prepare", "verify"])
def test_consultation_invalid_json_does_not_reach_the_service(tmp_path, monkeypatch, capsys, action):
    service = RecordingService()
    arguments, _, _ = cli_arguments(tmp_path, monkeypatch, service)
    request_file = tmp_path / "invalid.json"
    request_file.write_text("[]", encoding="utf-8")
    command = ["consultation", action] + (["consultation-1"] if action == "verify" else [])
    assert cli.main(arguments + command + ["--file", str(request_file)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_contract"
    assert service.calls == []


def citation_proposals():
    return {"schema_version": "1", "citations": [
        {"source_id": "source-a", "path": "file.txt", "quoted_text": "example", "start_line": 1, "end_line": 1},
    ]}


def test_mcp_consultation_tools_delegate_and_copilot_allowlist_matches_actual_server(tmp_path):
    pytest.importorskip("mcp")
    service = RecordingService()
    server = create_server(tmp_path, service=service)
    request = {"schema_version": "1", "request_id": "query-1", "question": "Which contract?",
               "task_id": "check", "project_ids": ["project"], "target_revisions": {"project": "a" * 40},
               "connection_id": "demo"}
    proposals = citation_proposals()

    async def scenario():
        listed = {tool.name: tool for tool in await server.list_tools()}
        assert len(listed) == 18
        assert not {"approve", "resolve", "consultation_approve"} & listed.keys()
        assert set(listed["consultation_prepare"].inputSchema["properties"]) == {"request"}
        result = await server.call_tool("consultation_prepare", {"request": request})
        assert result[1] == service.report
        for name in ("consultation_status", "consultation_execute", "consultation_reconcile"):
            assert set(listed[name].inputSchema["properties"]) == (
                {"run_id", "view"} if name == "consultation_status" else {"run_id"}
            )
            result = await server.call_tool(name, {"run_id": "consultation-1"})
            assert result[1] == service.report
        assert set(listed["consultation_verify"].inputSchema["properties"]) == {"run_id", "proposals"}
        verified = await server.call_tool("consultation_verify", {
            "run_id": "consultation-1", "proposals": proposals,
        })
        assert verified[1] == service.verification_report
        assert service.calls == [
            ("prepare_consultation", request), ("consultation_status", "consultation-1"),
            ("execute_consultation", "consultation-1"), ("reconcile_consultation", "consultation-1"),
            ("verify_consultation_citations", ("consultation-1", proposals)),
        ]
        output = tmp_path / "bundle"
        workspace = tmp_path / "project"
        workspace.mkdir()
        project_bundle(workspace, "copilot-cli", output)
        entry = json.loads((output / ".github/mcp.json").read_text(encoding="utf-8"))["mcpServers"]["aag"]
        assert set(entry["tools"]) == listed.keys()

    asyncio.run(scenario())


@pytest.mark.parametrize("tool,method", [
    ("consultation_execute", "execute_consultation"),
    ("consultation_verify", "verify_consultation_citations"),
])
def test_mcp_service_denial_does_not_return_consultative_success(tmp_path, tool, method):
    pytest.importorskip("mcp")

    service = RecordingService(failure=GovernanceError("source_scope_denied", "Configured source scope refused"))
    server = create_server(tmp_path, service=service)

    async def scenario():
        arguments = {"run_id": "consultation-1"}
        expected = "consultation-1"
        if tool == "consultation_verify":
            arguments["proposals"] = citation_proposals()
            expected = ("consultation-1", arguments["proposals"])
        denied = await server.call_tool(tool, arguments)
        assert denied.isError and denied.structuredContent["error"]["code"] == "source_scope_denied"
        assert "result" not in denied.structuredContent
        assert service.calls == [(method, expected)]

    asyncio.run(scenario())


def test_consultation_interfaces_import_without_optional_mcp_or_notebooklm_packages(tmp_path):
    program = """
import builtins,sys
from pathlib import Path
original=builtins.__import__
def isolated(name,*args,**kwargs):
    if name.split('.')[0] in {'mcp','notebooklm_tools'}:
        raise ImportError('optional package unavailable')
    return original(name,*args,**kwargs)
builtins.__import__=isolated
import aag.interfaces.cli
from aag.interfaces.mcp import create_server
from aag.domain.errors import GovernanceError
try:
    create_server(Path(sys.argv[1]))
except GovernanceError as error:
    assert error.code=='optional_dependency_missing'
else:
    raise AssertionError('Missing optional dependency was not reported')
"""
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
