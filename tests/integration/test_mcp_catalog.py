"""The optional SDK must publish the inputs that this server actually accepts."""

import asyncio
import json

import pytest
from jsonschema import Draft202012Validator as Validator
from test_mcp_windows import call, setup
from test_mcp_windows import profiles as profiles

from aag.application.service import Ecosystem
from aag.contracts.capabilities import GROUPS
from aag.interfaces.mcp import create_server

WORK = {"work_id": "work-" + "a" * 32}
PROJECT = {"project_ref": "demo@" + "b" * 64}
TREE = {**WORK, **PROJECT, "worktree_ref": "wt-" + "c" * 32}
SESSION = {**TREE, "session_ref": "session-" + "d" * 32, "generation": 1}
DOCUMENT = {"schema_version": "1", "kind": "memory", "id": "doc", "revision": 1, "digest": "a" * 64}


def previous_handoff():
    return {
        "schema_version": "1", "authority": "guidance_only", "status": "current", "changes": [],
        **TREE, "branch": "SENTINEL-branch", "head": "a"*40,
        "handoff": {
            "schema_version": "1", "authority": "guidance_only", "project_binding": "a"*64, "plan_id": "p",
            "plan_revision": 1, "plan_digest": "b"*64, "version": 0, "task_id": None,
            "observation_digest": "c"*64, "record_ids": [], "check_run_ids": [], "decisions": [],
            "document_refs": [], "pending": [], "limitations": ["revalidate_on_resume", "explicit_inputs_only"],
        },
    }


def configure(config, groups):
    lines = config.read_text(encoding="utf-8").splitlines()
    config.write_text("\n".join(
        "capabilities=" + json.dumps(groups) if line.startswith("capabilities=") else line
        for line in lines
    ), encoding="utf-8")


async def catalog(server):
    from mcp.types import ListToolsResult

    result = ListToolsResult(tools=await server.list_tools())
    serialized = result.model_dump_json(by_alias=True, exclude_none=True)
    assert "urn:aag" not in serialized and '"$ref"' not in serialized
    tools = json.loads(serialized)["tools"]
    assert all(tool["description"] for tool in tools)
    assert all(tool["inputSchema"]["additionalProperties"] is False for tool in tools)
    assert len({tool["name"] for tool in tools}) == len(tools)
    return {tool["name"]: tool for tool in tools}


@pytest.mark.parametrize("ecosystem", [False, True])
@pytest.mark.parametrize("bound", [False, True])
def test_real_catalog_and_first_read_in_each_mode(profiles, ecosystem, bound):
    a, _, config = profiles
    configure(config, list(GROUPS))
    eco = Ecosystem("demo", config_file=config) if ecosystem else None
    setup(profiles, "catalog", ecosystem=eco)
    target = {"ecosystem": eco} if eco else {"workspace": a, "config_file": config}
    server = create_server(**target, window="catalog" if bound else None)

    async def scenario():
        tools = await catalog(server)
        assert tools == await catalog(server)
        projects = {"pending"} | {
            tool for name, names in GROUPS.items() if name not in {"parallel", "ecosystem"}
            for tool in names
        }
        discovery = {"ecosystem_projects", "project_resolve", "ecosystem_plan_status"}
        assert set(tools) == projects | set(GROUPS["parallel"]) | (discovery if eco else set())
        for name, tool in tools.items():
            shape = tool["inputSchema"]
            required = set(shape.get("required", []))
            project = name in projects
            assert ("work_context" in shape["properties"]) == project
            assert ("work_context" in required) == (project and bound)
            assert ("project_ref" in shape["properties"]) == (project and ecosystem)
            assert ("project_ref" in required) == (project and ecosystem)
            if bound and project:
                assert "work_context" in tool["description"]
                assert "full context unchanged" in tool["description"]
                if name in {"work_item_read", "work_item_search", "work_item_resume"}:
                    assert "provider project" in shape["properties"]["project"]["description"]
        assert "linked=false" in tools["workspace_inventory"]["description"]
        assert "project subdirectories" in tools["workspace_inventory"]["description"]
        discovery_help = tools["workspace_inventory"]["description"]
        assert "list module_read with routing only" in discovery_help
        assert "if enabled" in discovery_help
        assert "agent catalog" in tools["module_read"]["description"]
        direct_hint = "with {} for this individual checkout"
        for guidance in (tools["module_read"]["description"], server.instructions):
            assert (direct_hint in guidance) == (not bound and not ecosystem)
            assert ("zero fields" in guidance) == (not bound and not ecosystem)
        assert "module_read" in server.instructions and "only matching" in server.instructions
        assert "enabled[].id" in server.instructions and "selection_id=selection" in server.instructions
        assert "if available" in server.instructions and "without delegation" in server.instructions
        for key in ("workspace_inventory", "workspace_roots"):
            discovery_schema = tools[key]["inputSchema"]
            assert ("window" in discovery_schema["properties"]) == (not bound)
            assert Validator(discovery_schema).is_valid({})
            assert Validator(discovery_schema).is_valid({"window": "catalog"}) == (not bound)
        assert "validity=historical" in tools["pending"]["description"]
        assert "work_id" in tools["work_context"]["description"]
        work = Validator(tools["work_context"]["inputSchema"])
        query = {"schema_version": "1", "action": "list"}
        assert work.is_valid({"request": query}) == bound
        explicit = {**query, "window": "catalog"}
        work.validate({"request": explicit})
        await call(server, "work_context", request=query if bound else explicit)
        if not bound:
            await call(server, "work_context", "invalid_contract", request=query)

        # Only an admitted context is reused. The unbound consumer can still
        # select the individual checkout or the ecosystem reference directly.
        inventory = await call(server, "workspace_inventory", window="catalog", observe="auto")
        context = inventory["projects"][0]["context"]
        args = {"project_ref": context["project_ref"]} if eco else {}
        pending = Validator(tools["pending"]["inputSchema"])
        assert pending.is_valid(args) == (not bound)
        routed = {**args, "work_context": context}
        pending.validate(routed)
        assert not pending.is_valid({**args, "work_context": {**context, **WORK}})
        result = await call(server, "pending", **routed)
        if eco:
            assert result["project_ref"] == context["project_ref"]
            result = result["result"]
        assert result["items"] == []
        if not bound:
            if eco:
                entries = (await call(server, "ecosystem_projects"))["projects"]
                args = {"project_ref": entries[0]["project_ref"]}
            pending.validate(args)
            plain = await call(server, "pending", **args)
            if eco:
                assert plain["project_ref"] == args["project_ref"]
                plain = plain["result"]
            assert plain["items"] == []

        for name, key, field in (
            ("prepare", "request", "capability"),
            ("task_prepare", "request", "changes"),
            ("consultation_prepare", "request", "question"),
            ("consultation_verify", "proposals", "citations"),
            ("plan_register", "plan", "plan_id"),
            ("plan_record", "record", "kind"),
            ("ecosystem_plan_status", "plan", "projects"),
        ):
            if name == "ecosystem_plan_status" and not eco:
                continue
            shape = tools[name]["inputSchema"]
            payload = shape["properties"][key]
            assert key in shape["required"] and field in payload["required"]
            assert payload["properties"]["schema_version"]["const"] == "1"
        status = Validator(tools["plan_status"]["inputSchema"])
        status.validate({**routed, "plan_id": "p", "view": "handoff", "document_refs": [DOCUMENT]})
        base = {**routed, "plan_id": "p"}
        for view in ("resume", "resume_with_reuse"):
            status.validate({**base, "view": view, "task_id": None})
            for key in ("task_id", "record_id", "export"):
                assert not status.is_valid({**base, "view": view, key: "json"})
        for view in ("full", "guidance", "handoff"):
            status.validate({**base, "view": view, "task_id": "fix"})
        status.validate({**base, "record_id": "r"})
        assert not status.is_valid({**base, "export": "json", "task_id": "fix"})
        assert not status.is_valid({**base, "document_refs": [DOCUMENT]})
        assert not status.is_valid({**base, "view": "handoff", "document_refs": [DOCUMENT] * 9})
        modules = Validator(tools["module_read"]["inputSchema"])
        modules.validate(routed)
        assert modules.is_valid({}) == (not bound and not ecosystem)
        work_hint = modules.schema["properties"]["work_context"].get("description", "")
        assert ("Omit for direct reads" in work_hint) == (not bound)
        if not bound and not ecosystem:
            invented = {"schema_version": "1", "window": "current", "project_ref": "project",
                        "inventory_generation": 1}
            await call(server, "module_read", "invalid_contract", work_context=invented)
            await call(server, "module_read")
        assert not modules.is_valid({**routed, "modules": True})
        assert not modules.is_valid({**routed, "observe": "force"})
        assert not modules.is_valid({**routed, "context": {"observe": "auto"}})
        modules.validate({**routed, "context": None})
        assert not modules.is_valid({**routed, "detail": "skill/aag"})
        assert not modules.is_valid({**routed, "context": None, "detail": "skill/aag"})
        # The public schema requires the issued keys. The handler checks their values.
        delegation = dict.fromkeys(modules.schema["properties"]["context"]["required"])
        delegated = {**routed, "context": delegation, "detail": "record/fact-0"}
        modules.validate(delegated)
        assert not modules.is_valid({**delegated, "selection_id": "returned"})
        assert "delegation" in modules.schema["properties"]["context"]["description"]
        assert not modules.is_valid({**routed, "tool_uses": [{"recipient_name": "functions.read_file"}]})
        assert not modules.is_valid({**routed, "work_context": {
            **context, "generation": inventory["generation"]}})
        modules.validate({**routed, "resource": "alias", "selection_id": "returned"})
        modules.validate({**routed, "resource": "prompt", "selection_id": "returned", "parameters": {}})
        modules.validate({**routed, "parameters": None, "offset": 0})
        assert not modules.is_valid({**routed, "parameters": {}, "offset": 0})
        assert not modules.is_valid({**routed, "resource": None, "parameters": {"x": "y"}})
        assert not modules.is_valid({**routed, "parameters": {}, "offset": 32, "selection_id": "returned"})
        assert "prompt" in modules.schema["properties"]["parameters"]["description"]
        assert "workflows" in modules.schema["properties"]["parameters"]["description"]
        modules.validate({**routed, "offset": 32, "selection_id": "returned"})
        assert not modules.is_valid({**routed, "resource": "alias"})
        assert not modules.is_valid({**routed, "resource": "module/agent", "selection_id": "returned"})
        assert not status.is_valid({**routed, "plan_id": "p", "handoff": {}})

    asyncio.run(scenario())


@pytest.mark.parametrize("group", ["operations", "tasks", "knowledge", "documents", "parallel"])
def test_isolated_capabilities_do_not_imply_disabled_tools(profiles, group):
    a, _, config = profiles
    configure(config, [group])
    server = create_server(a, config_file=config)

    async def scenario():
        tools = await catalog(server)
        expected = set(GROUPS[group])
        if group in {"operations", "tasks"}:
            expected.add("pending")
            await call(server, "pending")
        assert set(tools) == expected
        assert "module_read" not in server.instructions
        if group == "parallel":
            assert "module_read" not in tools["workspace_inventory"]["description"]
        if group != "parallel":
            assert "work_context" not in server.instructions
            assert all("work_context" not in t["inputSchema"]["properties"] for t in tools.values())
            await call(server, "work_context", "unknown_tool")
        else:
            fields = tools["work_context"]["inputSchema"]["properties"]["request"]["properties"]
            assert "claim" in fields["action"]["enum"] and "handoff" not in fields["action"]["enum"]
            assert "plan_id" not in fields
            base = {"schema_version": "1", "window": "w"}
            for invalid in ({"action": "unknown"}, {"action": "claim", **SESSION, "plan_id": "p"}):
                result = await server.call_tool("work_context", {"request": {**base, **invalid}})
                error = result.structuredContent["error"]
                assert error["code"] == "invalid_contract" and not error["operator_action_required"]
                assert not any(key in result.model_dump_json() for key in ("handoff", "revision", "expected_version"))
                if invalid["action"] == "unknown":
                    assert all(action in error["remediation"] for action in fields["action"]["enum"])
            for action, details in (
                ("handoff", {**TREE, "plan_id": "p"}),
                ("claim", {**SESSION, "plan_id": "p", "task_id": "t", "revision": 1, "expected_version": 0}),
            ):
                request = {"schema_version": "1", "action": action, "window": "w", **details}
                await call(server, "work_context", "collaboration_disabled", request=request)
        await call(server, "plan_status", "unknown_tool")

    asyncio.run(scenario())


def test_administrative_actions_and_disabled_documents_are_rejected_even_when_called_directly(profiles):
    a, _, config = profiles
    server = create_server(a, config_file=config)

    async def scenario():
        tools = await catalog(server)
        shape = tools["work_context"]["inputSchema"]
        fields = shape["properties"]["request"]["properties"]
        assert "handoff" in fields["action"]["enum"] and "document_refs" not in fields
        validator = Validator(shape)
        base = {"schema_version": "1", "window": "w"}
        for action, details in {
            "sessions": WORK, "pause": WORK, "resume": WORK, "close": WORK, "recover": SESSION,
            "link": {**WORK, **PROJECT},
            "import": {**TREE, "plan_id": "p", "revision": 1, "remap": {}},
            "transfer": {**SESSION, "to_session": "session-" + "e" * 32},
        }.items():
            request = {**base, "action": action, **details}
            assert action not in fields["action"]["enum"]
            assert not validator.is_valid({"request": request})
            reply = await server.call_tool("work_context", {"request": request})
            error = reply.structuredContent["error"]
            assert reply.isError and error["code"] == "operator_required"
            assert error["operator_action_required"] and not error["retryable"]
            assert action not in reply.content[0].text
        handoff = {**base, "action": "handoff", **TREE, "plan_id": "p"}
        validator.validate({"request": handoff})
        restricted = {**handoff, "document_refs": [DOCUMENT]}
        assert not validator.is_valid({"request": restricted})
        await call(server, "work_context", "documents_disabled", request=restricted)
        plan = {"plan_id": "p", "document_refs": [DOCUMENT]}
        assert not Validator(tools["plan_status"]["inputSchema"]).is_valid(plan)
        await call(server, "plan_status", "documents_disabled", **plan)

    asyncio.run(scenario())


@pytest.mark.parametrize("collaboration", [False, True])
def test_claim_diagnostics_only_suggest_active_fields(profiles, collaboration):
    a, _, config = profiles
    if not collaboration:
        configure(config, ["parallel"])
    server = create_server(a, config_file=config)

    async def scenario():
        shape = (await catalog(server))["work_context"]["inputSchema"]["properties"]["request"]
        case, = [c for c in shape["oneOf"] if c["properties"]["action"]["const"] == "claim"]
        active = set(case["propertyNames"]["enum"])
        optional = {"plan_id", "revision", "expected_version"}
        assert optional.intersection(active) == (optional if collaboration else set())
        claim = {"schema_version": "1", "window": "w", "action": "claim", **SESSION}
        for key, invalid in (("plan_id", ""), ("plan_id", " "), ("plan_id", []),
                             ("revision", 0), ("revision", 2**31), ("expected_version", -1),
                             ("expected_version", "SENTINEL"), ("plan_id", "p")):
            result = await server.call_tool("work_context", {"request": {**claim, key: invalid}})
            error = result.structuredContent["error"]
            assert result.isError and error["code"] == "invalid_contract"
            assert not error["operator_action_required"] and not error["retryable"]
            assert "SENTINEL" not in result.model_dump_json()
            if collaboration:
                assert ("revision" if invalid == "p" else key) in error["remediation"]
            else:
                assert not any(k in result.model_dump_json() for k in optional)
                assert "Omit" in error["remediation"] and "catalog" in error["remediation"]
        for key in ("SENTINEL", "role"):
            reply = await server.call_tool("work_context", {"request": {**claim, key: "review"}})
            hint = reply.structuredContent["error"]["remediation"]
            assert all(name in hint for name in active)
            assert key not in hint and (collaboration or not any(k in hint for k in optional))

    asyncio.run(scenario())


@pytest.mark.parametrize("documents", [False, True])
def test_invalid_document_hints_respect_the_profile_at_every_depth(profiles, documents):
    a, _, config = profiles
    if documents:
        configure(config, ["parallel", "collaboration", "documents"])
    server = create_server(a, config_file=config)

    async def scenario():
        tools = await catalog(server)
        shape = tools["work_context"]["inputSchema"]
        work = {"schema_version": "1", "window": "w", "action": "handoff", **TREE, "plan_id": "p"}
        previous = previous_handoff()
        handoff = previous["handoff"]
        Validator(shape).validate({"request": {**work, "previous": previous}})
        for key, value in (("kind", "SENTINEL"), ("schema_version", "SENTINEL"), ("id", [])):
            refs = [{**DOCUMENT, key: value}]
            handoff["document_refs"] = refs
            for tool, args, path in (
                ("work_context", {"request": {**work, "document_refs": refs}}, "request.document_refs[]"),
                ("work_context", {"request": {**work, "previous": previous}}, "request.previous.handoff.document_refs[]"),
                ("plan_status", {"plan_id": "p", "handoff": handoff}, "handoff.document_refs[]"),
                ("plan_status", {"plan_id": "p", "document_refs": refs}, "document_refs[]"),
            ):
                reply = await server.call_tool(tool, args)
                error = reply.structuredContent["error"]
                assert reply.isError and "SENTINEL" not in reply.model_dump_json()
                assert error["code"] in {"invalid_contract", "unsupported_schema_version"}
                hint = error["remediation"]
                if documents:
                    assert f"{path}.{key}" in hint
                else:
                    assert all(k not in hint for k in ("document_refs", "kind", "schema_version", "specification"))
                    assert "catalog" in hint
        if not documents:
            handoff["document_refs"] = [DOCUMENT]
            await call(server, "work_context", "documents_disabled", request={**work, "previous": previous})
            del handoff["document_refs"]
            reply = await server.call_tool("work_context", {"request": {**work, "previous": previous}})
            assert "document_refs" not in reply.model_dump_json()
            assert "handoff" in reply.structuredContent["error"]["remediation"]

    asyncio.run(scenario())
