"""Observable MCP failures, including errors before a tool handler and before routing."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_mcp_windows import profiles as profiles
from test_mcp_windows import setup

from aag.application.service import Ecosystem
from aag.domain.errors import GovernanceError
from aag.interfaces.mcp import create_server

pytest.importorskip("mcp")

VERSION = {"schema_version": "1"}
LIST = {**VERSION, "action": "list"}
SECRET = "SENTINEL-"


def error_of(result):
    assert result.isError
    assert SECRET not in result.model_dump_json()
    error = result.structuredContent["error"]
    assert set(error) == {"code", "message", "component", "remediation", "retryable",
                          "operator_action_required", "correlation_id"}
    assert all(error[k] in result.content[0].text for k in ("code", "message", "remediation"))
    return error


def test_stdio_raw_inputs_keep_safe_errors_and_one_final_metric(profiles, tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root, _, config = profiles
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[observability]\nenabled=true\n")
    setup(profiles, "editor")
    params = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "aag", "--workspace", str(root),
                                     "--config", str(config), "mcp", "--window", "editor"],
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")},
    )
    failures = []
    captures = tmp_path / "stdio.log"

    async def run(log):
        async with stdio_client(params, errlog=log) as streams, ClientSession(*streams) as client:
            await client.initialize()
            await client.list_tools()
            for tool, arguments, code, hint in (
                ("work_context", {}, "invalid_contract", "request"),
                ("work_context", {"request": json.dumps(LIST)}, "invalid_contract", "object"),
                ("work_context", {"request": [SECRET + "value"]}, "invalid_contract", "request"),
                ("work_context", {"request": LIST, SECRET + "extra": True}, "invalid_contract", "request"),
                ("work_context", {"request": {"action": "list"}}, "unsupported_schema_version", 'schema_version "1"'),
                ("work_context", {"request": {**LIST, "schema_version": SECRET + "v"}},
                 "unsupported_schema_version", 'schema_version "1"'),
                ("work_context", {"request": {**LIST, "action": SECRET + "action"}}, "invalid_contract", "list"),
                ("work_context", {"request": {**LIST, SECRET + "property": "C:/SENTINEL-path"}},
                 "invalid_contract", "reference"),
                ("work_context", {"request": {**VERSION, "action": "status"}}, "invalid_contract", "work_id"),
                ("work_context", {"request": {**VERSION, "action": "status", "work_id": SECRET + "id"}},
                 "invalid_contract", "work_id"),
                ("work_context", {"request": {**VERSION, "action": "join", "role": SECRET + "role",
                                              "work_id": "work-" + "1" * 32, "request_id": "join"}},
                 "invalid_contract", "implementation"),
                ("pending", {}, "work_context_required", "workspace_inventory"),
                ("pending", {"work_context": SECRET + "context"}, "invalid_contract", "work_context"),
                ("pending", {"work_context": {**VERSION, "window": "editor"}}, "invalid_contract", "work_context"),
                ("pending", {"limit": SECRET + "sdk"}, "invalid_contract", "limit"),
                ("workspace_inventory", {"refresh": "true"}, "invalid_contract", "boolean"),
                ("prepare", {"request": {**VERSION, "request_id": "x", "capability": "knowledge.query",
                                         "effect": "external_write", "parameters": {}, "targets": [],
                                         "remote": {SECRET + "nested": SECRET + "credential"}}},
                 "invalid_contract", "remote"),
            ):
                error = error_of(await client.call_tool(tool, arguments))
                assert error["code"] == code and hint in error["remediation"], error
                assert not error["retryable"] and not error["operator_action_required"]
                assert all(action not in error["message"] for action in ("sessions", "transfer", "pause"))
                failures.append(error)
            assert not (await client.call_tool("work_context", {"request": LIST})).isError

    with captures.open("wb") as log:
        asyncio.run(run(log))
    metrics = (tmp_path / "runtime/logs/events.jsonl").read_text(encoding="utf-8")
    assert SECRET not in metrics and SECRET.encode() not in captures.read_bytes()
    errors = [item for item in map(json.loads, metrics.splitlines()) if item["result"] == "error"]
    assert len(errors) == len(failures) == len({entry["correlation_id"] for entry in errors})
    for row, error in zip(errors, failures, strict=True):
        assert row["correlation_id"] == error["correlation_id"] and row["code"] == error["code"]
        assert row["size"] == len(json.dumps(error, ensure_ascii=False).encode())


def test_invalid_inputs_precede_workspace_resolution_storage_git_and_providers(profiles, monkeypatch):
    root, _, config = profiles
    config.write_text(config.read_text(encoding="utf-8").replace(
        "'operations'", "'operations','tasks','knowledge','documents'"), encoding="utf-8")
    eco = Ecosystem("demo", config_file=config)
    setup(profiles, "editor", ecosystem=eco)
    server = create_server(ecosystem=eco, window="editor")
    ref = eco.projects()["projects"][0]["project_ref"]
    route = {"project_ref": ref}
    context = {**VERSION, "window": "editor", "project_ref": ref, "inventory_generation": 1}
    # Install spies only after startup and fixture discovery. Metrics are off.
    unexpected = Mock(side_effect=AssertionError("unexpected access"))
    for target in (
        "sqlite3.connect", "aag.application.windows.Windows.selected", "aag.application.service.Ecosystem.service",
        "aag.application.parallel.Parallel.route", "aag.adapters.worktrees.inspect_checkout",
        "aag.adapters.worktrees.validate_checkout", "aag.application.service._provider",
        "aag.application.consultations.Consultations.compile", "aag.application.service.GovernanceService.execute",
        "aag.application.service.GovernanceService.prepare_task",
    ):
        monkeypatch.setattr(target, unexpected)

    async def run():
        for name, inputs in (
            ("prepare", {"request": VERSION}), ("task_prepare", {"request": VERSION}),
            ("consultation_prepare", {"request": VERSION}),
            ("consultation_verify", {"proposals": VERSION, "run_id": "unknown"}),
            ("plan_register", {"plan": VERSION}), ("plan_record", {"record": VERSION}),
            ("plan_status", {"plan_id": "p", "view": "handoff", "handoff": VERSION}),
            ("plan_status", {"plan_id": "p", "view": "handoff", "document_refs": [VERSION]}),
        ):
            for selection in (route, {**route, "work_context": context}):
                failure = error_of(await server.call_tool(name, {**selection, **inputs}))
                assert failure["code"] == "invalid_contract" and not failure["operator_action_required"], failure
        for name, inputs, code in (
            ("ecosystem_plan_status", {"plan": VERSION}, "invalid_contract"),
            ("work_context", {"request": {"action": "create", "window": "wrong"}}, "unsupported_schema_version"),
            ("work_context", {"request": {**LIST, "window": "wrong"}}, "window_mismatch"),
            ("execute", {**route, "run_id": "run"}, "work_context_required"),
            ("execute", {**route, "run_id": "run", "work_context": {**context, "generation": 1}}, "invalid_contract"),
            ("plan_status", {**route, "work_context": context, "plan_id": "p", "view": "handoff",
                             "document_refs": [VERSION] * 9}, "invalid_plan_selection"),
            ("pending", {**route, "work_context": {**context, "window": "other"}}, "window_mismatch"),
            ("pending", {**route, "work_context": {**context, "project_ref": "A@" + "f"*64}},
             "handoff_project_mismatch"),
        ):
            assert error_of(await server.call_tool(name, inputs))["code"] == code
        unexpected.assert_not_called()

    asyncio.run(run())


def test_no_retry_of_effects_or_guessing_unavailable_failures(caplog):
    service = Mock()
    server = create_server(service=service)

    async def run():
        for code in ("workspace_busy", "approval_required", "task_approval_required", "operator_required",
                     "needs_reconciliation", "inventory_conflict", "worktree_changed", "knowledge_unavailable",
                     "window_mismatch", "operation_error"):
            problem = (RuntimeError(SECRET + "exception") if code == "operation_error"
                       else GovernanceError(code, SECRET + "detail"))
            service.execute.side_effect = service.pending.side_effect = problem
            for name, kwargs, method in (("execute", {"run_id": "r"}, service.execute), ("pending", {}, service.pending)):
                method.reset_mock()
                error = error_of(await server.call_tool(name, kwargs))
                assert error["code"] == code
                safe = code == "workspace_busy" and name == "pending"
                assert error["retryable"] is safe and error["operator_action_required"] is not safe
                if code in ("needs_reconciliation", "operation_error"):
                    assert "reconcile" in error["remediation"] and "Never replay" in error["remediation"]
                method.assert_called_once()
        service.reconcile.assert_not_called()
        service.approve.assert_not_called()

    asyncio.run(run())
    assert SECRET not in caplog.text
