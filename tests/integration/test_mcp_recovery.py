"""Observable MCP failures, including errors before a tool handler and before routing."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from test_mcp_catalog import DOCUMENT, SESSION, TREE, configure, previous_handoff
from test_mcp_windows import profiles as profiles
from test_mcp_windows import setup

from aag.application.service import Ecosystem
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.interfaces.mcp import create_server, is_cancellable_read
from aag.interfaces.mcp_recovery import recovery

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
    configure(config, ["operations", "tasks", "parallel", "collaboration", "documents", "modules"])
    with config.open("a", encoding="utf-8") as stream:
        stream.write("\n[observability]\nenabled=true\n")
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
            task = {**VERSION, "task_id": "t", "proposal_revision": 1, "objective": SECRET,
                    "workflow": "bounded-change", "changes": [{"path": SECRET, "before_sha256": None}],
                    "checks": [{"name": "test", "inputs": [SECRET]}]}
            previous = previous_handoff()
            handoff = previous.pop("handoff")
            work = {**VERSION, "action": "handoff", **TREE, "plan_id": "p", "previous": previous}
            remote = {**VERSION, "request_id": "x", "capability": "knowledge.query",
                      "effect": "external_write", "parameters": {}, "targets": [], "remote": {}}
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
                ("workspace_inventory", {"window": None}, "invalid_contract", "Omit arguments.window"),
                ("workspace_inventory", {"window": 1}, "invalid_contract", "Omit arguments.window"),
                ("task_prepare", {"request": task}, "invalid_contract", "request.changes[].content"),
                ("task_prepare", {"request": {**task, "changes": [{**task["changes"][0], "content": SECRET}],
                                              "checks": [{"name": SECRET}]}},
                 "invalid_contract", "request.checks[].inputs"),
                ("task_prepare", {"request": {**task, "changes": [{SECRET: SECRET}]}},
                 "invalid_contract", "request.changes[]"),
                ("prepare", {"request": remote}, "invalid_contract", "request.remote.connection_id"),
                ("work_context", {"request": work}, "invalid_contract", "request.previous.handoff"),
                ("plan_status", {"plan_id": "p", "handoff": {**handoff, "document_refs": [VERSION]}},
                 "invalid_contract", "handoff.document_refs[].kind"),
                ("plan_status", {"plan_id": "p", "document_refs": [{**DOCUMENT, SECRET: SECRET}]},
                 "invalid_contract", "document_refs[]"),
                ("work_context", {"request": {**work, "previous": {**previous, "handoff": {
                    **handoff, "document_refs": [{**DOCUMENT, "digest": SECRET}]}}}},
                 "invalid_contract", "request.previous.handoff.document_refs[].digest"),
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
            # Apply the indicated corrections to the input objects without issuing any effect.
            task["changes"][0]["content"] = SECRET
            remote["remote"].update(connection_id="a", destination_id="b", collection_ref="c", source_ids=["d"])
            previous["handoff"] = handoff
            validate("task_request", task)
            validate("operation_request", remote)
            validate("work_request", {**work, "window": "editor"})
            assert not (await client.call_tool("work_context", {"request": LIST})).isError
            # Discovery never emits metrics, even when rejected before dispatch.
            # Both shapes shown in the client are valid on the wire. A card
            # without a window field cannot establish that the key was omitted.
            for modules in (False, True):
                visible = {"observe": "auto", "refresh": False, "modules": modules}
                observed = await client.call_tool("workspace_inventory", visible)
                assert not observed.isError and observed.structuredContent["window"] == "editor"
                for invalid, kind in ((None, "null"), (123, "number"), (False, "boolean"),
                                      ([SECRET], "array"), ({"extra": SECRET}, "object")):
                    rejected = error_of(await client.call_tool("workspace_inventory", {
                        **visible, "window": invalid}))
                    assert rejected["code"] == "invalid_contract"
                    assert "Omit arguments.window" in rejected["remediation"]
                    assert f"Received {kind}." in rejected["message"]
                    assert SECRET not in json.dumps(rejected)
                    assert not rejected["retryable"] and not rejected["operator_action_required"]
            # Older clients can continue sending the original explicit binding.
            matching = await client.call_tool("workspace_inventory", {"observe": "auto", "window": "editor"})
            assert not matching.isError and matching.structuredContent["window"] == "editor"
            other = error_of(await client.call_tool("workspace_inventory", {
                "observe": "auto", "window": "other"}))
            assert other["code"] == "window_mismatch" and other["operator_action_required"]
            assert not other["retryable"]

    with captures.open("wb") as log:
        asyncio.run(run(log))
    metrics = (tmp_path / "runtime/logs/events.jsonl").read_text(encoding="utf-8")
    assert SECRET not in metrics and SECRET.encode() not in captures.read_bytes()
    errors = [item for item in map(json.loads, metrics.splitlines()) if item["result"] == "error"]
    assert len(errors) == len(failures) == len({entry["correlation_id"] for entry in errors})
    for row, error in zip(errors, failures, strict=True):
        assert row["correlation_id"] == error["correlation_id"] and row["code"] == error["code"]
        assert row["size"] == len(json.dumps(error, ensure_ascii=False).encode())


def test_window_omission_hint_is_restricted_to_bound_inventory_reads():
    from aag.contracts.validation import ContractError

    error = ContractError("arguments", "type or range", "window")
    for name, inputs, bound in (("workspace_inventory", {}, False),
                                ("workspace_inventory", {"refresh": True}, True),
                                ("workspace_roots", {}, True)):
        result = recovery(error, "trace", name, inputs, {name}, bound=bound)
        assert "Omit arguments.window" not in result["remediation"]
    wrong = recovery(GovernanceError("window_mismatch", SECRET), "trace",
                     "workspace_inventory", {}, {"workspace_inventory"}, bound=True)
    assert wrong["operator_action_required"] and not wrong["retryable"]


def test_module_page_counts_utf8_and_ecosystem_and_keeps_oversized_entries_intact():
    from aag.interfaces.mcp import _module_page

    def reply(size):
        rows = [{"id": key, "reference": f"m/{key}", "responsibility": "ç" * size}
                for key in ("a", "b")]
        return {"project_ref": "x" * 80, "ecosystem_id": "test",
                "result": {"enabled": rows, "selection": "f" * 64, "total": 102,
                           "next_offset": None, "installed": [{"id": "m", "version": "1"}]}}

    source = reply(950)
    page = _module_page(source, 100)
    assert len(json.dumps(page, ensure_ascii=False, indent=2).encode()) <= 4000
    assert page["project_ref"] == source["project_ref"]
    assert page["result"]["next_offset"] == 101
    assert "offset=101 " in page["result"]["resource_hint"]
    assert page["result"]["enabled"] == source["result"]["enabled"][:1]
    assert len(source["result"]["enabled"]) == 2
    large = reply(2500)
    single = _module_page(large, 100)["result"]
    assert single["next_offset"] == 101 and single["enabled"] == large["result"]["enabled"][:1]
    large["result"]["enabled"] = large["result"]["enabled"][1:]
    last = _module_page(large, 101)["result"]
    assert last["next_offset"] is None and last["enabled"] == large["result"]["enabled"]
    assert "offset=" not in last["resource_hint"]


def test_stdio_read_selection_and_safe_remediation(profiles):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from test_plans import fact, plan

    from aag.application.service import GovernanceService

    root, _, config = profiles
    configure(config, ["parallel", "modules", "collaboration"])
    setup(profiles, "editor", multi=False)
    service = GovernanceService(root, config_file=config)
    (root / "answer.txt").write_text("answer", encoding="utf-8")
    preview = service.modules("project").change("enable", profile="engineering")
    service.modules("project").change("enable", profile="engineering", confirm=preview["plan_digest"])
    service.register_plan(plan())
    service.record_plan(fact(record_id="both"))
    params = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "aag", "--workspace", str(root),
                                     "--config", str(config), "mcp", "--window", "editor"],
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")})

    async def scenario():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            # An empty folder observation must not be treated as the agent catalog.
            inventory = await client.call_tool("workspace_inventory", {
                "observe": "auto", "refresh": False, "modules": True, "target": str(root)})
            project = inventory.structuredContent["projects"][0]
            assert inventory.structuredContent["observation"]["modules"] == {project["alias"]: []}
            context = project["context"]

            async def read(tool, **kwargs):
                return await client.call_tool(tool, {"work_context": context, **kwargs})

            # A client carried an inventory option over to the first list request.
            error = error_of(await read("module_read", modules=True))
            assert error["code"] == "invalid_contract"
            assert not error["retryable"] and not error["operator_action_required"]
            # The envelope's generation is not part of a main-checkout context.
            mixed = {**context, "generation": inventory.structuredContent["generation"]}
            error = error_of(await read("module_read", work_context=mixed))
            assert error["code"] == "invalid_contract"
            assert "work_context" in error["message"] and "workspace_inventory" in error["remediation"]
            assert not error["retryable"] and not error["operator_action_required"]
            # JetBrains bundled a file read with a catalog request. Reject the whole envelope.
            bundled = [{"recipient_name": "functions.module_read", "parameters": {}},
                       {"recipient_name": "functions.read_file", "parameters": {"filePath": SECRET}}]
            error = error_of(await read("module_read", tool_uses=bundled))
            assert error["code"] == "invalid_contract" and not error["retryable"]
            assert "No nested call ran" in error["message"] == error["remediation"]
            assert "direct argument object" in error["message"] and "read_file" not in error["message"]
            assert not error["operator_action_required"]
            for batch in ([], bundled[:1], {"untrusted": SECRET}):
                rejected = error_of(await read("module_read", tool_uses=batch))
                assert rejected["code"] == "invalid_contract" and not rejected["retryable"]
                assert rejected["message"] == error["message"]
            # The JetBrains card displayed {} even though the payload contained a literal key.
            for value in (None, SECRET):
                rejected = error_of(await read("module_read", **{"{}": value}))
                assert rejected["code"] == "invalid_contract" and not rejected["retryable"]
                assert not rejected["operator_action_required"]
                assert "Braces are not a field name" in rejected["message"] == rejected["remediation"]
                assert "required project routing" in rejected["message"] and SECRET not in str(rejected)
            mixed = error_of(await read("module_read", **{"{}": None, "tool_uses": bundled}))
            assert mixed["message"] == error["message"]
            error = error_of(await read("module_read", observe="force"))
            assert error["code"] == "invalid_contract" and not error["retryable"]
            assert "Batch rejected" not in error["message"] and "Braces" not in error["message"]
            error = error_of(await read("module_read", context={"observe": "auto", SECRET: SECRET}))
            assert error["code"] == "unsupported_schema_version"
            assert error["operator_action_required"] and not error["retryable"]
            assert "delegation context" in error["message"] == error["remediation"]
            assert "Stop" in error["message"]
            response = await read("module_read")
            first = response.structuredContent
            sel = first["selection"]
            error = error_of(await read("module_read", parameters={}, offset=0))
            assert error["code"] == "module_parameters" and not error["operator_action_required"]
            assert not error["retryable"] and "omit parameters" in error["message"] == error["remediation"]
            assert "prompt" in error["message"]
            for args in ({"parameters": {SECRET: SECRET}},
                         {"resource": "aag-investigator", "selection_id": sel, "parameters": {}},
                         {"resource": "demand-refinement", "selection_id": sel, "parameters": {}}):
                error = error_of(await read("module_read", **args))
                assert error["code"] == "module_parameters" and error["operator_action_required"]
                assert not error["retryable"] and "prompt" in error["message"] == error["remediation"]
                assert "Do not retry" in error["message"] and "operator" in error["message"]
            entries = []
            while True:
                page = response.structuredContent
                assert page["selection"] == sel and page["total"] == 56
                assert 1 <= len(page["enabled"]) <= 32
                assert len(response.content[0].text.encode("utf-8")) <= 4096
                assert json.loads(response.content[0].text) == page
                assert len(json.dumps(page, ensure_ascii=False, separators=(",", ":")).encode()) <= 4000
                assert "enabled[].id" in page["resource_hint"] and "without a slash" in page["resource_hint"]
                assert "selection_id" in page["resource_hint"] and "reference" in page["resource_hint"]
                assert "verbatim" in page["resource_hint"]
                assert "Add only resource" in page["resource_hint"]
                assert "without offset" in page["resource_hint"]
                assert "never installed[].id" in page["resource_hint"]
                assert "Leave parameters null" in page["resource_hint"]
                assert {r["id"] for r in page["installed"]} == {
                    r["reference"].partition("/")[0] for r in page["enabled"]}
                entries.extend(page["enabled"])
                following = page["next_offset"]
                if following is None:
                    assert "offset=" not in page["resource_hint"]
                    break
                assert following == len(entries) < 56
                assert f"offset={following} " in page["resource_hint"]
                assert "Omit resource entirely" in page["resource_hint"]
                if following == len(first["enabled"]):
                    for extra in ({"resource": ""}, {"resource": SECRET}, {"context": {}}):
                        error = error_of(await read("module_read", selection_id=sel, offset=following, **extra))
                        assert error["code"] == "module_page"
                        assert error["operator_action_required"] and not error["retryable"]
                        assert "empty string" in error["message"] == error["remediation"]
                        assert "next_offset" in error["message"] and "Do not retry" in error["message"]
                        assert sel not in str(error) and SECRET not in str(error)
                response = await read("module_read", selection_id=sel, offset=following)
            assert len(entries) == len({r["id"] for r in entries}) == 56
            assert entries == service.modules().read()["enabled"]
            assert not any(row["id"] == "technical-writing" for row in first["enabled"])
            writing = next(row for row in entries if row["id"] == "technical-writing")
            loaded = (await read("module_read", selection_id=sel, resource=writing["id"])).structuredContent
            assert loaded["loaded"] == [writing["reference"]] and "resource_hint" not in loaded
            wrong_id = sel[:24] + "?"
            mismatch = error_of(await read("module_read", selection_id=wrong_id, resource="investigate-rules"))
            assert mismatch["code"] == "module_selection_changed"
            assert mismatch["operator_action_required"] and not mismatch["retryable"]
            assert "selection_id" in mismatch["message"] == mismatch["remediation"]
            assert "does not prove" in mismatch["message"]
            assert wrong_id not in str(mismatch) and sel not in str(mismatch)
            workflow = next(item for item in entries if item["id"] == "investigate-architecture")
            library = workflow["reference"].partition("/")[0]
            assert library == "aag-workflows" and all(row["id"] != library for row in entries)
            blocked = error_of(await read("module_read", resource=library, selection_id=sel))
            assert blocked["code"] == "module_disabled" and blocked["operator_action_required"]
            assert not blocked["retryable"] and blocked["message"] == blocked["remediation"]
            assert all(part in blocked["message"] for part in (
                "Do not retry", "continue locally", "operator", "enabled[].id", "installed[].id",
            ))
            refused = error_of(await read("module_read", resource=workflow["reference"], selection_id=sel))
            assert refused["code"] == "module_disabled" and not refused["operator_action_required"]
            correct = (await read("module_read", resource=workflow["id"], selection_id=sel)).structuredContent
            assert correct["loaded"] == [workflow["reference"]] and "resource_hint" not in correct
            agents = [r for r in first["enabled"] if r["kind"] == "agent"]
            assert len(agents) == 10 and any(r["id"] == "aag-implementer" for r in agents)
            for row in agents:
                response = await read("module_read", selection_id=sel, resource=row["id"])
                body = response.structuredContent
                assert len(response.content[0].text.encode("utf-8")) <= 4096
                assert json.loads(response.content[0].text) == body
                assert "resource_hint" not in body
                assert body["loaded"] == [row["reference"]] and body["authority"] == "guidance_only"
            for args, code, operator in (
                ({"resource": "aag-investigator"}, "module_selection_required", False),
                ({"resource": SECRET + "/aag-investigator", "selection_id": sel}, "module_disabled", False),
                ({"resource": SECRET, "selection_id": sel}, "module_disabled", True),
                ({"resource": "aag-investigator", "selection_id": first["selection_digest"]},
                 "module_selection_changed", True),
            ):
                error = error_of(await read("module_read", **args))
                assert error["code"] == code and error["operator_action_required"] is operator
                assert not error["retryable"]
                if not operator:
                    assert "enabled[].id" in error["message"] == error["remediation"]
                else:
                    assert "Stop." in error["message"] == error["remediation"]
            for view in ("resume", "resume_with_reuse"):
                assert not (await read("plan_status", plan_id="answer", view=view)).isError
                error = error_of(await read("plan_status", plan_id="answer", view=view, task_id="fix"))
                assert error["code"] == "invalid_plan_selection" and not error["operator_action_required"]
                assert "record_id" in error["message"] == error["remediation"] and not error["retryable"]
            for args in ({"record_id": "both"}, {"task_id": "fix"}):
                assert not (await read("plan_status", plan_id="answer", **args)).isError
            wrong = error_of(await read("plan_status", plan_id="answer", task_id="both"))
            assert wrong["code"] == "plan_task_not_found" and not wrong["retryable"]
            assert wrong["operator_action_required"] and "record_id" in wrong["message"] == wrong["remediation"]
            assert "Stop." in wrong["message"]
            bad = error_of(await read("plan_status", plan_id="answer", task_id="fix", export="json"))
            assert "Export only" in bad["remediation"] and not bad["retryable"]
            missing = error_of(await read("plan_status", plan_id="missing"))
            assert missing["code"] == "plan_not_found" and missing["operator_action_required"]

            ref = context["project_ref"]
            # A malformed splice is rejected before routing. Only the original
            # inventory context may be used to correct this read.
            malformed = ref[:-2] + first["selection_digest"][-15:]
            rejected = await read("module_read", work_context={**context, "project_ref": malformed})
            error = error_of(rejected)
            assert error["code"] == "invalid_contract"
            assert not error["retryable"] and not error["operator_action_required"]
            assert "project_ref" in error["message"] and "workspace_inventory" in error["remediation"]
            assert malformed not in rejected.model_dump_json() and ref not in rejected.model_dump_json()
            assert (await read("module_read")).structuredContent["selection"] == sel

            # A one-character transcription error must not select another project by alias.
            typo = ref[:-1] + ("0" if ref[-1] != "0" else "1")
            mismatch = await read("module_read", work_context={**context, "project_ref": typo})
            error = error_of(mismatch)
            assert error["code"] == "project_not_in_window"
            assert not error["retryable"] and error["operator_action_required"]
            assert "Stop." in error["message"] == error["remediation"]
            assert "operator" in error["message"] and "original window" in error["message"]
            assert "Do not retry" in error["message"]
            assert mismatch.content[0].text == f"{error['code']}: {error['message']}"
            assert ref not in mismatch.model_dump_json() and typo not in mismatch.model_dump_json()

    asyncio.run(scenario())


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


def test_cooperative_cancellation_excludes_effects():
    assert is_cancellable_read("workspace_inventory", {"observe": "force"})
    assert not is_cancellable_read("workspace_inventory", {"refresh": True})
    for tool in ("workspace_roots", "plan_register", "plan_record", "prepare", "execute", "reconcile",
                 "consultation_prepare", "consultation_execute", "consultation_reconcile",
                 "task_prepare", "task_execute", "task_reconcile"):
        assert not is_cancellable_read(tool, {}), tool
    for action in ("create", "join", "claim", "renew", "release"):
        assert not is_cancellable_read("work_context", {"request": {"action": action}}), action
    for action in ("list", "status", "integration", "handoff"):
        assert is_cancellable_read("work_context", {"request": {"action": action}}), action


@pytest.mark.parametrize("code", ["inventory_conflict", "workspace_busy"])
@pytest.mark.parametrize(("tool", "inputs"), [
    ("work_context", {"request": {**VERSION, **TREE, "action": "handoff", "plan_id": "p"}}),
    ("consultation_verify", {"work_context": {**VERSION, **SESSION, "window": "w", "revision": 1,
                                              "inventory_generation": 1}}),
])
def test_cancellation_does_not_grant_a_retry(code, tool, inputs):
    assert is_cancellable_read(tool, inputs)
    error = recovery(GovernanceError(code, SECRET), "correlation", tool, inputs,
                     {tool, "workspace_inventory", "work_context"}, bound=True)
    assert error["code"] == code and error["operator_action_required"] and not error["retryable"]
    assert "Never replay" in error["remediation"]


@pytest.mark.parametrize("bound", [False, True])
def test_conflict_guidance_tracks_the_origin_without_reissuing_calls(profiles, monkeypatch, bound):
    a, _, config = profiles
    eco = Ecosystem("demo", config_file=config)
    window = SECRET + "window"
    setup(profiles, window, ecosystem=eco)
    server = create_server(ecosystem=eco, window=window if bound else None)
    failure = GovernanceError("inventory_conflict", SECRET + "detail")
    request = Mock(side_effect=failure)
    read = Mock(side_effect=failure)
    refresh = Mock(side_effect=failure)
    observe = AsyncMock(side_effect=failure)
    route = Mock(side_effect=failure)
    monkeypatch.setattr("aag.application.parallel.Parallel.request", request)
    monkeypatch.setattr("aag.application.windows.Windows.refresh", refresh)
    monkeypatch.setattr("aag.interfaces.mcp.DiscoveryCache.read", observe)
    monkeypatch.setattr("aag.application.parallel.Parallel.route", route)
    monkeypatch.setattr(eco, "projects", read)

    async def run():
        scope = {} if bound else {"window": window}
        for action, args in (("list", {}), ("status", {"work_id": TREE["work_id"]}),
                             ("integration", {"work_id": TREE["work_id"]}), ("claim", SESSION),
                             ("create", {"request_id": SECRET})):
            request.reset_mock()
            payload = {**VERSION, **scope, "action": action, **args}
            error = error_of(await server.call_tool("work_context", {"request": payload}))
            request.assert_called_once_with({**payload, "window": window})
            assert error["code"] == "inventory_conflict" and not error["retryable"]
            hint = error["remediation"]
            if action in {"claim", "create"}:
                assert error["operator_action_required"] and "Never replay" in hint
            else:
                assert not error["operator_action_required"] and "workspace_inventory" in hint
                assert ("omit window" if bound else "window=request.window") in hint
                assert "same request" in hint and "work_context" not in hint
        context = {**VERSION, **SESSION, "window": window, "revision": 1, "inventory_generation": 1}
        error = error_of(await server.call_tool("pending", {"project_ref": TREE["project_ref"], "work_context": context}))
        route.assert_called_once_with(context)
        assert error["code"] == "inventory_conflict" and "status" in error["remediation"]
        assert ("omit request.window" if bound else "request.window=work_context.window") in error["remediation"]
        observe.assert_not_awaited()
        error = error_of(await server.call_tool("workspace_inventory", {**scope, "observe": "force", "modules": True}))
        observe.assert_awaited_once()
        assert error["code"] == "inventory_conflict" and not error["operator_action_required"]
        hint = error["remediation"]
        assert "same arguments" in hint and "already recovering" in hint and "work_context" not in hint
        assert ("omit window" if bound else "original window") in hint
        error = error_of(await server.call_tool("workspace_inventory", {**scope, "refresh": True}))
        assert error["operator_action_required"] and "Never replay" in error["remediation"]
        refresh.assert_called_once()
        error = error_of(await server.call_tool("ecosystem_projects", {}))
        read.assert_called_once()
        assert "work_context" not in error["remediation"]
        if bound:
            assert "workspace_inventory" in error["remediation"] and "omit window" in error["remediation"]
        else:
            assert error["operator_action_required"] and "workspace_inventory" not in error["remediation"]

    asyncio.run(run())
