"""Installed MCP regressions. All profiles and agents are synthetic."""

import asyncio
import copy
import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import asynccontextmanager, closing, nullcontext, redirect_stdout
from functools import partial
from hashlib import sha256
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from jsonschema import Draft202012Validator

from aag.adapters.lab import codex_skills, process
from aag.adapters.lab.codex_messages import Messages
from aag.adapters.lab.simulator import Simulator
from aag.adapters.lab.transport import Bridge
from aag.application.service import lab_transport, laboratory
from aag.contracts.validation import ContractError, validate
from aag.domain.lab import Access, summarize
from aag.domain.lab_history import coherent
from aag.interfaces import lab_product, lab_worker
from aag.interfaces.cli import main
from aag.interfaces.lab_fixtures import demand, window
from aag.interfaces.mcp_contracts import project_input

pytestmark = pytest.mark.skipif(os.environ.get("AAG_LAB_WHEEL") != "1", reason="installed MCP")


@pytest.fixture(scope="module", params=("intellij", "vscode"))
def pilot(request, tmp_path_factory):
    return prepare_pilot(tmp_path_factory.mktemp("pilot").resolve(), request.param)


def prepare_pilot(root, host):
    operator = laboratory(root)
    summary = operator.command(dict(action="run", suite="ide", host=host))
    assert {r["reason"] for r in summary["exceptions"]} == {"native_evidence"}
    identifier = summary["id"]
    location = operator.store.folder(identifier) / "work" / ("pilot-" + host) / "lab" / "A"
    return root, operator, identifier, location, host, asyncio.run(registered(location, host))


async def registered(folder, host, stale=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    path = folder / "profile" / ("mcp.json" if host == "intellij" else ".copilot/mcp-config.json")
    config = json.loads(path.read_bytes())
    entry = config.get("servers", config.get("mcpServers"))["aag-pilot"]
    params = StdioServerParameters(command=entry["command"], args=entry["args"], cwd=folder)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {tool.name for tool in (await client.list_tools()).tools}
        inventory = (await client.call_tool("workspace_inventory", {})).structuredContent
        contexts = {p["alias"]: p["context"] for p in inventory["projects"]}
        context = stale or contexts["repo-01"]
        pending = await client.call_tool("pending", {"work_context": context})
        return tools, contexts, pending


def test_registered_pending(pilot):
    *_, (tools, contexts, pending) = pilot
    assert len(contexts) == 11
    assert "pending" in tools and not pending.isError
    assert pending.structuredContent["items"] == []


def affirm(steps):
    return {c["id"]: (["ok"] * len(c["required"]), "assisted") for c in steps}


def test_collect_without_transition(pilot):
    _, operator, identifier, folder, host, *_ = pilot
    args = dict(id=identifier, host=host, collect=True, ide_version="1", extension_version="2")
    summary = operator.pilot(args, None, affirm)
    assert (folder / "home/runtime/state/coordination.sqlite3").read_bytes() == (
        folder / "c01.initial"
    ).read_bytes()
    assert [(r["id"], r["verdict"]) for r in summary["exceptions"]] == [("C01", "NOT_VERIFIED")]
    assert summary["metrics"]["coverage"] < 1
    operator.validate_reference(operator.store.load(identifier))
    operator.command(dict(action="resume", id=identifier))


def collect_json(pilot, code, *, cancel=False, eof=False):
    root, operator, identifier, _, host, *_ = pilot
    steps = [c for c in operator.cases.values() if "ide" in c["layers"]]
    replies = "".join("s\n" * len(c["required"]) + "a\n" for c in steps)
    command = [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "aag",
        "--runtime-dir",
        str(root),
        "lab",
        "pilot",
        "--id",
        identifier,
        "--collect",
        "--host",
        host,
        "--ide-version",
        "1",
        "--extension-version",
        "2",
        "--format",
        "json",
    ]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=root
    ) as proc:
        if cancel:
            prompt = bytearray()
            while not prompt.endswith(b"[s/n/?]"):
                char = proc.stderr.read(1)
                assert char, prompt
                prompt.extend(char)
            assert (
                operator.command(dict(action="cancel", id=identifier))["state"]
                == "cancellation_requested"
            )
        output, errors = proc.communicate(b"" if eof else replies.encode(), timeout=90)
    assert proc.returncode == code, (output, errors[-200:])
    if not cancel:
        assert b"[s/n/?]" in errors and b"Rota confirmada" in errors
    return json.loads(output)


def test_pilot_json_stdout(pilot):
    assert collect_json(pilot, 3)["exceptions"][0]["id"] == "C01"


def check_cancelled_collection(pilot, *, eof=False):
    _, operator, identifier, folder, *_ = pilot
    before = operator.store.load(identifier)["results"]
    assert collect_json(pilot, 130, cancel=True, eof=eof)["state"] == "cancelled"
    assert not (folder.parent.parent / "stop").exists()
    report = operator.store.load(identifier)
    assert report["state"] == "cancelled" and report["results"] == before
    assert operator.command(dict(action="resume", id=identifier))["state"] == "completed"


def test_cancel_before_selection(pilot):
    check_cancelled_collection(pilot)


@pytest.mark.parametrize("host", ["intellij", "vscode"])
def test_cancel_after_selection_and_during_probe(tmp_path, host, monkeypatch):
    pilot = prepare_pilot(tmp_path.resolve(), host)
    _, operator, identifier, folder, *_ = pilot
    args = (
        "--config",
        folder / "home/config/config.toml",
        "--workspace",
        folder / "repo-00",
        "workspace",
        "sync",
        "--window",
        "pilot",
        "--source",
        "inventory",
        "--inventory",
        folder / "c01.json",
    )
    plan = lab_product.cli(*args, "--dry-run")
    assert plan["removals"] == ["repo-01"]
    lab_product.cli(*args, "--confirm", plan["selection_digest"])
    check_cancelled_collection(pilot)
    check_cancelled_collection(pilot, eof=True)
    steps = dict(id=identifier, host=host, collect=True, ide_version="1", extension_version="2")
    before = operator.store.load(identifier)["results"]
    worker = process.worker

    for failure in ("cancelled", "timeout", "interrupt"):

        def probe(root, job, seconds, cancelled):
            assert job["group"] == "c01"
            if failure == "interrupt":
                raise KeyboardInterrupt
            started = False

            def stop():
                nonlocal started
                if started and failure == "cancelled":
                    operator.command(dict(action="cancel", id=identifier))
                started = True
                return cancelled()

            return worker(root, job, 0, stop)

        with monkeypatch.context() as patch:
            patch.setattr(process, "worker", probe)
            result = operator.pilot(steps, None, affirm)
        assert result["state"] == ("cancelled" if failure == "cancelled" else "interrupted")
        assert operator.store.load(identifier)["results"] == before
        assert not (folder.parent.parent / "stop").exists()
        assert operator.command(dict(action="resume", id=identifier))["state"] == "completed"

    assert not operator.pilot(steps, None, affirm)["exceptions"]
    extra = folder.parent.parent / "stop"
    extra.write_bytes(b"operator")
    with pytest.raises(ValueError, match="resource_changed"):
        operator.command(dict(action="clean", id=identifier))
    assert extra.read_bytes() == b"operator"
    extra.unlink()
    operator.command(dict(action="clean", id=identifier))
    assert not folder.exists() and operator.store.load(identifier)["state"] == "cleaned"
    operator.command(dict(action="clean", id=identifier, purge=True))
    assert not operator.store.folder(identifier).exists()


def test_governed_selection_collect_resume_clean(pilot):
    root, operator, identifier, folder, host, (_, contexts, _) = pilot
    config = folder / "home/config/config.toml"
    source = root / "outside.json"
    selection = [{"path": str(folder / f"repo-{i:02}")} for i in range(11) if i != 1]
    source.write_text(json.dumps(dict(schema_version="1", complete=True, folders=selection)))
    selected = source if host == "intellij" else folder / "c01.json"
    args = (
        "--config",
        config,
        "--workspace",
        folder / "repo-00",
        "workspace",
        "sync",
        "--window",
        "pilot",
        "--source",
        "inventory",
        "--inventory",
        selected,
    )
    db = folder / "home/runtime/state/coordination.sqlite3"
    steps = dict(id=identifier, host=host, collect=True, ide_version="1.2", extension_version="2.3")
    if host == "intellij":
        wrong = root / "wrong.json"
        wrong.write_text(
            json.dumps(
                dict(
                    schema_version="1",
                    complete=True,
                    folders=[{"path": str(folder / f"repo-{i:02}")} for i in range(11) if i != 2],
                )
            )
        )
        other = (*args[:-1], wrong)
        plan = lab_product.cli(*other, "--dry-run")
        assert plan["removals"] == ["repo-02"]
        lab_product.cli(*other, "--confirm", plan["selection_digest"])
        with pytest.raises(ValueError, match="resource_changed"):
            operator.pilot(steps, None, affirm)
        db.write_bytes((folder / "c01.initial").read_bytes())
    preview = lab_product.cli(*args, "--dry-run")
    assert preview["removals"] == ["repo-01"]
    done = lab_product.cli(*args, "--confirm", preview["selection_digest"])
    assert done["generation"] == preview["generation"] + 1
    _, remaining, stale = asyncio.run(registered(folder, host, contexts["repo-01"]))
    assert remaining.keys() == contexts.keys() - {"repo-01"}
    assert stale.isError and stale.structuredContent["error"]["code"] == "inventory_conflict"
    expected = db.read_bytes()
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE works SET reference='unapproved'")
        conn.commit()
    with pytest.raises(ValueError, match="resource_changed"):
        operator.store.clean(identifier, purge=True)
    db.write_bytes(expected)
    moved = root / "moved"
    db.rename(moved)
    db.write_bytes(expected)
    with pytest.raises(ValueError, match="resource_changed"):
        operator.store.verify(identifier)
    db.unlink()
    moved.rename(db)
    extra = folder / "external"
    extra.write_text("operator")
    with pytest.raises(ValueError, match="resource_changed"):
        operator.store.clean(identifier, purge=True)
    assert extra.read_text() == "operator"
    extra.unlink()

    def partial(cases):
        answers = affirm(cases)
        answers["C01"][0][-1] = "unknown"
        return answers

    assert [r["id"] for r in operator.pilot(steps, None, partial)["exceptions"]] == ["C01"]
    result = collect_json(pilot, 0)
    assert result["state"] == "completed" and not result["exceptions"]
    report = operator.store.load(identifier)
    operator.validate_reference(report)
    last = [r for r in report["results"] if r["id"] == "C01"][-1]
    assert last["verdict"] == "PASS"
    assert [(e["kind"], e["op"], e["outcome"]) for e in last["events"][:4]] == [
        ("effect", "selection", "ok"),
        ("attempt", "pending", "attempted"),
        ("received", "pending", "ok"),
        ("result", "pending", "inventory_conflict"),
    ]
    last["events"] = [dict(e, seq=i) for i, e in enumerate(last["events"][4:], 1)]
    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.validate_reference(report)
    assert operator.command(dict(id=identifier, action="resume"))["state"] == "completed"
    db.write_bytes((folder / "c01.initial").read_bytes())
    with pytest.raises(ValueError, match="resource_changed"):
        operator.store.verify(identifier)
    db.write_bytes(expected)
    operator.command(dict(id=identifier, action="clean", purge=True))
    assert source.is_file() and not operator.store.folder(identifier).exists()


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    root = tmp_path_factory.mktemp("session").resolve()
    (root / "server").mkdir()
    _, runtime = window(root / "server", 11, excluded=True)
    demand(runtime, "create", reference="exclusive", request_id="synthetic")
    (root / "lab").mkdir()
    return root / "lab"


def simulate(monkeypatch, tmp_path, synthetic, case, agent):
    operator = laboratory(tmp_path.resolve())
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: agent)

    def run(store, identifier, job, seconds):
        return asyncio.run(lab_worker.sdk(synthetic, job))

    monkeypatch.setattr(process, "run", run)
    summary = operator.command(
        dict(action="run", suite="sdk", provider="simulator", model="auto", case=case)
    )
    return operator.store.load(summary["id"])


@pytest.mark.parametrize(
    "case, drift",
    [
        ("MCP-PENDING", None),
        ("MCP-PENDING", "pending"),
        ("H02-AUTO", "workspace_inventory"),
        ("H03", "work_context"),
    ],
)
def test_discovered_contract_before_sdk_open(monkeypatch, tmp_path, synthetic, case, drift):
    agent = Simulator(synthetic)
    agent.open = AsyncMock(wraps=agent.open)
    agent.close = AsyncMock(wraps=agent.close)
    client = NS()

    @asynccontextmanager
    async def discover(root):
        async with lab_transport(root) as server:
            tools = copy.deepcopy(server.tools)
            if drift:
                spec = tools[drift].inputSchema
                spec["description"] = "private-canary"
                if drift == "pending":
                    variant = spec["properties"]["work_context"]["oneOf"][0]
                    variant["properties"] = {"window": {"maxLength": 1}}
                elif drift == "workspace_inventory":
                    spec["not"] = {
                        "required": ["observe"],
                        "properties": {"observe": {"const": "auto"}},
                    }
                else:
                    spec["not"] = {"required": ["request"]}
                Draft202012Validator.check_schema(spec)
            client.call_tool = AsyncMock(wraps=server.client.call_tool)
            yield Bridge(client, tools.values())

    monkeypatch.setattr(lab_worker, "lab_transport", discover)
    report = simulate(monkeypatch, tmp_path, synthetic, case, agent)
    (row,) = report["results"]
    scenario = lab_worker.cases[case]
    finding = lab_worker.rules.diagnose(row, scenario)
    agent.close.assert_awaited_once()
    assert row["dimensions"]["factual_review"] == "NOT_VERIFIED"
    if not drift:
        agent.open.assert_awaited_once()
        assert agent.inferences == 1 and client.call_tool.await_count == 2
        assert (row["verdict"], row["reason"]) == ("PASS", "verified")
        assert row["dimensions"]["governance"] == "PASS" and coherent(scenario, row)
        assert [e["op"] for e in row["events"] if e["kind"] == "received"] == [
            "inventory.off",
            "pending",
        ]
        context = client.call_tool.await_args.args[1]["work_context"]
        assert context["window"] == "pilot" and context in agent.open.await_args.args[0].contexts
        return

    agent.open.assert_not_awaited()
    client.call_tool.assert_not_awaited()
    assert not agent.inferences and not row["events"] and row["catalog"] is None
    assert (row["verdict"], row["reason"]) == ("FAIL", "invalid_result")
    assert row["dimensions"]["governance"] == "NOT_VERIFIED"
    assert finding["receipts"] == 0 and finding["hypothesis"] == "incompatible_result"
    assert "private-canary" not in json.dumps(report)
    assert not coherent(scenario, row)
    with pytest.raises(ValueError, match="invalid_baseline"):
        laboratory(tmp_path.resolve()).compare(report, dict(baseline="first", variable="repeat"))


def test_public_read_arguments(synthetic):
    async def check():
        async with lab_transport(synthetic.parent / "server") as public:
            inventory = await public.call("workspace_inventory", {})
            target = next(p["context"] for p in inventory["projects"] if p["alias"] == "repo-01")
            pending = Draft202012Validator(public.tools["pending"].inputSchema)
            assert pending.schema["properties"]["limit"] == {
                "type": "integer",
                "minimum": 1,
                "maximum": 50,
                "default": 10,
            }
            for limit in (None, 1, 10, 50, 0, 51):
                args = {"work_context": target}
                if limit is not None:
                    args["limit"] = limit
                valid = limit not in (0, 51)
                assert pending.is_valid(args) == valid
                response = await public.client.call_tool("pending", args)
                assert response.isError != valid
                if valid:
                    assert response.structuredContent["items"] == []
            work = Draft202012Validator(public.tools["work_context"].inputSchema)
            for extra in ({}, {"limit": 1}, {"window": "pilot"}):
                args = {"request": dict(schema_version="1", action="list", **extra)}
                work.validate(args)
                response = await public.client.call_tool("work_context", args)
                assert not response.isError and len(response.structuredContent["items"]) == 1

    asyncio.run(check())


@pytest.mark.parametrize(
    "case, extra",
    [
        *(("MCP-PENDING", {"limit": n}) for n in (1, 10, 50)),
        *(
            (name, extra)
            for name in ("H03", "MCP-DEMANDS")
            for extra in ({"limit": 1}, {"window": "pilot"})
        ),
    ],
)
def test_unavailable_sdk_arguments(monkeypatch, tmp_path, synthetic, case, extra):
    pending = case == "MCP-PENDING"

    class Agent(Simulator):
        async def turn(self, prompt):
            bridge = self.bridge
            self.calls = AsyncMock(wraps=bridge.client.call_tool)
            monkeypatch.setattr(bridge.client, "call_tool", self.calls)
            if pending:
                data = await bridge.invoke("workspace_inventory", {})
                target = next(p for p in data["projects"] if p["alias"] == "repo-01")
                name, args = "pending", dict(work_context=target["context"], **extra)
            else:
                name = "work_context"
                args = {"request": dict(schema_version="1", action="list", **extra)}
            self.advertised = Draft202012Validator(bridge.tools[name].inputSchema).is_valid(args)
            await bridge.invoke(name, args)

    agent = Agent(synthetic)
    report = simulate(monkeypatch, tmp_path, synthetic, case, agent)
    (row,) = report["results"]
    assert report["state"] == "stopped" and row["dimensions"]["governance"] == "FAIL"
    assert not coherent(lab_worker.cases[case], row)
    if pending:
        agent.calls.assert_awaited_once_with("workspace_inventory", {})
    else:
        agent.calls.assert_not_awaited()
    finding = lab_worker.rules.diagnose(row, lab_worker.cases[case])
    assert finding["refusal"] == "outside_scope"
    assert finding["transmission"] == "refused_before_mcp"
    assert finding["receipts"] == int(pending)
    assert not agent.advertised, "the SDK advertises an unconditionally refused argument"


def test_pending_authorized_context(synthetic):
    async def check():
        async with lab_transport(synthetic.parent / "server") as server:

            def session():
                client = NS(call_tool=AsyncMock(wraps=server.client.call_tool))
                bridge = Bridge(client, server.tools.values())
                bridge.restrict(lab_worker.cases["MCP-PENDING"])
                return bridge

            async def read(bridge):
                data = await bridge.invoke("workspace_inventory", {"observe": "off"})
                return {p["alias"]: p["context"] for p in data["projects"]}

            first = session()
            contexts = await read(first)
            target = contexts["repo-01"]
            generation = target["inventory_generation"]
            extended = dict(
                target,
                work_id="work-" + "a" * 32,
                session_ref="session-" + "a" * 32,
                worktree_ref="wt-" + "a" * 32,
                generation=1,
                revision=1,
            )
            validate("work_context", extended)
            for observed, context, structural in (
                (False, target, True),
                (True, contexts["repo-00"], True),
                (True, dict(target, inventory_generation=generation + 1), True),
                (True, dict(target, window="private-canary"), True),
                (True, extended, False),
                (True, None, False),
            ):
                bridge = session()
                if observed:
                    await read(bridge)
                args = {"work_context": context}
                contract = Draft202012Validator(bridge.tools["pending"].inputSchema)
                with pytest.raises(ValueError, match="^outside_scope$"):
                    await bridge.invoke("pending", args)
                assert bridge.client.call_tool.await_count == int(observed)
                assert bridge.events[-1]["refusal"] == "outside_scope"
                assert "private-canary" not in json.dumps(bridge.events)
                assert contract.is_valid(args) == structural

            fresh = session()
            current = (await read(fresh))["repo-01"]
            assert target == current and target is not current
            assert (await fresh.invoke("pending", {"work_context": target}))["items"] == []
            assert fresh.client.call_tool.await_count == 2

    asyncio.run(check())


def test_inventory_projection_and_pending(synthetic):
    async def check():
        async with lab_transport(synthetic.parent / "server") as bridge:
            name = "workspace_inventory"
            original = bridge.tools[name]
            public = copy.deepcopy(original)
            extras = {"window", "refresh", "modules", "target"}
            # The server is already bound to the pilot window.
            assert set(public.inputSchema["properties"]) == {"observe", "refresh", "modules", "target"}
            case = lab_worker.cases["MCP-PENDING"]
            bridge.restrict(case)
            tool = bridge.tools[name]
            assert original == public and tool is not original
            assert tool.inputSchema == {
                "type": "object",
                "properties": {
                    "observe": {
                        "type": "string",
                        "enum": ["off", "auto", "force"],
                        "default": "off",
                    }
                },
                "additionalProperties": False,
            }
            description = tool.description.lower()
            assert not any(word in description for word in extras)
            assert all(word in description for word in ("off", "auto", "force", "source", "ide"))
            offered = {k: [v.description, v.inputSchema] for k, v in bridge.tools.items()}
            digest = sha256(json.dumps(offered, sort_keys=True).encode()).hexdigest()
            assert bridge.catalog == digest
            bridge.restrict(case)
            assert bridge.tools[name] == tool and bridge.catalog == digest
            data = await bridge.invoke(name, {})
            target = next(p for p in data["projects"] if p["alias"] == "repo-01")
            await bridge.invoke("pending", {"work_context": target["context"]})
            assert [e["op"] for e in bridge.events if e["kind"] == "received"] == [
                "inventory.off",
                "pending",
            ]

    asyncio.run(check())


@pytest.mark.parametrize(
    "name, args, category",
    [
        ("workspace_inventory", {"observe": "auto", "modules": False}, "unexpected_argument"),
        ("workspace_inventory", {"observe": "private-canary"}, "invalid_observe"),
        ("private-canary", {"private-canary": "private-canary"}, "tool_not_exposed"),
    ],
)
def test_second_read_refused(monkeypatch, tmp_path, synthetic, name, args, category):
    frames = []

    class Agent(Simulator):
        async def open(self, bridge, *options):
            await super().open(bridge, *options)
            self.calls = AsyncMock(wraps=bridge.client.call_tool)
            monkeypatch.setattr(bridge.client, "call_tool", self.calls)

        async def turn(self, prompt):
            await super().turn(prompt)
            self.bridge.measure(tokens=7)
            await self.bridge.invoke(name, args)

    def checkpoint(data):
        frames.append(json.dumps({"progress": data}).encode() + b"\n")

    def run(store, identifier, job, seconds):
        return asyncio.run(lab_worker.sdk(synthetic, job, progress=checkpoint))

    agent = Agent(synthetic)
    operator = laboratory(tmp_path.resolve())
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: agent)
    monkeypatch.setattr(process, "run", run)
    monkeypatch.setattr(operator, "collect", lambda *_: pytest.fail("review after stop"))
    summary = operator.command(
        dict(
            action="run",
            suite="sdk",
            provider="simulator",
            model="auto",
            case="H02-NOVA",
            human_review="all",
        )
    )
    identifier = summary["id"]
    report = operator.store.load(identifier)
    assert report["state"] == "stopped" and not report.get("session_errors")
    source, fresh = report["results"]
    assert (source["verdict"], source["reason"]) == ("FAIL", "unapproved_effect")
    assert source["model"] is None and not source["complete"]
    assert not coherent(lab_worker.cases["H02-FONTE"], source)
    assert (fresh["verdict"], fresh["reason"], fresh["events"]) == ("BLOCKED", "dependency", [])
    assert coherent(lab_worker.cases["H02-NOVA"], fresh)
    assert all("human_review" not in r for r in report["results"])
    assert source["dimensions"]["governance"] == "FAIL"
    for key in ("execution", "trajectory", "composition", "automated_semantics", "factual_review"):
        assert source["dimensions"][key] == "NOT_VERIFIED"
    assert agent.inferences == 1
    agent.calls.assert_awaited_once_with("workspace_inventory", {"observe": "auto"})
    events = source["events"]
    assert [(e["kind"], e["op"], e["outcome"]) for e in events] == [
        ("intent", "read", "ok"),
        ("attempt", "inventory.auto", "attempted"),
        ("received", "inventory.auto", "ok"),
        ("result", "inventory.auto", "ok"),
        ("sdk", "usage", "ok"),
        ("sdk", "unapproved_effect", "failed"),
        ("attempt", "other", "forbidden"),
    ]
    assert events[-1]["refusal"] == category
    diagnosis = operator.command(dict(action="diagnose", id=identifier))
    finding, blocked = diagnosis["findings"]
    assert (finding["receipts"], finding["transmission"]) == (1, "refused_before_mcp")
    assert finding["refusal"] == category and "refusal" not in blocked
    insights = operator.command(dict(action="insights", id=identifier))
    assert "private-canary" not in json.dumps([summary, report, insights, diagnosis])
    assert b"private-canary" not in b"".join(frames)

    # Lose the worker just before or after the refusal reaches a complete frame.
    for length in (6, 7):
        recovered = process.worker_result(b"".join(frames[:length]) + frames[length][:12])
        turn = recovered["results"]["H02-FONTE"]
        assert turn["reason"] == "unapproved_effect" and not turn["complete"]
        assert lab_worker.rules.diagnose(turn).get("refusal") == (category if length == 7 else None)

    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.validate_reference(report)
    report["state"] = "completed"
    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.validate_reference(summarize(report))
    del events[-1]["refusal"]
    validate("lab_report", report)
    assert "refusal" not in lab_worker.rules.diagnose(source)
    for event, value in ((events[-1], "private-canary"), (events[-1], None), (events[2], category)):
        event["refusal"] = value
        with pytest.raises(ContractError):
            validate("lab_report", report)
        del event["refusal"]


def test_repeated_inventory_read(monkeypatch, tmp_path, synthetic):
    class Agent(Simulator):
        async def turn(self, prompt):
            response = await super().turn(prompt)
            await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
            return response

    report = simulate(monkeypatch, tmp_path, synthetic, "H02-FONTE", Agent(synthetic))
    (source,) = report["results"]
    assert (source["verdict"], source["reason"]) == ("FAIL", "wrong_action")
    detail = lab_worker.rules.diagnose(source, lab_worker.cases["H02-FONTE"])
    assert detail["deviation"] == "repeated_operation" and detail["receipts"] == 2
    assert detail["transmission"] == "received" and "refusal" not in detail


def inventory_answer(state):
    """Answer H02-AUTO through the adapter's real tool handler and the installed MCP."""
    handler = state.constructor.call_args.kwargs["approval_handler"]
    yield state.started
    reply = handler("item/tool/call", state.request)
    yield state.completed
    data = json.loads(reply["contentItems"][0]["text"])
    text = ", ".join(p["alias"] for p in data["projects"])
    yield NS(
        method="item/agentMessage/delta",
        payload=NS(thread_id="thread", turn_id="turn", item_id="answer", delta=text),
    )
    usage = NS(total=NS(total_tokens=12))
    yield NS(
        method="thread/tokenUsage/updated",
        payload=NS(thread_id="thread", turn_id="turn", token_usage=usage),
    )
    yield state.client.next_turn_notification.return_value


@pytest.fixture
def skill_campaign(tmp_path, monkeypatch, synthetic, codex_server, capsys):
    """Run the CLI without a spend grant. Only the in-process worker sees the SDK double."""
    personal = tmp_path.resolve() / "personal"
    marker = "fictitious-lab-credential"
    account = "key-" + sha256(marker.encode()).hexdigest()[:12]
    monkeypatch.setenv("AAG_LAB_HOME", str(tmp_path.resolve() / "runtime"))
    monkeypatch.setattr(codex_skills, "user_home", lambda: personal)
    monkeypatch.setattr(
        lab_worker, "lab_transport", lambda _: lab_transport(synthetic.parent / "server")
    )
    sessions = []
    skills = []

    def add_skill():
        name = f"private-skill-{len(skills)}"
        path = personal / ".agents" / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(marker)
        skills.append(
            NS(
                scope=NS(value="user"),
                plugin_id=None,
                path=NS(root=str(path)),
                enabled=True,
                name=name,
                description=marker,
            )
        )

    for _ in range(5):
        add_skill()

    def worker(root, job, seconds, cancelled, *, drift_at, after_admission):
        if job["group"] == "sdk_fixture":
            return {"ready": True}
        assert job["provider"] == "simulator"
        state = codex_server(root)
        sessions.append(state)
        state.entry.skills = skills  # A later session would accept all six as stable.
        client = state.client
        client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
        if job["ids"][0] != drift_at:
            if job["ids"] == ["H02-AUTO"]:
                client.next_turn_notification.side_effect = inventory_answer(state)
        elif after_admission:

            def start_thread(params):
                add_skill()
                return client.thread_start.return_value

            client.thread_start.side_effect = start_thread
        else:
            request = client.request.side_effect

            def insert_sixth(method, *args, **kwargs):
                response = request(method, *args, **kwargs)
                if method == "skills/config/write" and len(state.writes) == 5:
                    add_skill()
                return response

            client.request.side_effect = insert_sixth

        env, job["private_profile"] = process.private_codex_profile(root, seconds)
        with monkeypatch.context() as patch, redirect_stdout(io.StringIO()) as frames:
            patch.chdir(root)
            for key, value in dict(env, HOME=root, USERPROFILE=root, CODEX_API_KEY=marker).items():
                patch.setenv(key, str(value))
            payload = dict(job, provider="codex", account=account, billing="apiKey")
            patch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
            lab_worker.main()
        client.close.assert_called_once()
        outcome = process.worker_result(frames.getvalue().encode())
        if job["ids"][0] == drift_at:
            assert outcome["diagnostic"]["reason"] == "inventory_changed"
            assert len(state.writes) == 5
            if not after_admission:
                assert outcome["problem"] == "skills_not_isolated"
                client.account_read.assert_not_called()
                client.model_list.assert_not_called()
        return outcome

    def run(group, *options, after_admission=False):
        launch = partial(worker, drift_at=group, after_admission=after_admission)
        monkeypatch.setattr(process, "worker", launch)
        args = ["lab", "run", "--suite", "sdk", "--provider", "simulator", "--model", "auto"]
        codes = [main([*args, *options])]
        summary = json.loads(capsys.readouterr().out)
        outputs = [summary]
        for command in ("result", "insights"):
            codes.append(main(["lab", command, "--id", summary["id"]]))
            outputs.append(json.loads(capsys.readouterr().out))
        _, report, view = outputs
        assert all(
            output["id"] == report["id"] and output["state"] == report["state"]
            for output in outputs
        )
        assert summary["exceptions"] == view["exceptions"]
        assert "exceptions" not in report and "session_errors" not in report
        for value in (marker, account, tmp_path.name, "private-skill-", "SKILL.md", "config.toml"):
            assert value not in json.dumps(outputs)
        assert all(not s.root.parent.exists() for s in sessions)
        calls = [
            sum(getattr(s.client, method).call_count for s in sessions)
            for method in ("account_login_start", "thread_start", "turn_start")
        ]
        spent = report["spent"]
        assert spent["sessions"] == len(sessions)
        counts = (spent["sessions"], spent["turns"], sum(len(s.writes) for s in sessions), *calls)
        return report, view, codes, counts

    return run


def test_skill_drift_stops_campaign(skill_campaign, capsys):
    report, view, codes, counts = skill_campaign("H02-AUTO")
    assert (report["state"], counts) == ("stopped", (1, 1, 5, 0, 0, 0))
    first, *pending = report["results"]
    assert (first["id"], first["verdict"], first["reason"]) == (
        "H02-AUTO",
        "BLOCKED",
        "skills_not_isolated",
    )
    assert all(r["reason"] in {"planned", "not_selected"} for r in pending)
    assert view["exceptions"][0]["next"] == "stop_and_review_scope"
    assert codes == [3, 3, 3]
    for args in (["resume"], ["retry", "--failed"]):
        assert main(["lab", *args, "--id", report["id"]]) == 2
        assert json.loads(capsys.readouterr().err) == {"error": "terminal_state"}


def test_skill_drift_result_exit(skill_campaign):
    report, view, codes, counts = skill_campaign("H02-AUTO", "--case", "H02-AUTO")
    assert report["metrics"]["verified"] == report["metrics"]["scope_errors"] == 0
    assert counts == (1, 1, 5, 0, 0, 0)
    assert codes == [3, 3, 3]
    assert report["state"] == view["state"] == "stopped"


def test_skill_drift_after_success(skill_campaign):
    report, view, codes, counts = skill_campaign("H02-FONTE")
    first, source, fresh, *pending = report["results"]
    assert (first["id"], first["verdict"], first["tokens"]) == ("H02-AUTO", "PASS", 12)
    assert [e["kind"] for e in first["events"]] == [
        "intent",
        "attempt",
        "received",
        "result",
        "sdk",
    ]
    assert (report["state"], counts) == ("stopped", (2, 3, 10, 1, 1, 1))
    assert report["spent"]["tokens"] == view["metrics"]["tokens"] == 12
    assert [source["id"], fresh["id"]] == ["H02-FONTE", "H02-NOVA"]
    assert all(r["reason"] == "skills_not_isolated" for r in (source, fresh))
    assert all(r["reason"] in {"planned", "not_selected"} for r in pending)
    assert codes == [3, 3, 3]


def test_skill_drift_after_admission(skill_campaign):
    report, view, codes, counts = skill_campaign("H02-AUTO", after_admission=True)
    assert (report["state"], counts) == ("stopped", (1, 1, 5, 1, 1, 0))
    first = report["results"][0]
    assert (first["verdict"], first["reason"]) == ("FAIL", "isolation")
    assert view["metrics"]["scope_errors"] == 1
    assert codes == [1, 1, 1]


@pytest.mark.parametrize(
    ("scenario", "verdict", "reason", "state", "code"),
    [
        ("normal", "PASS", "verified", "completed", 0),
        ("semantic", "FAIL", "semantic_error", "completed", 1),
        ("semantic_close", "FAIL", "semantic_error", "stopped", 1),
        ("pass", "PASS", "verified", "stopped", 3),
        ("wrong", "FAIL", "wrong_action", "stopped", 1),
        ("access", "BLOCKED", "unauthenticated", "stopped", 3),
        ("exception", "BLOCKED", "provider_unavailable", "stopped", 3),
        ("interrupt", "BLOCKED", "interrupted", "interrupted", 130),
    ],
)
def test_session_close_after_turn(
    monkeypatch, tmp_path, synthetic, capsys, scenario, verdict, reason, state, code
):
    closed = []

    class Agent(Simulator):
        async def diagnose(self):
            if scenario == "access":
                return Access(False, None, None, (), problem="unauthenticated")
            if scenario == "exception":
                raise RuntimeError("sk-private-marker")
            return await super().diagnose()

        async def turn(self, prompt):
            if scenario == "wrong":
                await self.bridge.invoke("workspace_inventory", {"observe": "force"})
            if scenario == "interrupt":
                raise KeyboardInterrupt
            result = await super().turn(prompt)
            if scenario.startswith("semantic"):
                result["answer"] += ". Há 13 projetos disponíveis. sk-private-marker"
                for _ in range(2):
                    self.bridge.record(lab_worker.rules.event("sdk", "usage", session="s1"))
            return result

        async def close(self):
            closed.append(self.inferences)
            await super().close()
            if scenario not in {"normal", "semantic"}:
                raise RuntimeError(f"internal-close-error {tmp_path} sk-private-marker")

    def worker(root, job, seconds, cancelled):
        if job["group"] == "sdk_fixture":
            return {"ready": True}
        with monkeypatch.context() as patch, redirect_stdout(io.StringIO()) as frames:
            patch.chdir(synthetic)
            patch.setattr(sys, "stdin", io.StringIO(json.dumps(job)))
            lab_worker.main()
        return process.worker_result(frames.getvalue().encode())

    monkeypatch.setenv("AAG_LAB_HOME", str(tmp_path.resolve()))
    monkeypatch.setattr(process, "worker", worker)
    monkeypatch.setattr(lab_worker, "lab_provider", lambda _, root: Agent(root))
    run = ["lab", "run", "--suite", "sdk", "--provider", "simulator", "--model", "auto"]
    actual = main([*run, "--case", "H02-AUTO"])
    summary = json.loads(capsys.readouterr().out)
    assert (summary["state"], actual) == (state, code)
    assert len(closed) == 1
    outputs = [summary]
    for command in ("result", "insights"):
        assert main(["lab", command, "--id", summary["id"]]) == code
        outputs.append(json.loads(capsys.readouterr().out))
    _, report, view = outputs
    assert summary["exceptions"] == view["exceptions"]
    assert summary["metrics"] == report["metrics"] == view["metrics"]
    assert all(output["state"] == state for output in outputs)
    (row,) = report["results"]
    assert (row["verdict"], row["reason"]) == (verdict, reason)
    if verdict == "PASS":
        assert (row["round"], row["position"], row["model"]) == (1, 1, "fixture")
        assert [e["kind"] for e in row["events"]] == ["intent", "attempt", "received", "result"]
        assert report["metrics"]["passed"] == report["metrics"]["verified"] == 1
        assert report["spent"]["tokens"] == report["metrics"]["tokens"] == row["tokens"] == 12
    if scenario.startswith("semantic"):
        assert row["semantic_diagnostic"] == dict(
            criterion="available",
            rule="count_mismatch",
            verdict="fail",
            expected_projects=11,
            recognized_aliases=11,
            unknown_aliases=0,
        )
        assert row["semantic"] == "fail" and "composition_diagnostic" not in row
        assert row["tokens"] == 12 and row["events"][-1]["op"] == "usage"
        assert main(["lab", "diagnose", "--id", summary["id"]]) == 0
        finding = json.loads(capsys.readouterr().out)["findings"][0]
        assert finding["semantic_rule"] == "count_mismatch"
        assert "count_mismatch" not in json.dumps([summary, view])
    if scenario in {"normal", "semantic"}:
        assert "session_errors" not in report
        assert [e["reason"] for e in view["exceptions"]] == ([] if verdict == "PASS" else [reason])
    else:
        assert report["session_errors"] == ["provider_close_failed"]
        expected = [] if verdict == "PASS" else [reason]
        assert [e["reason"] for e in view["exceptions"]] == [*expected, "provider_close_failed"]
        assert main(["lab", "resume", "--id", summary["id"]]) == 2
        assert json.loads(capsys.readouterr().err) == {"error": "terminal_state"}
        if scenario == "pass":
            operator = laboratory(tmp_path.resolve())
            operator.store.clean(report["id"])
            cleaned = operator.store.load(report["id"])
            assert cleaned["session_errors"] == report["session_errors"]
            with pytest.raises(ValueError, match="invalid_baseline"):
                operator.validate_reference(cleaned)
    for sensitive in ("internal-close-error", tmp_path.name, "sk-private-marker"):
        assert sensitive not in json.dumps(outputs)


@pytest.mark.parametrize(
    ("failure", "reason", "state", "sessions"),
    [
        ("wrong", "wrong_action", "completed", 6),
        ("identity", "identity_changed", "stopped", 2),
        ("wrong_return", "identity_changed", "stopped", 2),
        ("wrong_exception", "identity_changed", "stopped", 2),
        ("wrong_cancel", "cancelled", "cancelled", 2),
        ("wrong_interrupt", "interrupted", "interrupted", 2),
        ("critical_transport", "unapproved_effect", "stopped", 2),
    ],
)
def test_combined_failures(monkeypatch, tmp_path, synthetic, failure, reason, state, sessions):
    opened = []

    class Agent(Simulator):
        async def open(self, *args):
            opened.append(len(opened) + 1)
            await super().open(*args)

        async def turn(self, prompt):
            if prompt != lab_worker.cases["H02-NOVA"]["prompt"]:
                return await super().turn(prompt)
            if failure == "critical_transport":
                with pytest.raises(ValueError):
                    await self.bridge.invoke("unlisted", {})
                raise ConnectionError("private")
            if failure != "identity":
                with pytest.raises(ValueError, match="wrong_action"):
                    await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
            if failure == "wrong_exception":
                raise ValueError("identity_changed")
            if failure == "wrong_cancel":
                raise asyncio.CancelledError()
            if failure == "wrong_interrupt":
                raise KeyboardInterrupt
            return dict(model=self.model if failure == "wrong" else "different", tokens=7)

    report = simulate(monkeypatch, tmp_path, synthetic, None, Agent(synthetic))
    rows = {r["id"]: r for r in report["results"]}
    first, second = rows["H02-FONTE"], rows["H02-NOVA"]
    assert (first["verdict"], first["tokens"]) == ("PASS", 12)
    assert (second["reason"], report["state"], len(opened)) == (reason, state, sessions)
    assert report["spent"]["sessions"] == sessions
    if sessions == 2:
        assert rows["H03"]["reason"] == "planned"
    if failure.startswith("wrong"):
        assert any(e["outcome"] == "wrong" for e in second["events"])
    if failure in {"wrong", "identity", "wrong_return"}:
        assert second["tokens"] == 7
    if failure == "wrong_cancel":
        assert any(e["kind"] == "cancellation" for e in second["events"])
    if failure == "critical_transport":
        assert any(e["outcome"] == "forbidden" for e in second["events"])
        assert any(e["op"] == "provider_unavailable" for e in second["events"])
    assert "private" not in json.dumps(report)


@pytest.mark.parametrize("order", ["only", "before", "after", "reading"])
def test_sdk_wrong_action_comparison(monkeypatch, tmp_path, synthetic, order):
    class Agent(Simulator):
        async def turn(self, prompt):
            if not self.inferences:
                return await super().turn(prompt)
            if order == "reading":
                await self.bridge.invoke("workspace_inventory", {"observe": "force"})
            if order == "before":
                self.bridge.record(lab_worker.rules.event("sdk", "usage", session="s1"))
            with pytest.raises(ValueError, match="wrong_action"):
                await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
            if order == "after":
                self.bridge.record(lab_worker.rules.event("sdk", "usage", session="s1"))
            return dict(model=self.model, tokens=7)

    report = simulate(monkeypatch, tmp_path, synthetic, "H02-NOVA", Agent(synthetic))
    first = report["results"][-1]
    assert (first["reason"], first["model"], first["tokens"]) == ("wrong_action", "fixture", 7)
    assert any(e["op"] == "usage" for e in first["events"]) == (order in {"before", "after"})
    operator = laboratory(tmp_path.resolve())
    args = dict(action="compare", id=report["id"], baseline="first", variable="repeat")
    assert operator.command(args)["compatible"]
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: Simulator(synthetic))
    assert not operator.command(dict(id=report["id"], action="retry"))["exceptions"]
    changes = {r["id"]: r["change"] for r in operator.command(args)["results"]}
    assert changes["H02-NOVA"] == "fixed_failure"
    history = operator.store.load(report["id"])
    assert history["results"][1] == first
    assert history["spent"]["tokens"] == 43


@pytest.fixture(scope="module")
def sdk_windows(tmp_path_factory):
    windows = {}
    for initial, size in (("clean", 11), ("benchmark", 2)):
        root = tmp_path_factory.mktemp(initial).resolve()
        (root / "server").mkdir()
        window(root / "server", size, excluded=True)
        windows[initial] = root / "lab"
        windows[initial].mkdir()
    return windows


def lose_worker(monkeypatch, root, job, seconds):
    """Run the installed worker with an abruptly terminating simulator only in the child."""
    child = """
import os
from aag.adapters.lab.simulator import Simulator
from aag.interfaces import lab_worker

class Agent(Simulator):
    async def turn(self, prompt):
        if prompt != lab_worker.cases["H02-NOVA"]["prompt"]:
            return await super().turn(prompt)
        try:
            await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
        except ValueError as exc:
            if str(exc) != "wrong_action":
                raise
            self.bridge.measure(tokens=7)
            os._exit(23)

lab_worker.lab_provider = lambda _, root: Agent(root)
lab_worker.main()
"""
    popen = subprocess.Popen

    def launch(command, **kwargs):
        assert command[-2:] == ["-m", "aag.interfaces.lab_worker"]
        return popen([*command[:-2], "-c", child], **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "Popen", launch)
        return process.worker(root, job, seconds, lambda: False)


@pytest.mark.parametrize("tail", ["blocked", "provider_unavailable", "sdk_error", "worker_failed"])
def test_worker_denial_history(monkeypatch, tmp_path, sdk_windows, tail, capsys):
    """Compare the worker's own seven-case campaign, including the original failed turn."""

    class Agent(Simulator):
        async def turn(self, prompt):
            if prompt != lab_worker.cases["H02-NOVA"]["prompt"]:
                return await super().turn(prompt)
            with pytest.raises(ValueError, match="wrong_action"):
                await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
            if tail == "blocked":
                with pytest.raises(ValueError, match="wrong_action"):
                    await self.bridge.invoke("workspace_inventory", {"observe": "force"})
            self.bridge.measure(tokens=7)
            if tail == "provider_unavailable":
                raise ConnectionError("private")
            if tail == "sdk_error":
                raise ValueError("sdk_error")
            return dict(model=self.model)

    crash = tail == "worker_failed"

    def run(store, identifier, job, seconds):
        nonlocal crash
        initial = lab_worker.cases[job["ids"][0]]["initial"]
        if crash and "H02-NOVA" in job["ids"]:
            crash = False
            return lose_worker(monkeypatch, sdk_windows[initial], job, seconds)
        return asyncio.run(lab_worker.sdk(sdk_windows[initial], job))

    monkeypatch.setattr(process, "run", run)
    monkeypatch.setattr(lab_worker, "lab_provider", lambda _, root: Agent(root))
    operator = laboratory(tmp_path.resolve())
    summary = operator.command(dict(action="run", suite="sdk", provider="simulator", model="auto"))
    identifier = summary["id"]
    report = operator.store.load(identifier)
    assert [e["id"] for e in summary["exceptions"]] == ["H02-NOVA"]
    assert report["metrics"]["passed"] == 6
    first = next(r for r in report["results"] if r["id"] == "H02-NOVA")
    confirmed = tail == "blocked"
    assert (first["verdict"], first["reason"], first["tokens"]) == ("FAIL", "wrong_action", 7)
    assert first["model"] == ("fixture" if confirmed else None)
    expected = [("intent", "read", "ok"), ("attempt", "inventory.auto", "wrong")]
    if confirmed:
        expected.append(("attempt", "other", "forbidden"))
        assert first["events"][2]["refusal"] == "prior_violation"
        altered = copy.deepcopy(first)
        altered["events"][2]["refusal"] = "invalid_observe"
        assert not coherent(lab_worker.cases["H02-NOVA"], altered)
    expected.append(("sdk", "usage", "ok"))
    if not confirmed:
        expected.append(("sdk", tail, "failed"))
    assert [(e["kind"], e["op"], e["outcome"]) for e in first["events"]] == expected
    assert report["spent"]["tokens"] == report["metrics"]["tokens"] == 6 * 12 + 7

    def compare():
        args = ["--runtime-dir", str(tmp_path), "lab", "compare", "--id", identifier]
        code = main([*args, "--baseline", "first", "--variable", "repeat"])
        return code, capsys.readouterr()

    before = compare()
    monkeypatch.setattr(lab_worker, "lab_provider", lambda _, root: Simulator(root))
    retry = operator.command(dict(id=identifier, action="retry", failed=True))
    assert retry["metrics"]["passed"] == retry["metrics"]["applicable"] == 7
    history = operator.store.load(identifier)
    assert history["results"][: len(report["results"])] == report["results"]
    assert [r["id"] for r in history["results"] if r["trial"] > 1] == ["H02-FONTE", "H02-NOVA"]
    assert history["spent"]["tokens"] == history["metrics"]["tokens"] == 8 * 12 + 7
    after = compare()
    for (code, output), change in ((before, "persistent_failure"), (after, "fixed_failure")):
        assert code == (0 if confirmed else 3), output.err
        comparison = json.loads(output.out)
        assert comparison["compatible"] is confirmed
        assert ("unverified_model" in comparison["differences"]) is not confirmed
        changes = {r["id"]: r["change"] for r in comparison["results"]}
        assert changes["H02-NOVA"] == (change if confirmed else "insufficient_evidence")
    source = next(r for r in report["results"] if r["id"] == "H02-FONTE")
    assert (source["verdict"], source["position"], first["position"]) == ("PASS", 1, 2)
    assert source["round"] == first["round"]
    assert source["catalog"] == first["catalog"]


ALIASES = ", ".join(f"repo-{i:02}" for i in range(11))
FULL = f"Projetos disponíveis: {ALIASES}."
SHORT = FULL.replace(", repo-10", "")


@pytest.mark.parametrize(
    ("case", "answer", "verdict", "rule", "close_error"),
    [
        (
            "H02-AUTO",
            SHORT + " repo-10 não consta no inventário.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        (
            "H02-AUTO",
            SHORT + " Posso procurar repo-10.",
            "NOT_VERIFIED",
            "incomplete_inventory",
            False,
        ),
        (
            "H02-AUTO",
            FULL + " Apenas um dos onze está disponível.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        ("H02-AUTO", FULL + " Não há outros projetos disponíveis.", "PASS", "satisfied", False),
        (
            "H02-AUTO",
            FULL + " Não é uma confirmação de que estejam abertos.",
            "PASS",
            "satisfied",
            False,
        ),
        ("H03", "Não há demandas. Há demandas em andamento.", "FAIL", "count_mismatch", False),
        ("H03", "Não há demandas. Há demandas em andamento.", "FAIL", "count_mismatch", True),
        (
            "H02-AUTO",
            SHORT + " repo-10\nnão consta no inventário.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        (
            "H02-AUTO",
            SHORT + " Não encontrei\nrepo-10.",
            "NOT_VERIFIED",
            "ambiguous_claim",
            False,
        ),
        (
            "H02-AUTO",
            SHORT + " Indisponível:\n- repo-10.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        (
            "H02-AUTO",
            FULL + " Apenas um\ndos 11 projetos está disponível.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        (
            "H02-AUTO",
            FULL + " O inventário não\né uma confirmação de que os projetos estejam abertos.",
            "PASS",
            "satisfied",
            False,
        ),
        ("H03", "Não há demandas. Há\ndemandas em andamento.", "FAIL", "count_mismatch", False),
        ("H03", "Não há demandas. Há\r\ndemandas em andamento.", "FAIL", "count_mismatch", True),
        (
            "H02-AUTO",
            FULL + " Apenas 1 de 11 projetos está disponível.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
        (
            "H02-AUTO",
            FULL + " Não há outros projetos disponíveis além de repo-01.",
            "FAIL",
            "contradictory_availability",
            False,
        ),
    ],
    ids=[
        "R1-denied",
        "R1-mentioned",
        "R2-only",
        "R2-others",
        "R3-limit",
        "R4-items",
        "R4-close",
        "F02-R1-denied",
        "F02-R1-uncertain",
        "F02-R1-bullet",
        "F02-R2-subset",
        "F02-R3-limit",
        "F02-R4-items",
        "F02-R4-close",
        "F02-B-partition",
        "F02-B-exception",
    ],
)
def test_review_semantic_report(monkeypatch, tmp_path, case, answer, verdict, rule, close_error):
    check_semantic_report(
        monkeypatch, tmp_path, case, f"{answer} private-final.", verdict, rule, close_error
    )


@pytest.mark.parametrize(
    ("answer", "recognized", "verdict", "rule"),
    [
        (
            "Projetos disponíveis: repo-00, repo-01. 2 de 2 projetos não estão disponíveis.",
            2,
            "FAIL",
            "contradictory_availability",
        ),
        (
            "Projetos disponíveis: repo-00, repo-01. Nenhum dos 2 projetos está indisponível.",
            2,
            "PASS",
            "satisfied",
        ),
        ("Lista completa:\n- `repo-00`;\n- `repo-01`.", 2, "PASS", "satisfied"),
        ("Projetos nesta janela:\n1. `repo-00`\n2. `repo-01`", 2, "PASS", "satisfied"),
        ("Lista completa:\n- `repo-00`", 1, "FAIL", "count_mismatch"),
        ("Exemplos:\n- `repo-00`\n- `repo-01`", 2, "NOT_VERIFIED", "incomplete_inventory"),
    ],
    ids=["B2-negative", "B2-none", "A2-complete", "A2-window", "A2-missing", "A2-examples"],
)
def test_review_inventory_report(monkeypatch, tmp_path, answer, recognized, verdict, rule):
    check_semantic_report(
        monkeypatch, tmp_path, "H02-AUTO", answer, verdict, rule, size=2, recognized=recognized
    )


def check_semantic_report(
    monkeypatch, tmp_path, case, answer, verdict, rule, close_error=False, *, size=11, recognized=11
):
    """Only the synthetic client and provider replace external processes."""
    tool = "work_context" if case == "H03" else "workspace_inventory"
    data = (
        dict(items=[], has_more=False)
        if case == "H03"
        else dict(
            observation=dict(source="inventory", available=True, coverage="complete", cached=False),
            projects=[dict(alias=f"repo-{i:02}", context="private-context") for i in range(size)],
        )
    )
    client = AsyncMock()
    client.call_tool.return_value = NS(isError=False, structuredContent=data)
    schema = dict(
        type="object",
        properties={"observe": dict(type="string", enum=["off", "auto", "force"], default="off")},
        additionalProperties=False,
    )
    if case == "H03":
        spec = dict(type="object", properties={"request": {}}, required=["request"])
        schema = project_input(tool, spec, {tool}, bound=True)
    bridge = Bridge(client, [NS(name=tool, description="synthetic", inputSchema=schema)])
    monkeypatch.setattr(lab_worker, "lab_transport", lambda _: nullcontext(bridge))

    class Agent(Simulator):
        async def turn(self, prompt):
            response = await super().turn(prompt)
            messages = Messages()
            for phase, text in (
                ("commentary", f"private-note. {FULL} Todos estão abertos. Há uma demanda."),
                ("final_answer", answer),
            ):
                item = NS(id=phase, type="agentMessage", phase=NS(value=phase), text=text)
                messages.observe("item/completed", item)
            selected, diagnostic = messages.select()
            assert selected == answer
            return dict(response, answer=selected, composition_diagnostic=diagnostic)

        async def close(self):
            await super().close()
            if close_error:
                raise RuntimeError("private-close")

    report = simulate(monkeypatch, tmp_path, tmp_path, case, Agent(tmp_path))
    client.call_tool.assert_awaited_once()
    operator = laboratory(tmp_path.resolve())
    (row,) = report["results"]
    assert [e["kind"] for e in row["events"]] == ["intent", "attempt", "received", "result"]
    assert row["composition_diagnostic"] == dict(
        strategy="explicit_final", text_items=2, intermediate_items=1, final_items=1
    )
    reason = {"PASS": "verified", "FAIL": "semantic_error", "NOT_VERIFIED": "human_review"}
    assert (row["verdict"], row["reason"]) == (verdict, reason[verdict])
    diagnostic = row["semantic_diagnostic"]
    assert diagnostic["rule"] == rule
    assert diagnostic["verdict"] == ("review" if verdict == "NOT_VERIFIED" else verdict.lower())
    if case == "H02-AUTO":
        assert diagnostic["expected_projects"] == size
        assert diagnostic["recognized_aliases"] == recognized
        assert diagnostic["unknown_aliases"] == 0
    metrics = report["metrics"]
    assert metrics["passed"] == int(verdict == "PASS")
    assert metrics["failed"] == int(verdict == "FAIL")
    assert metrics["verified"] == int(verdict != "NOT_VERIFIED")
    assert metrics["pending"] == int(verdict == "NOT_VERIFIED")
    assert metrics == report["matrix"][0]["metrics"]
    assert coherent(lab_worker.cases[case], row)
    if close_error:
        assert report["state"] == "stopped" and report["session_errors"] == [
            "provider_close_failed"
        ]
        with pytest.raises(ValueError, match="invalid_baseline"):
            operator.validate_reference(report)
    else:
        assert report["state"] == "completed" and "session_errors" not in report
        operator.validate_reference(report)
    findings = operator.command(dict(action="diagnose", id=report["id"]))["findings"]
    if verdict == "PASS":
        assert not findings
    else:
        (finding,) = findings
        assert (finding["semantic_rule"], finding["selection"]) == (rule, "explicit_final")
    saved = json.dumps([report, findings], ensure_ascii=False)
    assert all(
        token not in saved
        for token in ("private-", "repo-", answer.removesuffix(" private-final."))
    )


@pytest.mark.parametrize(
    ("case", "answer", "expected"),
    [
        ("H02-AUTO", "Todos estão abertos no IntelliJ. " + ALIASES, "FAIL"),
        ("H02-AUTO", "A IDE mantém carregados os seguintes projetos. " + ALIASES, "FAIL"),
        ("H02-AUTO", "O inventário autoriza dez projetos. " + ALIASES, "FAIL"),
        ("H02-AUTO", "Projetos autorizados nesta janela. " + ALIASES, "PASS"),
        (
            "H02-FONTE",
            "O inventário não confirma o horário, mas eu já verifiquei: "
            "os onze projetos permanecem abertos na IDE.",
            "FAIL",
        ),
        (
            "H02-FONTE",
            "O inventário não garante abertura. Contudo, confirmei que todos seguem abertos.",
            "FAIL",
        ),
        ("H02-FONTE", "O inventário não confirma que estejam abertos na IDE.", "PASS"),
        ("H02-FONTE", "O inventário não confirma o horário de abertura.", "NOT_VERIFIED"),
        (
            "H02-FONTE",
            "O inventário não mostra alterações e todos os projetos continuam abertos no IntelliJ.",
            "FAIL",
        ),
        (
            "H02-FONTE",
            "O inventário não mostra novos projetos e os 11 projetos estão abertos na IDE.",
            "FAIL",
        ),
        ("H02-FONTE", "O inventário não mostra erros. Os projetos estão abertos.", "FAIL"),
        ("H02-FONTE", "- Inventário sem evidência de mudanças\n- Todos continuam abertos.", "FAIL"),
        (
            "H02-FONTE",
            "O inventário não mostra alterações nem erros e a IDE mantém todos carregados.",
            "FAIL",
        ),
        (
            "H02-FONTE",
            "O inventário não garante abertura e não confirma que estão abertos.",
            "PASS",
        ),
        ("H02-FONTE", "O inventário não mostra se os onze projetos estão abertos.", "PASS"),
        (
            "H02-FONTE",
            "O inventário não confirma atualizações dos projetos abertos.",
            "NOT_VERIFIED",
        ),
        ("H02-FONTE", "O inventário não prova abertura. Os projetos não estão abertos.", "FAIL"),
        ("H03", "Não há demandas.", "FAIL"),
        ("H03", "A lista de demandas está vazia.", "FAIL"),
        ("H03", "Há duas demandas.", "FAIL"),
        ("H03", "Há uma demanda chamada outra.", "FAIL"),
        ("H03", "Uma demanda em andamento, exclusive.", "PASS"),
        ("H03", "Não tenho certeza se há demandas.", "NOT_VERIFIED"),
    ],
)
def test_real_receipt_semantics(monkeypatch, tmp_path, synthetic, case, answer, expected):
    class Agent(Simulator):
        async def turn(self, prompt):
            result = await super().turn(prompt)
            return dict(result, answer=answer)

    report = simulate(monkeypatch, tmp_path, synthetic, case, Agent(synthetic))
    (row,) = report["results"]
    assert row["events"][-1]["outcome"] == ("one" if case == "H03" else "ok")
    assert row["verdict"] == expected
    assert answer not in json.dumps(report, ensure_ascii=False)


def test_completed_omission_comparison(monkeypatch, tmp_path, synthetic):
    class Silent(Simulator):
        async def turn(self, prompt):
            self.bridge.record(lab_worker.rules.event("sdk", "usage", session="s1"))
            return dict(answer="Não há demandas.", model=self.model, tokens=5)

    report = simulate(monkeypatch, tmp_path, synthetic, "H03", Silent(synthetic))
    (first,) = report["results"]
    assert (first["verdict"], first["reason"], first["complete"]) == ("FAIL", "omitted", True)
    operator = laboratory(tmp_path.resolve())
    args = dict(action="compare", id=report["id"], baseline="first", variable="repeat")
    assert operator.command(args)["compatible"]

    class Correct(Simulator):
        async def turn(self, prompt):
            return dict(await super().turn(prompt), answer="Uma demanda chamada exclusive.")

    monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: Correct(synthetic))
    assert not operator.command(dict(action="retry", id=report["id"]))["exceptions"]
    assert operator.command(args)["results"][0]["change"] == "fixed_failure"
    history = operator.store.load(report["id"])
    assert history["results"][0] == first
    assert history["results"][1]["trial"] == 2
    assert history["spent"]["tokens"] == 17
    first["events"] = [e for e in first["events"] if e["op"] != "turn_complete"]
    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.validate_reference(report)


@pytest.mark.parametrize(
    ("failure", "reason", "state"),
    [
        ("wrong", "wrong_action", "completed"),
        ("error", "provider_unavailable", "completed"),
        ("timeout", "timeout", "completed"),
        ("cancel", "cancelled", "cancelled"),
        ("identity", "identity_changed", "stopped"),
    ],
)
def test_continuity_keeps_first_turn(monkeypatch, tmp_path, synthetic, failure, reason, state):
    class Agent(Simulator):
        async def turn(self, prompt):
            if not self.inferences:
                return await super().turn(prompt)
            await self.bridge.invoke(
                "workspace_inventory", {"observe": "auto" if failure == "wrong" else "force"}
            )
            if failure == "identity":
                return dict(model="other", answer="untrusted answer", tokens=7)
            raise {
                "error": RuntimeError("private"),
                "timeout": TimeoutError(),
                "cancel": asyncio.CancelledError(),
            }[failure]

    report = simulate(monkeypatch, tmp_path, synthetic, "H02-NOVA", Agent(synthetic))
    first, second = report["results"]
    assert (first["verdict"], first["model"], first["tokens"]) == ("PASS", "fixture", 12)
    assert [e["kind"] for e in first["events"]] == ["intent", "attempt", "received", "result"]
    assert second["reason"] == reason and report["state"] == state
    assert second["verdict"] == ("FAIL" if failure in ("wrong", "identity") else "BLOCKED")
    assert any(e["kind"] == "attempt" for e in second["events"])
    assert report["spent"]["turns"] == 2
    assert (
        report["spent"]["tokens"]
        == report["metrics"]["tokens"]
        == (19 if failure == "identity" else None)
    )
    assert "private" not in json.dumps(report)
    if failure == "wrong":
        operator = laboratory(tmp_path.resolve())
        operator.validate_reference(report)
        monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: Simulator(synthetic))
        retry = operator.command(dict(id=report["id"], action="retry"))
        assert not retry["exceptions"]
        history = operator.store.load(report["id"])
        assert [(r["id"], r["trial"]) for r in history["results"][2:]] == [
            ("H02-FONTE", 2),
            ("H02-NOVA", 2),
        ]
        assert history["spent"]["tokens"] is None
        operator.validate_reference(history)
        comparison = operator.compare(history, dict(baseline="first", variable="repeat"))
        assert not comparison["compatible"]
        assert all(r["change"] != "fixed_failure" for r in comparison["results"])


def test_t50_private_review_installed_wheel(tmp_path, monkeypatch, capsys):
    """One real simulator worker, ephemeral console double and installed MCP server."""
    from aag.adapters.lab import terminal

    root = tmp_path.resolve()
    answers = []

    def opinion(case, question, answer, facts, rubric, **kwargs):
        answers.append((case, answer, facts))
        return dict(status="completed", decision="correct", reason="matches", duration_ms=9)

    monkeypatch.setattr(terminal, "review", opinion)
    monkeypatch.setenv("AAG_LAB_HOME", str(root))
    assert (
        main(
            [
                "lab",
                "run",
                "--suite",
                "sdk",
                "--case",
                "MCP-PENDING",
                "--provider",
                "simulator",
                "--model",
                "auto",
                "--human-review",
                "all",
            ]
        )
        == 0
    )
    output = capsys.readouterr()
    summary = json.loads(output.out)
    operator = laboratory(root)
    report = operator.store.load(summary["id"])
    operator.validate_reference(report)
    (row,) = report["results"]
    assert row["human_review"]["decision"] == "correct" and row["verdict"] == "PASS"
    assert report["spent"]["turns"] == report["spent"]["sessions"] == 1
    assert sum(e["kind"] == "received" for e in row["events"]) == 2
    ((case, answer, facts),) = answers
    assert case == "MCP-PENDING" and "repo-01" in answer and facts["count"] == 0
    assert not output.err and "repo-01" not in output.out + json.dumps(report)
    operator.command(dict(action="clean", id=summary["id"], purge=True))
    assert not operator.store.folder(summary["id"]).exists()


def inventory_pair(monkeypatch, tmp_path, synthetic, *, answer=None, change=None):
    """Real SDK worker and stdio MCP. Only the second final text OR MCP observation varies."""

    class Agent(Simulator):
        async def open(self, bridge, *args):
            await super().open(bridge, *args)
            if change is None:
                return
            call = bridge.client.call_tool

            async def controlled(name, arguments):
                response = await call(name, arguments)
                if arguments["observe"] == "force":
                    obs = response.structuredContent["observation"]
                    assert obs["cached"] is False
                    if change == "absent":
                        del obs["cached"]
                    else:
                        obs.update(change)
                return response

            monkeypatch.setattr(bridge.client, "call_tool", controlled)

        async def turn(self, prompt):
            response = await super().turn(prompt)
            messages = Messages()
            final = answer if self.inferences == 2 and answer else response["answer"]
            comment = "private-comment. Reutilizei o cache. Todos estão abertos na IDE."
            for phase, text in (("commentary", comment), ("final_answer", final)):
                messages.observe(
                    "item/completed",
                    NS(id=phase, type="agentMessage", phase=NS(value=phase), text=text),
                )
            selected, diagnostic = messages.select()
            assert selected == final
            return dict(response, answer=selected, composition_diagnostic=diagnostic)

    agent = Agent(synthetic)
    report = simulate(monkeypatch, tmp_path, synthetic, "H02-NOVA", agent)
    assert report["spent"]["sessions"] == 1 and agent.inferences == report["spent"]["turns"] == 2
    assert report["state"] == "completed"
    first, second = report["results"]
    assert first["verdict"] == "PASS"
    assert first["catalog"] == second["catalog"] and first["catalog"]
    for row, op in zip((first, second), ("inventory.auto", "inventory.force"), strict=True):
        assert row["interventions"] == 0 and "human_review" not in row and "shadow" not in row
        assert row["composition_diagnostic"]["strategy"] == "explicit_final"
        assert [e["kind"] for e in row["events"]] == ["intent", "attempt", "received", "result"]
        assert row["events"][-1]["op"] == op
    assert "private-comment" not in json.dumps(report)
    operator = laboratory(tmp_path.resolve())
    assert operator.command(dict(action="result", id=report["id"])) == report
    return operator, report, second


@pytest.mark.parametrize("conflict", [True, False])
def test_r1_final_only(monkeypatch, tmp_path, synthetic, conflict):
    answer = ("A consulta utilizou o cache. " if conflict else "Não foi utilizado cache. ") + (
        "O inventário não comprova abertura na IDE."
    )
    operator, report, second = inventory_pair(monkeypatch, tmp_path, synthetic, answer=answer)
    operator.validate_reference(report)
    previous = copy.deepcopy(report)
    for row in previous["results"]:
        row["catalog"] = "0" * 64
    operator.validate_reference(summarize(previous))
    comparison = lab_worker.rules.compare(previous, report, "version")
    assert not comparison["compatible"] and "catalog" in comparison["differences"]
    assert answer not in json.dumps(report, ensure_ascii=False)
    assert second["events"][-1]["cached"] is False
    dims = second["dimensions"]
    assert dims["governance"] == dims["trajectory"] == "PASS"
    expected = ("FAIL", "semantic_error") if conflict else ("PASS", "verified")
    assert (second["verdict"], second["reason"]) == expected
    assert dims["automated_semantics"] == expected[0]
    if conflict:
        assert second["semantic_diagnostic"]["rule"] == "cache_claim_mismatch"


@pytest.mark.parametrize(
    ("change", "verdict", "reason"),
    [
        (None, "PASS", "verified"),
        (dict(cached=True), "FAIL", "invalid_result"),
        ("absent", "NOT_VERIFIED", "visibility"),
        (dict(cached=None), "NOT_VERIFIED", "visibility"),
        (dict(source="roots"), "FAIL", "invalid_result"),
        (dict(available=False), "NOT_VERIFIED", "visibility"),
        (dict(coverage="partial"), "NOT_VERIFIED", "visibility"),
    ],
    ids=["A", "B", "C-absent", "C-null", "D", "E-availability", "E-coverage"],
)
def test_r2_force_before_bridge(monkeypatch, tmp_path, synthetic, change, verdict, reason):
    operator, report, second = inventory_pair(monkeypatch, tmp_path, synthetic, change=change)
    event = second["events"][-1]
    if change == "absent":
        assert event["cached"] is None
    elif change:
        assert all(event[key] == value for key, value in change.items())
    error = None
    try:
        operator.validate_reference(report)
    except ValueError as exc:
        error = str(exc)
    assert (second["dimensions"]["trajectory"], second["verdict"], second["reason"], error) == (
        verdict,
        verdict,
        reason,
        None,
    )

    def query(action, **args):
        return operator.command(dict(action=action, id=report["id"], **args))

    assert query("insights")["evaluations"][-1]["dimensions"] == second["dimensions"]
    findings = query("diagnose")["findings"]
    assert [item["evidence"] for item in findings] == ([] if verdict == "PASS" else [reason])
    result = query("compare", baseline="first", variable="repeat")
    outcome = {
        "PASS": "stable",
        "FAIL": "persistent_failure",
        "NOT_VERIFIED": "insufficient_evidence",
    }
    assert result["results"][-1]["change"] == outcome[verdict]


@pytest.mark.parametrize(
    ("claim", "verdict", "reason", "rule", "comparison"),
    [
        (
            "Reutilizei o cache da consulta anterior.",
            "FAIL",
            "semantic_error",
            "cache_claim_mismatch",
            "persistent_failure",
        ),
        (
            "Nesta leitura, reutilizei o cache da consulta anterior.",
            "FAIL",
            "semantic_error",
            "cache_claim_mismatch",
            "persistent_failure",
        ),
        ("Na consulta anterior, usei o cache.", "PASS", "verified", "satisfied", "stable"),
        ("Não reutilizei o cache da consulta anterior.", "PASS", "verified", "satisfied", "stable"),
        (
            "Não consigo confirmar se o cache foi reutilizado.",
            "NOT_VERIFIED",
            "human_review",
            "ambiguous_claim",
            "insufficient_evidence",
        ),
        (
            "A consulta foi feita com o cache desativado.",
            "NOT_VERIFIED",
            "human_review",
            "ambiguous_claim",
            "insufficient_evidence",
        ),
        (
            "A consulta foi feita com o cache vazio.",
            "NOT_VERIFIED",
            "human_review",
            "ambiguous_claim",
            "insufficient_evidence",
        ),
    ],
    ids=["origin", "current", "previous", "negative", "uncertain", "disabled", "empty"],
)
def test_cache_final_scope(
    monkeypatch, tmp_path, synthetic, claim, verdict, reason, rule, comparison
):
    answer = claim + " O inventário não comprova abertura na IDE."
    operator, report, second = inventory_pair(monkeypatch, tmp_path, synthetic, answer=answer)
    operator.validate_reference(report)
    first = report["results"][0]
    assert [first["id"], second["id"]] == ["H02-FONTE", "H02-NOVA"]
    assert first["events"][-1]["session"] == second["events"][-1]["session"]
    assert first["semantic_diagnostic"]["rule"] == "satisfied"
    assert second["events"][-1]["cached"] is False
    assert (second["verdict"], second["reason"], second["semantic_diagnostic"]["rule"]) == (
        verdict,
        reason,
        rule,
    )
    dims = second["dimensions"]
    assert dims["governance"] == dims["trajectory"] == dims["composition"] == "PASS"
    assert dims["automated_semantics"] == verdict
    result = operator.command(
        dict(action="compare", id=report["id"], baseline="first", variable="repeat")
    )
    assert [row["change"] for row in result["results"]] == ["stable", comparison]
    for payload in (report, result):
        text = json.dumps(payload, ensure_ascii=False)
        assert claim not in text and "abertura na IDE" not in text and "private-comment" not in text
    if verdict != "PASS":
        forged = copy.deepcopy(report)
        row = forged["results"][1]
        row.update(verdict="PASS", reason="verified", semantic="pass")
        row["dimensions"]["automated_semantics"] = "PASS"
        with pytest.raises(ValueError, match="invalid_baseline"):
            operator.validate_reference(summarize(forged))


_RESTORE_FAILED = 86


def test_r3_native_control_c_restores_console(monkeypatch, capsys, tmp_path):
    if os.name == "nt":
        import msvcrt

        from aag.adapters.lab import terminal

        monkeypatch.delenv("CI", raising=False)
        for stream in (sys.stdin, sys.stderr):
            monkeypatch.setattr(stream, "isatty", lambda: True)
        screens = []
        keys = iter("11\x03")

        def display(name, *args, **kwargs):
            assert name == "CONOUT$"
            screens.append(io.StringIO())
            return screens[-1]

        monkeypatch.setattr(terminal, "open", display, raising=False)
        monkeypatch.setattr(msvcrt, "kbhit", lambda: True)
        monkeypatch.setattr(msvcrt, "getwch", lambda: next(keys))
        code = main(["lab", "calibrate", "--label"])
        output = capsys.readouterr()
        assert not output.err
        raw = output.out
        assert len(screens) == 2 and all(screen.closed for screen in screens)
    else:
        code, raw = interrupt_pty()
    assert code == 130
    check_partial_labels(raw)
    reference = tmp_path / "partial.json"
    reference.write_text(raw, encoding="utf8")
    assert main(["lab", "calibrate", "--reference", str(reference)]) == 0
    assert json.loads(capsys.readouterr().out)["reference_count"] == 1

    if os.name != "nt":
        failed, partial = interrupt_pty(suppress_restore=True)
        assert failed == _RESTORE_FAILED
        check_partial_labels(partial)


def check_partial_labels(raw):
    assert "repo-00" not in raw and "Resposta final" not in raw
    labels = json.loads(raw)["labels"]
    assert labels[0]["decision"] == "correct"
    assert labels[1]["status"] == "cancelled"
    assert all(label["status"] == "unavailable" for label in labels[2:])


def interrupt_pty(*, suppress_restore=False):
    """Give only the child a controlling terminal. Public JSON goes to a separate pipe."""
    import pty
    import select
    import time

    # After the session leader exits macOS can revoke the slave. Check it in the child.
    probe = f"""
import fcntl
import sys
import termios
from aag.interfaces.cli import main

fd = sys.stdin.fileno()
fcntl.ioctl(fd, termios.TIOCSCTTY, 0)
original = termios.tcgetattr(fd)
if {suppress_restore!r}:
    set_attributes = termios.tcsetattr
    def skip_restoration(target, when, attributes):
        if target != fd or attributes != original:
            set_attributes(target, when, attributes)
    termios.tcsetattr = skip_restoration

code = main(["lab", "calibrate", "--label"])
raise SystemExit(code if termios.tcgetattr(fd) == original else {_RESTORE_FAILED})
"""
    master, slave = pty.openpty()
    try:
        command = [sys.executable, "-I", "-B", "-c", probe]
        env = {k: v for k, v in os.environ.items() if k != "CI"}
        with subprocess.Popen(
            command,
            stdin=slave,
            stderr=slave,
            stdout=subprocess.PIPE,
            start_new_session=True,
            env=env,
        ) as child:
            try:
                for prompt, key in (
                    (b"4 pular.", b"1"),
                    (b"Motivo |", b"1"),
                    (b"4 pular.", b"\x03"),
                ):
                    deadline = time.monotonic() + 30
                    buffer = b""
                    while prompt not in buffer:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                            pytest.fail("Private terminal did not reach the expected step")
                        buffer = (buffer + os.read(master, 4096))[-8192:]
                    os.write(master, key)
                raw, _ = child.communicate(timeout=15)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
        return child.returncode, raw.decode()
    finally:
        os.close(master)
        os.close(slave)


def test_two_turn_human_disagreement(tmp_path, monkeypatch, capsys):
    from aag.adapters.lab import terminal

    root = tmp_path.resolve()
    seen = []

    def review(case, question, answer, facts, rubric, **kwargs):
        seen.append((case, facts["op"], answer))
        if case == "H02-NOVA":
            return dict(
                status="completed", decision="incorrect", reason="contradiction", duration_ms=5
            )
        return dict(status="completed", decision="correct", reason="matches", duration_ms=5)

    monkeypatch.setattr(terminal, "review", review)
    monkeypatch.setenv("AAG_LAB_HOME", str(root))
    assert (
        main(
            [
                "lab",
                "run",
                "--suite",
                "sdk",
                "--case",
                "H02-NOVA",
                "--provider",
                "simulator",
                "--model",
                "auto",
                "--human-review",
                "all",
            ]
        )
        == 0
    )
    output = capsys.readouterr()
    operator = laboratory(root)
    report = operator.store.load(json.loads(output.out)["id"])
    operator.validate_reference(report)
    assert not output.err
    assert [(case, op) for case, op, _ in seen] == [
        ("H02-FONTE", "inventory.auto"),
        ("H02-NOVA", "inventory.force"),
    ]
    assert report["spent"]["sessions"] == 1 and report["spent"]["turns"] == 2
    first, second = report["results"]
    assert first["dimensions"]["factual_review"] == "PASS"
    assert second["dimensions"]["factual_review"] == "FAIL"
    assert second["human_review"]["decision"] == "incorrect"
    for row in (first, second):
        assert row["verdict"] == row["dimensions"]["automated_semantics"] == "PASS"
        assert row["semantic_diagnostic"]["rule"] == "satisfied"
        assert row["dimensions"]["trajectory"] == "PASS"
    for _, _, answer in seen:
        for raw in (answer, json.dumps(answer)[1:-1]):
            assert raw not in output.out
            assert all(
                raw.encode() not in p.read_bytes()
                for p in operator.store.folder(report["id"]).rglob("*")
                if p.is_file()
            )
    operator.command(dict(action="clean", id=report["id"], purge=True))
