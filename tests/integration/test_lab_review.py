"""Installed MCP regressions for PR 45. All profiles and agents are synthetic."""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest

from aag.adapters.lab import process
from aag.adapters.lab.simulator import Simulator
from aag.application.service import laboratory
from aag.interfaces import lab_product, lab_worker
from aag.interfaces.lab_fixtures import demand, window

pytestmark = pytest.mark.skipif(os.environ.get("AAG_LAB_WHEEL") != "1", reason="installed MCP")


@pytest.fixture(scope="module", params=("intellij", "vscode"))
def pilot(request, tmp_path_factory):
    root = tmp_path_factory.mktemp("pilot").resolve()
    operator = laboratory(root)
    host = request.param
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


def collect_json(pilot, code):
    root, operator, identifier, _, host, *_ = pilot
    steps = [c for c in operator.cases.values() if "ide" in c["layers"]]
    replies = "".join("s\n" * len(c["required"]) + "a\n" for c in steps)
    proc = subprocess.run(
        [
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
        ],
        input=replies.encode(),
        capture_output=True,
        cwd=root,
        timeout=90,
    )
    result = json.loads(proc.stdout)
    assert proc.returncode == code
    assert b"[s/n/?]" in proc.stderr and b"Rota confirmada" in proc.stderr
    return result


def test_pilot_json_stdout(pilot):
    assert collect_json(pilot, 3)["exceptions"][0]["id"] == "C01"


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


ALIASES = ", ".join(f"repo-{i:02}" for i in range(11))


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
