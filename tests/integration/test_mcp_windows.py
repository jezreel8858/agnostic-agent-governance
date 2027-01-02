"""Window-bound transports over real isolated workspace data and the optional SDK."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_ecosystem_plans import artifact, link
from test_plans import plan
from test_workspace_discovery import inventory, repository

from aag.application.service import Ecosystem, doctor, initialize_project, parallel_runtime
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main
from aag.interfaces.discovery_cache import DiscoveryCache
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


def test_first_read_contract_in_new_window_and_unbound_catalog(profiles):
    a, _, config = profiles
    setup(profiles, "named")
    bound = create_server(a, config_file=config, window="named")
    unbound = create_server(a, config_file=config)

    async def scenario():
        tools = {tool.name: tool.description for tool in await bound.list_tools()}
        assert '"action":"list"' in tools["work_context"] and "work_id" in tools["work_context"]
        assert "linked=false" in tools["workspace_inventory"]
        assert "Required: work_context" in tools["pending"]
        assert "projects[].context" in tools["pending"]
        assert "Empty pending items say nothing about active demands" in tools["pending"]
        assert "action=list for active demands" in tools["work_context"]
        assert "Never add top-level generation" in tools["workspace_inventory"]
        plain = {tool.name: tool.description for tool in await unbound.list_tools()}
        for catalog in (tools, plain):
            assert "before even listing demands" in catalog["work_context"]
            assert "ask which server and project" in catalog["work_context"]
            assert "For project resume omit reference" in catalog["work_context"]
            assert "exact work reference" in catalog["work_context"]
            assert "status with project_ref" in catalog["work_context"]
            assert "project_match=confirmed" in catalog["work_context"]
            assert "has_more" in catalog["work_context"] and "after" in catalog["work_context"]
            assert "Start discovery with workspace_inventory" in catalog["workspace_roots"]
            assert "confirm server and project before work_context" in catalog["workspace_inventory"]
        assert "Required: work_context" not in plain["pending"]
        assert "work_context list" not in plain["pending"]
        assert "explicit window" in plain["work_context"]
        for server in (bound, unbound):
            assert all(marker in server.instructions for marker in ("targets[].next", "next=claim", "next=continue"))
        for tool, args, code, hint in (
            ("work_context", {"request": {"action": "list"}}, "unsupported_schema_version", 'schema_version "1"'),
            ("work_context", {"request": {"schema_version": "1", "action": "status"}},
             "invalid_contract", "work_id"),
            ("pending", {}, "work_context_required", "workspace_inventory"),
        ):
            reply = await bound.call_tool(tool, args)
            error = reply.structuredContent["error"]
            assert reply.isError and error["code"] == code and hint in reply.content[0].text
            assert hint in error["remediation"] and not error["operator_action_required"] and not error["retryable"]
        await call(bound, "work_context", request={"schema_version": "1", "action": "list"})
        await call(unbound, "pending")

    asyncio.run(scenario())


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
        # A host merged the inventory envelope into a main checkout context.
        mixed = {**targets["A"], "generation": first["generation"]}
        rejected = await left.call_tool("pending", {"work_context": mixed})
        problem = rejected.structuredContent["error"]
        assert rejected.isError and problem["code"] == "invalid_contract"
        assert "projects[].context" in problem["remediation"]
        assert "inventory_generation without adding generation" in problem["remediation"]
        assert not problem["retryable"]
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


@pytest.mark.parametrize("skill_scope", [None, "user", "project"])
def test_authorized_selection_is_distinct_from_observation_and_pending(profiles, skill_scope):
    from benchmarks.progressive_client import choose_project

    a, _, config = profiles
    setup(profiles, "pilot")
    server = create_server(a, config_file=config, window="pilot", skill_scope=skill_scope)

    async def scenario():
        catalog = {t.name: t.description for t in await server.list_tools()}
        for guide in (server.instructions, catalog["workspace_inventory"]):
            assert all(word in guide for word in ("force", "auto", "complete", "cached=false", "IDE"))
        assert len(server.instructions.encode()) <= 4096
        assert "Resume by reads only" in server.instructions
        assert "sole match or offer matching choices" in server.instructions
        assert "Never infer ownership from chat" in server.instructions
        assert "demand list" in catalog["pending"]
        direct = await call(server, "workspace_inventory")
        assert "observation" not in direct
        assert direct == await call(server, "workspace_inventory", observe="off")
        calls = []

        async def read(tool, **inputs):
            calls.append(tool)
            return await call(server, tool, **inputs)

        observed = await read("workspace_inventory", observe="auto")
        assert observed["projects"] == direct["projects"]
        event = observed["observation"]
        assert event["source"] == "inventory" and event["available"] and not event["cached"]
        assert "target" not in event
        assert calls == ["workspace_inventory"]  # H04 ends here
        answers = []
        first, basis = choose_project(observed, ask=lambda labels: answers.append(labels) or 1)
        assert basis == "assisted" and len(answers) == 1
        second, _ = choose_project(observed, alias=answers[0][1])
        assert second != first
        # Two independent callers start on the same project. Only one switches.
        chat_a = chat_b = first
        chat_a = second
        reordered = {**observed, "projects": observed["projects"][::-1]}
        for choice in (chat_a, chat_b):
            row = choice.current(reordered)
            assert row["alias"] == choice.alias
            assert not (await read("pending", work_context=row["context"]))["items"]
        assert calls == ["workspace_inventory", "pending", "pending"]
        fresh = await read("workspace_inventory", observe="force", target=str(a))
        assert not fresh["observation"]["cached"]
        resolved, basis = choose_project(fresh, open_project=True)
        assert basis == "host_focus" and resolved.alias == "A"
        with pytest.raises(ValueError, match="binding_conflict"):
            choose_project(fresh, alias="B")

    asyncio.run(scenario())


def test_shared_filter_cannot_select_open_project_or_cross_bound_windows(profiles):
    from benchmarks.progressive_client import choose_project

    a, b, config = profiles
    setup(profiles, "left", multi=False)
    setup((b, a, config), "right", multi=False)
    runtime = parallel_runtime("left", workspace=a, config_file=config)
    work = runtime.request({"schema_version": "1", "window": "left", "action": "create",
                            "request_id": "synthetic"})["work_id"]

    async def scenario():
        previous = None
        for root, window in ((a, "left"), (b, "right"), (a, "left")):
            server = create_server(root, config_file=config, window=window)
            view = await call(server, "workspace_inventory", observe="auto")
            assert [r["alias"] for r in view["projects"]] == [root.name]
            with pytest.raises(ValueError, match="unresolved_binding"):
                choose_project(view, open_project=True)
            with pytest.raises(ValueError, match="cancelled"):
                choose_project(view, open_project=True, ask=lambda _: None)
            choice, basis = choose_project(view, open_project=True, ask=lambda _: 1)
            assert basis == "assisted"
            if previous:
                with pytest.raises(ValueError, match="selection_lost"):
                    previous[0].current(view)
                await call(server, "pending", "window_mismatch", work_context=previous[1])
            previous = choice, choice.current(view)["context"]
            page = await call(server, "work_context", request={"schema_version": "1", "action": "list"})
            assert [row["work_id"] for row in page["items"]] == ([work] if root == a else [])
            # A window demand can exist even when the project's operation queue is empty.
            assert not (await call(server, "pending", work_context=previous[1]))["items"]
            if root == b:
                await call(server, "work_context", "unknown_work",
                           request={"schema_version": "1", "action": "status", "work_id": work})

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
        observed = await call(server, "workspace_inventory", observe="force", target=str(b))
        assert observed["projects"] == only and "B" not in str(observed["observation"])
        assert observed["observation"]["target"]["status"] == "outside_policy"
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


def registry(profiles, window="live"):
    a, _, config = profiles
    windows = parallel_runtime(window, workspace=a, config_file=config).windows
    windows.setup(a)
    windows.sync()
    return windows


class Roots:
    """A roots-capable session without listChanged. A transport failure is never an empty selection."""

    def __init__(self, *folders):
        self.calls = 0
        self.negotiations = 0
        self.folders = folders

    def check_client_capability(self, capability):
        self.negotiations += 1
        return capability.roots is not None and not capability.roots.listChanged

    async def list_roots(self):
        from mcp.types import ListRootsResult, Root

        self.calls += 1
        await asyncio.sleep(0)
        if self.folders is None:
            raise TimeoutError("must not leak")
        return ListRootsResult(roots=[Root(uri=p.as_uri()) for p in self.folders])


@pytest.mark.skipif(os.name != "nt", reason="Windows file URI drive syntax")
def test_encoded_drive_roots_are_local_and_decoded_once(profiles, monkeypatch):
    a, b, config = profiles
    folder = a / "café A %20" / "project"
    folder.mkdir(parents=True)
    registry((folder, b, config))
    server = create_server(folder, config_file=config, window="live")
    host = Roots()
    monkeypatch.setattr(server, "get_context", lambda: SimpleNamespace(session=host))
    def drive(separator):
        return folder.as_uri().replace(f"/{folder.drive}/", f"/{folder.drive[0].lower()}{separator}/", 1)

    async def observe(root):
        host.folders = (SimpleNamespace(as_uri=lambda: root),)
        return await call(server, "workspace_inventory", observe="force")

    async def scenario():
        baseline = await call(server, "workspace_inventory")
        for sep in (":", "%3A", "%3a"):
            result = await observe(drive(sep))
            evidence = result.pop("observation")
            assert evidence["available"] and evidence["source"] == "roots"
            assert evidence["coverage"] == "unknown" and not evidence["changes"]
            assert result == baseline
        for invalid in (drive("%253A"), "file://server/share"):
            result = await observe(invalid)
            assert not result.pop("observation")["available"]
            assert result == baseline

    asyncio.run(scenario())


def test_work_list_filters_by_exact_reference_in_the_bound_window(profiles):
    a, _, config = profiles
    registry(profiles)
    server = create_server(a, config_file=config, window="live")

    async def work(action, **fields):
        return await call(server, "work_context", request={
            "schema_version": "1", "window": "live", "action": action, **fields,
        })

    async def scenario():
        for ref in ("BUG-123", "FEAT-456", "BUG-789"):
            await work("create", request_id=ref, reference=ref)
        for ref in ("bug-123", "BUG-123 ", "A", "Onde paramos no projeto repo-00"):
            assert not (await work("list", limit=10, reference=ref))["items"]
        exact, = (await work("list", limit=10, reference="BUG-123"))["items"]
        assert exact["reference"] == "BUG-123"
        unfiltered = (await work("list"))["items"]
        assert exact in unfiltered
        assert {row["reference"] for row in unfiltered} == {"BUG-123", "FEAT-456", "BUG-789"}

    asyncio.run(scenario())


def test_observation_ttl_concurrency_and_connection_isolation(profiles, monkeypatch):
    a, b, config = profiles
    registry(profiles)
    now = 100.0
    monkeypatch.setattr("aag.interfaces.mcp.DiscoveryCache", lambda: DiscoveryCache(clock=lambda: now))
    server = create_server(a, config_file=config, window="live")
    first, second = Roots(a, b), Roots(a)
    connection = SimpleNamespace(session=first)
    monkeypatch.setattr(server, "get_context", lambda: connection)

    async def observe(mode="auto", **kwargs):
        return (await call(server, "workspace_inventory", observe=mode, **kwargs))["observation"]

    async def scenario():
        nonlocal now
        baseline = await call(server, "workspace_inventory")
        assert await call(server, "workspace_inventory", observe="off", refresh=False) == baseline
        for args in ({"observe": "auto", "refresh": True}, {"observe": "force", "refresh": True},
                     {"modules": True}, {"target": str(b)}):
            await call(server, "workspace_inventory", "invalid_observation", **args)
        assert first.calls == 0
        results = await asyncio.gather(*(observe() for _ in range(3)))
        assert first.calls == 1 and sum(item["cached"] for item in results) == 2
        for item in results:
            assert item["source"] == "roots" and item["coverage"] != "complete"
            assert {"status": "new_candidate", "alias": "B"} in item["changes"]
            assert "project_ref" not in str(item) and str(config.parent) not in str(item)
        connection.session = second
        other = await observe()
        assert not other["cached"] and second.calls == 1 and '"B"' not in json.dumps(other)
        connection.session = first
        now += 4.9
        assert (await observe())["cached"] and first.calls == 1
        now += 0.2
        assert not (await observe())["cached"] and first.calls == 2
        first.folders = (a,)
        assert not (await observe("force"))["cached"] and first.calls == 3
        first.folders = (b, a)
        found = await observe(target=str(b))
        assert first.calls == 4 and not found["cached"] and found["changed"]
        assert await call(server, "workspace_inventory") == baseline
        await call(server, "workspace_inventory", refresh=True)
        assert not (await observe())["cached"] and first.calls == 5
        (a / ".aag/project.yaml").rename(a / "suspended")
        suspended = await call(server, "workspace_inventory", observe="auto")
        assert not suspended["projects"] and suspended["suspended"][0]["alias"] == "A"
        (a / "suspended").rename(a / ".aag/project.yaml")
        assert not (await observe())["cached"] and first.calls == 6
        assert not (b / ".aag").exists()

    asyncio.run(scenario())


def test_unavailable_roots_retry_without_changing_admission(profiles, monkeypatch):
    a, b, config = profiles
    registry(profiles)
    server = create_server(a, config_file=config, window="live")
    host = Roots()
    monkeypatch.setattr(server, "get_context", lambda: SimpleNamespace(session=host))

    async def scenario():
        before = await call(server, "workspace_inventory")
        for folders in ((), None, (a,) * 129):
            host.folders = folders
            result = await call(server, "workspace_inventory", observe="auto")
            event = result.pop("observation")
            assert not event["available"] and not event["cached"] and "roots_unavailable" in event["issues"]
            assert "must not leak" not in str(event)
            assert result == before
        host.folders = (a, b)
        recovered = await call(server, "workspace_inventory", observe="auto")
        assert recovered.pop("observation")["available"] and recovered == before and host.calls == 4

    asyncio.run(scenario())


def test_incomplete_inventory_qualifies_authorization_without_changing_selection(profiles):
    a, b, config = profiles
    selected = setup(profiles, "pilot")
    server = create_server(a, config_file=config, window="pilot")

    async def scenario():
        authorized = await call(server, "workspace_inventory", observe="off")
        assert "scope_hint" not in authorized
        inventory(selected, a, b, complete=False)
        partial = await call(server, "workspace_inventory", observe="force")
        assert partial["observation"]["coverage"] == "partial"
        assert partial["observation"]["issues"] == ["inventory_partial"]
        assert partial["observation"]["available"] and not partial["observation"]["cached"]
        selected.unlink()
        missing = await call(server, "workspace_inventory", observe="force")
        assert not missing["observation"]["available"]
        assert missing["observation"]["coverage"] == "unknown"
        for response in (partial, missing):
            assert "authorized projects only" in response["scope_hint"]
            assert "cannot confirm whether any project is open" in response["scope_hint"]
            assert "scope_hint" not in response["observation"]
            assert response["projects"] == authorized["projects"]
            assert response["generation"] == authorized["generation"]
        inventory(selected, a, b)
        restored = await call(server, "workspace_inventory", observe="force")
        assert restored["observation"]["coverage"] == "complete"
        assert "scope_hint" not in restored
        assert await call(server, "workspace_inventory") == authorized

    asyncio.run(scenario())


def test_explicit_selection_observes_only_saved_file_and_does_not_write_metrics(profiles, monkeypatch):
    a, b, config = profiles
    config.write_text(config.read_text(encoding="utf-8") + "[observability]\nenabled=true\n", encoding="utf-8")
    selected = setup(profiles, "locked", multi=False)
    server = create_server(a, config_file=config, window="locked")
    host = Roots(a, b)
    monkeypatch.setattr(server, "get_context", lambda: SimpleNamespace(session=host))

    def state():
        return {p: p.stat().st_mtime_ns for p in config.parent.rglob("*") if p.is_file()}

    async def scenario():
        before = state()
        for mode in ("auto", "force"):
            report = await call(server, "workspace_inventory", observe=mode, target=str(b))
            event = report["observation"]
            assert event["source"] == "inventory" and not event["changes"]
            assert event["target"]["status"] != "resolved" and '"B"' not in json.dumps(event)
            assert [row["alias"] for row in report["projects"]] == ["A"]
        assert state() == before and not (b / ".aag").exists()
        stamp = selected.stat()
        inventory(selected, b)
        os.utime(selected, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        assert selected.stat().st_size == stamp.st_size and selected.stat().st_mtime_ns == stamp.st_mtime_ns
        after = (await call(server, "workspace_inventory", observe="auto"))["observation"]
        assert not after["cached"] and after["changed"]
        await call(server, "workspace_roots", "inventory_restricted")
        unbound = create_server(a, config_file=config)
        monkeypatch.setattr(unbound, "get_context", lambda: SimpleNamespace(session=host))
        await call(unbound, "workspace_roots", "inventory_restricted", window="locked")
        assert host.negotiations == host.calls == 0

    asyncio.run(scenario())


@pytest.mark.parametrize("bound", [False, True])
def test_ecosystem_roots_do_not_restore_retired_binding(profiles, monkeypatch, bound):
    a, b, config = profiles
    eco = Ecosystem("demo", config_file=config)
    window = eco.parallel("live").windows
    file = inventory(config.parent / "live.code-workspace", a, b)
    window.setup(a)
    window.sync(source="code-workspace", inventory=file)
    original = window.selected()
    inventory(file, a)
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    retired = window.selected()
    server = create_server(ecosystem=eco, window="live" if bound else None)
    host = Roots(a, b)
    monkeypatch.setattr(server, "get_context", lambda: SimpleNamespace(session=host))

    async def scenario():
        result = await call(server, "workspace_roots", window="live")
        assert [row["alias"] for row in result["projects"]] == ["A"]
        if bound:
            assert "candidates" not in result
        else:
            assert result["candidates"] == [{"alias": "B", "path": str(b), "status": "previously_admitted"}]
        assert window.selected() == retired
        options = {"source": "roots", "folders": [a, b]}
        window.sync(**options, confirm=window.sync(**options, dry_run=True)["selection_digest"])
        host.folders = (a,)
        active = await call(server, "workspace_roots", window="live")
        assert {row["alias"] for row in active["projects"]} == {"A", "B"}
        assert window.selected()["projects"] == original["projects"]

    asyncio.run(scenario())


def test_old_roots_round_trip_cannot_publish_into_new_selection(profiles, monkeypatch):
    a, b, config = profiles
    windows = registry(profiles)
    server = create_server(a, config_file=config, window="live")
    selected = inventory(config.parent / "restricted.json", a)

    class RacingHost(Roots):
        async def list_roots(self):
            await asyncio.to_thread(windows.sync, source="inventory", inventory=selected)
            return await super().list_roots()

    host = RacingHost(a, b)
    monkeypatch.setattr(server, "get_context", lambda: SimpleNamespace(session=host))

    async def scenario():
        conflict = await server.call_tool("workspace_inventory", {"observe": "auto"})
        error = conflict.structuredContent["error"]
        assert conflict.isError and error["code"] == "inventory_conflict"
        assert "same arguments" in error["remediation"] and "once" in error["remediation"]
        assert "work_context" not in error["remediation"] and "omit window" in error["remediation"]
        current = await call(server, "workspace_inventory", observe="auto")
        assert current["observation"]["source"] == "inventory" and not current["observation"]["cached"]
        assert host.calls == 1 and "B" not in [row["alias"] for row in current["projects"]]
        assert not (b / ".aag").exists()

    asyncio.run(scenario())


@asynccontextmanager
async def connect_window(config, a, window, host=None, *, ecosystem=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def folders(_):
        return await host.list_roots()

    scope = ["--ecosystem", "demo"] if ecosystem else ["--workspace", str(a)]
    binding = ["--window", window] if window is not None else []
    params = StdioServerParameters(
        command=sys.executable, cwd=str(config.parent),
        args=["-I", "-B", "-m", "aag", *scope, "--config", str(config), "mcp", *binding])
    async with (stdio_client(params, errlog=sys.stderr) as (read, write),
                ClientSession(read, write, list_roots_callback=folders if host else None) as client):
        await client.initialize()
        yield client


def test_cli_retirement_survives_stdio_roots_refresh_and_restart(profiles, capfd):
    a, _, config = profiles
    a.rmdir()
    repository(a)
    d = repository(config.parent / "D")
    for name in ("B", "C"):
        (a / name).mkdir()
    file = inventory(config.parent / "live.code-workspace", a, a / "B", a / "C", d)
    host = Roots(a, d)

    def cli(*args):
        code = main(["--workspace", str(a), "--config", str(config), "workspace", *map(str, args),
                     "--window", "live"])
        streams = capfd.readouterr()
        assert code == 0, streams
        return json.loads(streams.out)

    cli("setup")
    args = ("sync", "--source", "code-workspace", "--inventory", file)
    digest = cli(*args, "--dry-run")["admission_digest"]
    assert cli(*args, "--admit", digest)["generation"] == 2

    async def request(client, tool, error=None, **inputs):
        result = await client.call_tool(tool, inputs)
        if error:
            assert result.isError and result.structuredContent["error"]["code"] == error, result.content
        else:
            assert not result.isError, result.content
        return result.structuredContent

    async def scenario():
        async with connect_window(config, a, "live", host) as live:
            first = await request(live, "workspace_inventory")
            previous = next(row["context"] for row in first["projects"] if row["alias"] == "D")
            inventory(file, a, a / "B", a / "C")
            review = cli("sync", "--dry-run")
            assert review["removals"] == ["D"]
            assert cli("sync", "--confirm", review["selection_digest"])["generation"] == 3
            only = cli("status")
            assert [p["alias"] for p in only["projects"]] == ["A"]
            result = await request(live, "workspace_roots")
            assert host.calls == 1 and result["projects"] == only["projects"]
            assert result["candidates"] == [{"alias": "D", "status": "previously_admitted", "path": str(d)}]
            assert cli("status") == only
            assert {"path": str(d)} not in json.loads(file.read_bytes())["folders"]
            await request(live, "pending", "inventory_conflict", work_context=previous)
            await request(live, "pending", "project_not_in_window", work_context={**previous, "inventory_generation": 3})
        async with connect_window(config, a, "live", host) as restarted:
            result = await request(restarted, "workspace_roots")
            assert host.calls == 2 and result["projects"] == only["projects"]
            inventory(file, a, a / "B", a / "C", d)
            for mode in ("auto", "force"):
                result = await request(restarted, "workspace_inventory", observe=mode)
                assert result["projects"] == only["projects"] and result["generation"] == 3
                assert result["observation"]["changes"] == [{"alias": "D", "status": "previously_admitted"}]
            refreshed = await request(restarted, "workspace_inventory", refresh=True)
            assert refreshed["projects"] == only["projects"] and cli("status") == only
            assert refreshed["candidates"][0]["status"] == "previously_admitted"
            assert cli("sync", "--confirm", cli("sync", "--dry-run")["selection_digest"])["generation"] == 4
            restored = await request(restarted, "workspace_inventory")
            context = next(row["context"] for row in restored["projects"] if row["alias"] == "D")
            assert context == {**previous, "inventory_generation": 4}
            await request(restarted, "pending", "inventory_conflict", work_context=previous)
            await request(restarted, "pending", work_context=context)

    asyncio.run(scenario())


def test_two_live_stdio_windows_restart_and_client_capabilities(profiles):
    a, b, config = profiles
    registry(profiles)
    setup(profiles, "fixed", multi=False)
    host = Roots(a)

    async def observe(client, mode="auto"):
        response = await client.call_tool("workspace_inventory", {"observe": mode})
        assert not response.isError, response.content
        return response.structuredContent

    async def scenario():
        async with (connect_window(config, a, "live", host) as live,
                    connect_window(config, a, "fixed", host) as locked):
            left, right = await asyncio.gather(observe(live), observe(locked))
            assert left["window"] == "live" and right["window"] == "fixed"
            assert left["observation"]["source"] == "roots" and right["observation"]["source"] == "inventory"
            assert host.calls == 1
            host.folders = (b, a)
            await live.send_roots_list_changed()
            # The public FastMCP API has no roots callback. Force must work regardless of delivery.
            changed = await observe(live, "force")
            assert {"status": "new_candidate", "alias": "B"} in changed["observation"]["changes"]
            assert host.calls == 2 and changed["generation"] == left["generation"]
            assert changed["projects"] == left["projects"] and not (b / ".aag").exists()
        async with connect_window(config, a, "live") as restarted:
            again = await observe(restarted)
            assert again["projects"] == left["projects"] and again["observation"]["source"] == "registry"
            assert not again["observation"]["cached"] and host.calls == 2
            result = await restarted.call_tool("pending", {"work_context": left["projects"][0]["context"]})
            assert not result.isError

    asyncio.run(scenario())
