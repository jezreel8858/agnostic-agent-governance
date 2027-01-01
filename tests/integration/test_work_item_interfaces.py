"""Dedicated, opt-in work item interfaces and reversible operator selection."""

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from test_modules import apply
from test_modules import service as service
from test_onboarding import roots
from test_onboarding import session as session
from test_work_items import COMMENT
from test_work_items import bound as bound

from aag.application.modules import work_item_mode
from aag.application.service import GovernanceService
from aag.contracts.capabilities import GROUPS, groups, tool_names
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main
from aag.interfaces.mcp import create_server


@pytest.mark.parametrize(("mode", "agents"), (
    ("off", []), ("read", ["reader"]), ("draft", []),
    ("publish", ["publisher"]), ("publish", ["reader", "publisher"]),
))
def test_project_restriction_and_optional_specialists(service, mode, agents):
    apply(service, "enable", selectors=["aag-prompts/ci"])
    report = apply(service, "enable", jira_mode=mode, jira_agent=agents)
    assert report["work_item_mode"] == mode
    assert not report["work_items"]["operations"]  # no connection installed
    fresh = GovernanceService(service.workspace, service.paths.state.parent)
    catalog = fresh.modules().read()
    assert work_item_mode(catalog) == mode
    assert "ci" in report["enabled"]
    names = {row["id"] for row in catalog["enabled"]}
    assert {name for name in names if name.startswith("aag-jira-")} == {"aag-jira-" + a for a in agents}
    assert ("jira-reading" in names) == (mode != "off")
    assert ("jira-writing-patterns" in names) == (mode in {"draft", "publish"})
    assert ("jira-writing" in names) == (mode == "publish")
    assert not catalog["loaded"]
    for item in names - {"ci"}:
        body = fresh.modules().read(item)
        assert body["reference"] == "aag-jira/" + item
        assert body["loaded"] == [body["reference"]]
    if mode != "off":
        disabled = apply(fresh, "enable", jira_mode="off")
        assert disabled["enabled"] == {"ci": "aag-prompts/ci"}
        assert work_item_mode(fresh.modules().read()) == "off"
        apply(fresh, "rollback", run_id=disabled["run_id"])
        assert work_item_mode(fresh.modules().read()) == mode


def test_module_projection_or_alias_cannot_grant_publication(service):
    apply(service, "enable", selectors=["aag-jira"])
    assert work_item_mode(service.modules().read()) == "off"
    with pytest.raises(GovernanceError, match="Jira"):
        service.modules("project").change("enable", jira_mode="read", jira_agent=["publisher"])
    apply(service, "enable", jira_mode="publish")
    report = service.modules().read()
    next(r for r in report["enabled"] if r["id"] == "jira-writing")["reference"] = "private/text"
    assert work_item_mode(report) == "off"
    apply(service, "disable", selectors=["aag-jira/jira-writing"])
    apply(service, "enable", selectors=["aag-jira/jira-writing"])
    assert work_item_mode(service.modules().read()) == "off"


def test_jira_host_conflict_preserves_manual_edit_and_selection(service):
    report = apply(service, "enable", host=["codex"], jira_mode="publish", jira_agent=["publisher"])
    path = Path(report["hosts"][0]["path"])
    assert "aag-jira/aag-jira-publisher" in path.read_text(encoding="utf-8")
    path.write_bytes(b"mine")
    with pytest.raises(GovernanceError) as exc:
        service.modules("project").change("enable", jira_mode="off")
    assert exc.value.code == "module_file_conflict" and path.read_bytes() == b"mine"
    assert work_item_mode(service.modules().read()) == "publish"


def test_personal_guidance_never_activates_other_projects_or_paginated_selections(service):
    report = apply(service, "enable", scope="user", jira_mode="publish")
    assert report["work_items"]["mode"] == "off" and not report["work_items"]["operations"]
    assert work_item_mode(service.modules().read()) == "off"
    apply(service, "enable", selectors=["aag-prompts/ci"])
    assert work_item_mode(service.modules().read()) == "off"
    apply(service, "enable", profile="engineering", jira_mode="publish")
    catalog = service.modules().read()
    assert len(catalog["enabled"]) > 32 and work_item_mode(catalog) == "publish"
    assert work_item_mode(dict(catalog, next_offset=32)) == "off"
    assert work_item_mode(dict(catalog, source="user")) == "off"


def test_onboard_previews_mode_without_enabling_transport(session):
    run, _, home, anchor, tools = session
    options = [*roots(anchor), "--jira-mode", "draft", "--jira-agent", "reader"]
    personal = run("plan", *options)
    assert personal["modules"]["work_items"]["mode"] == "off"
    assert "jira-writing-patterns" in personal["modules"]["enabled"]
    flags = ["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"]
    plan = run("plan", *options, flags=flags)
    assert plan["modules"]["work_item_mode"] == "draft"
    assert not plan["modules"]["work_items"]["operations"]
    assert "aag-jira-reader" in plan["modules"]["enabled"]
    assert not set(plan["capabilities"]) & {"work_items", "work_item_publication"}


def test_drafts_for_local_types_preserve_supplied_fields_before_publication(bound):
    instance, provider = bound
    # Synthetic operator metadata. Type names vary by project. This tests
    # preservation and scope, not the semantic quality of generated prose.
    drafts = {
        "Epic": ("Preservar contexto da fila", "Inclui filtros. Ordenação fora de escopo. Aceite proposto AC01."),
        "Story": ("Retomar a fila", "Como atendente, quero voltar à mesma lista após fechar um item."),
        "Defeito": ("Filtro perdido", "Filtrar e voltar mostra toda a fila. Esperado manter o filtro."),
        "Técnica": ("Investigar rota", "Proposta de validar o filtro. Testar entrada ausente e removida."),
        "Filha": ("Cobrir teclado", "Validar em DEMO-1 o retorno por teclado vinculado ao AC01."),
    }
    provider.policy = replace(provider.policy, item_types=tuple(drafts))
    for index, (kind, (summary, description)) in enumerate(drafts.items()):
        change = {"project": "DEMO", "action": "create", "item_type": kind,
                  "fields": {"summary": summary, "description": description}}
        if kind == "Filha":
            change["parent"] = "DEMO-1"
        request = {"schema_version": "1", "action": "prepare", "request_id": f"item-{index}", "change": change}
        prepared = instance.work_items(request)
        assert prepared["status"] == "pending_approval"
        frozen = prepared["preview"]["change"]
        assert frozen["fields"] == change["fields"] and frozen["item_type"] == kind
        assert frozen["parent"] == change.get("parent", "")
    with pytest.raises(GovernanceError):
        instance.work_items({**request, "request_id": "unknown", "change": dict(change, item_type="Unknown")})
    assert not provider.calls


def test_cli_and_mcp_forward_only_dedicated_actions(tmp_path, service, capsys, monkeypatch):
    pytest.importorskip("mcp")
    config = tmp_path / "operator.toml"
    config.write_text('[mcp]\ncapabilities=["work_items","work_item_publication","operations"]\n')
    cli = ["--workspace", str(service.workspace), "--config", str(config),
           "--runtime-dir", str(tmp_path / "state"), "work-item"]
    server = create_server(service.workspace, tmp_path / "state", config)
    fixtures = (
        ("capabilities", [], {}),
        ("read", ["DEMO", "DEMO-1", "--field", "summary", "--criterion", "AC01"],
         {"project": "DEMO", "key": "DEMO-1", "fields": ["summary"], "criteria": ["AC01"]}),
        ("search", ["DEMO", "texto", "--limit", "2", "--reuse"],
         {"project": "DEMO", "text": "texto", "limit": 2, "reuse": True}),
        ("resume", ["DEMO", "DEMO-1"], {"project": "DEMO", "key": "DEMO-1"}),
        ("status", ["comment1"], {"request_id": "comment1"}),
        ("execute", ["comment1"], {"request_id": "comment1"}),
        ("reconcile", ["comment1"], {"request_id": "comment1"}),
    )
    change = {"project": "DEMO", "key": "DEMO-1", "action": "comment",
              "audience": "internal", "fields": {"body": "Revisão pendente"}}
    path = tmp_path / "change.json"
    path.write_text(json.dumps(change))
    fixtures += (("prepare", ["comment1", "--file", str(path)], {"request_id": "comment1", "change": change}),)
    seen = []

    def record(self, request):
        seen.append(request)
        return {"ok": True}

    monkeypatch.setattr(GovernanceService, "work_items", record)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    catalog = {name: tool.inputSchema for name, tool in tools.items()}
    assert "Workspace inventory does not list provider projects" in tools["work_item_capabilities"].description
    resume_hint = tools["work_item_resume"].description
    assert "only from affected_criteria" in resume_hint
    assert all(key in resume_hint for key in ("criteria_refs", "changed_fields", "revalidation_criteria"))
    for action in ("read", "search", "resume"):
        project = catalog["work_item_" + action]["properties"]["project"]
        assert "provider" in project["description"] and "workspace" in project["description"]
        assert "DEMO" not in project["description"]
        assert not Draft202012Validator(project).is_valid("../other")
    for action, argv, args in fixtures:
        name = "work_item_" + action
        expected = {"schema_version": "1", "action": action, **args}
        Draft202012Validator(catalog[name]).validate(args)
        assert main([*cli, action, *argv]) == 0, capsys.readouterr()
        result = asyncio.run(server.call_tool(name, args))
        assert result[1] == {"ok": True}
        assert seen[-2:] == [expected, expected]
        assert asyncio.run(server.call_tool(name, dict(args, approve=True))).isError
    assert len(seen) == 2 * len(fixtures)
    schema = Draft202012Validator(catalog["work_item_prepare"])
    for bad in (dict(change, priority="high"), dict(change, fields={"body": "x", "extra": "y"}),
                dict(change, audience=""), dict(change, action="delete")):
        assert not schema.is_valid({"request_id": "r", "change": bad})
    generic = Draft202012Validator(catalog["prepare"])
    assert not any(token in json.dumps(catalog["prepare"]) for token in
                   ("$defs", "$ref", "work_item.create", "work_item.read", "expires_at"))
    assert not generic.is_valid({"request": {"schema_version": "1", "capability": "work_item.read",
                                              "request_id": "r", "effect": "read", "parameters": {},
                                              "targets": []}})
    assert not ({"work_item_approve", "work_item_refuse"} & catalog.keys())
    config.write_text('[mcp]\ncapabilities=["operations"]')
    stale = asyncio.run(server.call_tool("work_item_execute", {"request_id": "comment1"}))
    assert stale.isError and len(seen) == 2 * len(fixtures)


def test_existing_profiles_and_disjoint_groups(tmp_path, service):
    pytest.importorskip("mcp")
    assert groups({}) == ["operations", "tasks", "collaboration", "ecosystem", "knowledge"]
    assert not any(n.startswith("work_item_") for n in tool_names())
    config = tmp_path / "operator.toml"
    for enabled, disabled in [("work_items", "work_item_publication"), ("work_item_publication", "work_items")]:
        config.write_text(f'[mcp]\ncapabilities=["{enabled}"]')
        server = create_server(service.workspace, tmp_path / "state", config)
        assert {t.name for t in asyncio.run(server.list_tools())} == set(GROUPS[enabled])
        for name in (*GROUPS[disabled], "prepare", "execute", "work_item_approve", "work_item_refuse"):
            result = asyncio.run(server.call_tool(name, {"token": "sensitive-marker"}))
            assert result.isError and "sensitive-marker" not in str(result)


def test_mcp_publication_group_never_overrides_draft_or_pending_approval(bound, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    instance, provider = bound
    config = tmp_path / "operator.toml"
    config.write_text('[mcp]\ncapabilities=["work_items","work_item_publication"]\n')
    server = create_server(instance.workspace, tmp_path / "state", config)
    identity = {"request_id": "publication"}
    request = {**identity, "change": COMMENT}
    with monkeypatch.context() as draft:
        draft.setattr(GovernanceService, "_item_mode", lambda _: "draft")
        capabilities = asyncio.run(server.call_tool("work_item_capabilities", {}))[1]
        assert capabilities["mode"] == "draft" and capabilities["operations"] == ["read", "search"]
        denied = asyncio.run(server.call_tool("work_item_prepare", request))
        assert denied.isError and denied.structuredContent["error"]["code"] == "item_not_allowed"
        assert not instance.store.by_request("publication")
    preview = asyncio.run(server.call_tool("work_item_prepare", request))[1]
    assert preview["preview"]["change"]["audience"] == "internal"
    assert preview["status"] == "pending_approval"
    denied = asyncio.run(server.call_tool("work_item_execute", identity))
    assert denied.isError and denied.structuredContent["error"]["code"] == "run_not_ready"
    assert instance.store.get(preview["run_id"])["status"] == "pending_approval"
    assert not provider.calls


@pytest.mark.parametrize("approve", [True, False])
def test_cli_publication_requires_separate_operator_decision(bound, tmp_path, capsys, approve):
    instance, provider = bound
    cli = ["--workspace", str(instance.workspace), "--runtime-dir", str(tmp_path / "state")]

    def command(*args, code=0):
        result = main([*cli, *args])
        streams = capsys.readouterr()
        assert result == code, streams.err
        return json.loads(streams.err if code == 2 else streams.out)

    path = tmp_path / "comment.json"
    path.write_text(json.dumps(COMMENT))
    preview = command("work-item", "prepare", "publication", "--file", str(path))
    assert preview["status"] == "pending_approval"
    assert preview["preview"]["change"]["audience"] == "internal"
    error = command("approve", preview["run_id"], "--digest", "0" * 64, code=2)
    assert error["error"]["code"] == "approval_digest_mismatch"
    assert provider.calls == 0
    arguments = [preview["run_id"], "--digest", preview["request_digest"]]
    if approve:
        receipt = command("approve", *arguments)
        assert receipt["status"] == "ready"
        assert command("work-item", "execute", "publication")["reason"] == "CONFIRMED"
        assert provider.calls == 1
    else:
        receipt = command("work-item", "refuse", *arguments, code=1)
        assert receipt["status"] == "failed" and receipt["reason"] == "REFUSED"
        assert command("work-item", "execute", "publication", code=1)["reason"] == "REFUSED"
        assert provider.calls == 0
    assert receipt["request_digest"] == preview["request_digest"]
    assert "authorization" not in receipt and COMMENT["fields"]["body"] not in json.dumps(receipt)
