"""Window-bound transports over real isolated workspace data and the optional SDK."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from test_ecosystem_plans import artifact, link
from test_plans import plan
from test_workspace_discovery import inventory, repository

from aag.application.service import Ecosystem, doctor, initialize_project, parallel_runtime
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main
from aag.interfaces.mcp import create_server, probe_transport, probe_window


@pytest.fixture
def profiles(tmp_path):
    pytest.importorskip("mcp")
    root = tmp_path.resolve()
    a, b = root / "A", root / "B"
    a.mkdir()
    repository(b)
    config = root / "é operador.toml"
    config.write_text(
        f"runtime_dir='runtime'\n[parallel]\nallowed=['{root.as_posix()}']\n"
        "[mcp]\ncapabilities=['operations','collaboration','parallel','ecosystem']\n"
        "[ecosystems.demo.projects]\nA='A'\nB='B'\n",
        encoding="utf-8",
    )
    return a, b, config


def setup(profiles, window, *, ecosystem=None, multi=True):
    a, b, config = profiles
    runtime = (ecosystem.parallel(window) if ecosystem else
               parallel_runtime(window, workspace=a, config_file=config))
    runtime.windows.setup(a)
    selected = inventory(config.parent / f"{window}.json", *([a, b] if multi else [a]))
    options = {"source": "inventory", "inventory": selected}
    preview = runtime.windows.sync(**options, dry_run=True)
    runtime.windows.sync(**options, admit=preview["admission_digest"])
    return selected


async def call(server, tool, error=None, **kwargs):
    result = await server.call_tool(tool, kwargs)
    if error:
        assert result.isError and result.structuredContent["error"]["code"] == error
    else:
        assert isinstance(result, tuple), result
        return result[1]


def test_separate_bound_servers_reuse_until_conflict_and_route_concurrent_projects(profiles):
    a, _, config = profiles
    selected = setup(profiles, "left")
    setup(profiles, "right", multi=False)
    left = create_server(a, config_file=config, window="left", skill_scope="user")
    right = create_server(a, config_file=config, window="right", skill_scope="project")
    assert "aag-planning" in left.instructions and "aag-planning" not in right.instructions

    async def scenario():
        first, second = await asyncio.gather(
            call(left, "workspace_inventory"), call(right, "workspace_inventory"),
        )
        assert first["window"] == "left" and second["window"] == "right"
        assert {p["alias"] for p in first["projects"]} == {"A", "B"}
        assert [p["alias"] for p in second["projects"]] == ["A"]
        targets = {p["alias"]: p["context"] for p in first["projects"]}
        await call(left, "workspace_inventory", "window_mismatch", window="right")
        await call(left, "workspace_roots", "window_mismatch", window="right")
        await call(left, "workspace_roots", "inventory_restricted")
        await call(left, "pending", "work_context_required")
        await call(left, "pending", "window_mismatch", work_context=second["projects"][0]["context"])
        query = {"schema_version": "1", "action": "list"}
        assert await call(left, "work_context", request=query) == await call(
            left, "work_context", request={**query, "window": "left"})
        await call(left, "work_context", "window_mismatch", request={**query, "window": "right"})
        await asyncio.gather(*(call(left, "plan_register", plan=plan(objective=alias), work_context=ctx)
                               for alias, ctx in targets.items()))
        results = await asyncio.gather(*(call(left, "plan_status", plan_id="answer", view="resume",
                                              work_context=ctx) for ctx in targets.values()))
        assert [row["objective"] for row in results] == list(targets)
        await call(left, "plan_list", "work_context_required")
        inventory(selected, a)
        assert await call(left, "workspace_inventory") == first
        after = await call(left, "workspace_inventory", refresh=True)
        assert after["generation"] > first["generation"] and len(after["projects"]) == 1
        await call(left, "pending", "inventory_conflict", work_context=targets["A"])
        assert await call(right, "workspace_inventory") == second

    asyncio.run(scenario())


def test_bound_ecosystem_requires_matching_inventory_ref(profiles):
    eco = Ecosystem("demo", config_file=profiles[2])
    setup(profiles, "team", ecosystem=eco)
    server = create_server(ecosystem=eco, window="team")

    async def scenario():
        first, second = (await call(server, "workspace_inventory"))["projects"]
        ref = first["project_ref"]
        await call(server, "pending", "work_context_required", project_ref=ref)
        await call(server, "pending", "handoff_project_mismatch", project_ref=ref, work_context=second["context"])
        result = await call(server, "pending", project_ref=ref, work_context=first["context"])
        assert result["project_ref"] == ref and not result["result"]["items"]

    asyncio.run(scenario())


def test_bound_ecosystem_intersects_every_lookup_and_rechecks_admission(profiles, monkeypatch):
    a, b, config = profiles
    eco = Ecosystem("demo", config_file=config)
    selected = setup(profiles, "team", ecosystem=eco)
    legacy = create_server(ecosystem=eco)
    server = create_server(ecosystem=eco, window="team")
    ra, rb = [row["project_ref"] for row in eco.projects()["projects"]]
    la, lb = [link(ref, eco.service(ref), plan(objective=key)) for ref, key in ((ra, "A"), (rb, "B"))]

    async def scenario():
        original = (await call(server, "workspace_inventory"))["projects"]
        assert (await call(server, "ecosystem_plan_status", plan=artifact([la, lb])))["projects"][1]["tasks"]
        inventory(selected, a)
        only = (await call(server, "workspace_inventory", refresh=True))["projects"]
        assert [p["alias"] for p in only] == ["A"]
        visible = (await call(server, "ecosystem_projects"))["projects"]
        assert [p["project_ref"] for p in visible] == [only[0]["project_ref"]]
        assert (await call(server, "project_resolve", workspace=str(a)))["project_ref"] == only[0]["project_ref"]
        await call(server, "project_resolve", "project_not_in_window", workspace=str(b))
        await call(server, "pending", "inventory_conflict", project_ref=original[1]["project_ref"],
                   work_context=original[1]["context"])
        assert (await call(server, "ecosystem_plan_status", plan=artifact([la])))["projects"][0]["tasks"]
        assert (await call(legacy, "project_resolve", workspace=str(b)))["project_ref"] == rb
        assert len((await call(legacy, "ecosystem_projects"))["projects"]) == 2
        assert (await call(legacy, "ecosystem_plan_status", plan=artifact([lb])))["projects"][0]["tasks"]
        with monkeypatch.context() as patch:
            patch.setattr("aag.application.service.GovernanceService.plan_status",
                          lambda *_a, **_kw: pytest.fail("read before authorizing every project"))
            for entries in ([lb], [la, lb], [{**lb, "project_ref": original[1]["project_ref"]}]):
                await call(server, "ecosystem_plan_status", "project_not_in_window", plan=artifact(entries))
        inventory(selected, a, b)
        assert (await call(server, "workspace_inventory", refresh=True))["projects"][0]["alias"] == "A"
        assert len((await call(server, "ecosystem_projects"))["projects"]) == 1
        (a / ".aag/project.yaml").rename(a / "offline")
        assert not (await call(server, "ecosystem_projects"))["projects"]
        await call(server, "ecosystem_plan_status", "project_not_in_window", plan=artifact([la]))

    asyncio.run(scenario())


def test_invalid_start_does_not_initialize_or_fall_back_and_unbound_servers_keep_legacy(profiles, capsys):
    a, b, config = profiles
    assert main(["--config", str(config), "mcp", "--window", "left"]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "workspace_required"
    with pytest.raises(GovernanceError) as missing:
        create_server(a, config_file=config, window="left")
    assert missing.value.code == "window_missing" and not (config.parent / "runtime").exists()
    setup(profiles, "default", multi=False)
    with pytest.raises(GovernanceError) as mismatch:
        create_server(b, config_file=config, window="default")
    assert mismatch.value.code == "window_mismatch"
    assert len(list(config.parent.rglob("runs.sqlite3"))) == 1
    legacy = create_server(a, config_file=config)
    assert asyncio.run(call(legacy, "workspace_inventory"))["window"] == "default"
    assert not asyncio.run(call(legacy, "pending"))["items"]
    config.write_text("runtime_dir='runtime'\n", encoding="utf-8")
    with pytest.raises(GovernanceError) as disabled:
        create_server(a, config_file=config, window="default")
    assert disabled.value.code == "invalid_mcp_capabilities"


def test_real_stdio_recovers_without_window_argument_or_refresh(profiles):
    a, _, config = profiles
    selected = setup(profiles, "editor")
    selected.unlink()
    args = ["-I", "-B", "-m", "aag", "--workspace", str(a), "--config", str(config),
            "mcp", "--window", "editor", "--skill-scope", "user"]
    result = probe_window(str(Path(sys.executable).absolute()), args, timeout=60)
    assert result["calls"] == 3 and result["duration_ns"] > 0
    assert result["inventory"]["window"] == "editor"
    assert {p["alias"] for p in result["inventory"]["projects"]} == {"A", "B"}
    assert "workspace_roots" in result["tools"] and str(a) not in str(result)
    with pytest.raises(GovernanceError) as failure:
        probe_window(sys.executable, [*args, None])
    assert failure.value.code == "mcp_probe_failed" and str(config) not in str(failure.value)


@pytest.mark.parametrize("ecosystem", [False, True])
def test_doctor_synthetic_bound_probe_never_opens_real_window(profiles, ecosystem):
    a, b, config = profiles
    initialize_project(a, "A")
    initialize_project(b, "B")
    target = {"ecosystem": Ecosystem("demo", config_file=config)} if ecosystem else {"workspace": a}
    report = doctor(None, config, probe=True, mcp=True, **target)
    assert report["status"] != "failed"
    probe_transport(report, timeout=60)
    assert report["items"][-1]["code"] == "mcp_stdio"
    assert not list(config.parent.rglob("coordination.sqlite3"))
    assert not (a / ".aag/workspace.yaml").exists()
