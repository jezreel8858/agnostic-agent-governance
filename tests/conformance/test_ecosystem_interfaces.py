"""One official stdio server, two destinations and an independent operator CLI."""

import asyncio
import hashlib
import json
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

from aag.application.project import initialize
from aag.interfaces import cli


@pytest.fixture
def command(tmp_path, monkeypatch):
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    for alias in ("service", "web"):
        root = tmp_path / alias
        root.mkdir()
        initialize(root, "same-id")
        (root / "note.txt").write_bytes(b"before")
    config = tmp_path / "operator.toml"
    config.write_text('runtime_dir="runtime"\n[ecosystems.local.projects]\nservice="service"\nweb="web"\n',
                      encoding="utf-8")
    return ["--config", str(config), "--ecosystem", "local"]


def test_cli_selection_never_depends_on_cwd_or_last_project(command, tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main([*command, "--workspace", str(tmp_path), "projects"])
    capsys.readouterr()
    assert cli.main([*command, "projects"]) == 0
    projects = json.loads(capsys.readouterr().out)["projects"]
    first = projects[0]["project_ref"]
    assert cli.main([*command, "--project", first, "init"]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response["result"]["status"] == "unchanged" and response["project_ref"] == first
    for args, code in [
        (["bind-legacy-state"], "workspace_required"),
        ([*command, "--project", first, "bind-legacy-state"], "workspace_required"),
        ([*command[:2], "--workspace", str(tmp_path / "service"), "bind-legacy-state"], "legacy_state_missing"),
        (["projects"], "ecosystem_required"),
        (["--project", first, "init"], "ecosystem_required"),
        ([*command, "--project", first, "mcp"], "unexpected_project"),
        ([*command, "approve", "run", "--digest", "a" * 64], "project_required"),
        ([*command, "task", "approve", "task", "--digest", "a" * 64, "--revision", "1"], "project_required"),
        ([*command, "--project", "web", "init"], "invalid_project_ref"),
        ([*command, "--project", str(tmp_path), "init"], "invalid_project_ref"),
        ([*command, "render", "--host", "copilot-jetbrains", "--output", str(tmp_path)],
         "ecosystem_path_overlap"),
        ([*command, "render", "--host", "copilot-vscode", "--output", str(tmp_path / "web" / "bundle")],
         "ecosystem_path_overlap"),
    ]:
        assert cli.main(args) == 2
        assert json.loads(capsys.readouterr().err)["error"]["code"] == code
    assert not (tmp_path / "runtime").exists()


def test_stdio_requires_explicit_routing_including_consultations(command, tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    server = StdioServerParameters(
        command=sys.executable, args=["-m", "aag", *command, "mcp"],
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")},
    )

    def operator(*args, code=0):
        with redirect_stdout(StringIO()) as output:
            assert cli.main([*command, *args]) == code
        return json.loads(output.getvalue())

    async def scenario():
        async with stdio_client(server, errlog=sys.stderr) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {tool.name: tool.inputSchema for tool in (await session.list_tools()).tools}
            assert tools.pop("ecosystem_projects")["properties"] == {}
            assert tools.pop("ecosystem_plan_status")["required"] == ["plan"]
            assert tools.pop("project_resolve")["required"] == ["workspace"]
            assert len(tools) == 18 and all("project_ref" in s["required"] for s in tools.values())
            assert not any("approve" in name or "resolve" in name or "bind" in name for name in tools)

            async def call(tool, **args):
                result = await session.call_tool(tool, args)
                assert not result.isError, result.content
                return result.structuredContent

            listing = await call("ecosystem_projects")
            assert listing == operator("projects")
            a, b = [item["project_ref"] for item in listing["projects"]]
            assert not (tmp_path / "runtime").exists()
            for name in ("consultation_status", "run_status", "plan_status"):
                invalid = {"run_id": "missing", "plan_id": "missing"}
                assert (await session.call_tool(name, invalid)).isError
                result = await session.call_tool(name, {**invalid, "project_ref": "service"})
                assert result.isError and result.structuredContent["error"]["code"] == "invalid_project_ref"
            assert not (tmp_path / "runtime").exists()

            request = {
                "schema_version": "1", "request_id": "same", "capability": "workspace.write", "effect": "write",
                "targets": ["note.txt"], "parameters": {"changes": [{
                    "path": "note.txt", "before_sha256": hashlib.sha256(b"before").hexdigest(), "content": "done",
                }]},
            }
            run = (await call("prepare", project_ref=a, request=request))["result"]
            assert run["status"] == "pending_approval"
            ref = {"run_id": run["run_id"]}
            wrong = await session.call_tool("run_status", {"project_ref": b, **ref})
            assert wrong.isError
            assert (await session.call_tool("execute", ref)).isError
            assert (await session.call_tool("execute", {"project_ref": a, **ref})).isError
            approved = operator("--project", a, "approve", run["run_id"], "--digest", run["request_digest"])
            inspected = await call("run_status", project_ref=a, **ref)
            assert inspected["result"]["authorization"] == approved["result"]["authorization"]
            assert inspected == operator("--project", a, "status", run["run_id"])
            done = await call("execute", project_ref=a, **ref)
            assert done["result"]["status"] == "succeeded" and done["project_ref"] == a
            assert (tmp_path / "service" / "note.txt").read_bytes() == b"done"
            assert (tmp_path / "web" / "note.txt").read_bytes() == b"before"

            common = {"objective": "Check note", "scope": ["note.txt"],
                      "acceptance_criteria": ["note exists"], "validation": ["inspect"]}
            plan = {"schema_version": "1", "plan_id": "note", "plan_revision": 1, **common,
                    "baseline": {"repository": "demo", "revision": "base"}, "decisions": ["read note"],
                    "tasks": [{"task_id": "inspect", **common}]}
            shared = {"schema_version": "1", "ecosystem_id": "local", "plan_id": "both",
                      "plan_revision": 1, "objective": "Compare notes", "projects": []}
            for project in (a, b):
                receipt = (await call("plan_register", project_ref=project, plan=plan))["result"]
                shared["projects"].append({"project_ref": project, "plan_id": "note", "plan_revision": 1,
                                           "plan_digest": receipt["plan_digest"]})
            artifact = tmp_path / "plan.json"
            artifact.write_text(json.dumps(shared), encoding="utf-8")
            args = ["ecosystem-plan", "status", "--file", str(artifact)]
            progress = await call("ecosystem_plan_status", plan=shared)
            assert progress == operator(*args) and len(progress["ready_tasks"]) == 2
            assert (await session.call_tool("ecosystem_plan_status", {"file": str(artifact)})).isError
            with Path(command[1]).open("a", encoding="utf-8") as settings:
                settings.write("third='offline'\n")
            changed = await session.call_tool("run_status", {"project_ref": a, **ref})
            assert changed.isError and changed.structuredContent["error"]["code"] == "ecosystem_changed"
            shared["projects"][0]["plan_digest"] = "a" * 64
            artifact.write_text(json.dumps(shared), encoding="utf-8")
            assert operator(*args, code=1)["partial"]

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
