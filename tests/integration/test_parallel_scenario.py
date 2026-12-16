"""Disposable A + B + Angular. The two servers below are actual stdio subprocesses."""

import asyncio
import json
import os
import shutil
import sqlite3
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from test_parallel_worktrees import git
from test_plans import plan
from test_tasks import task_payload

from aag.adapters.execution import local
from aag.application.project import initialize
from aag.application.service import GovernanceService
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git unavailable")


def request(action, **values):
    return {"schema_version": "1", "window": "idea", "action": action, **values}


def repository(path):
    path.mkdir()
    git(path, "init", "-b", "develop")
    initialize(path)
    manifest = path / ".aag/project.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        "checks: {}", "checks:\n  focused:\n    argv: ['{python}', '-B', 'check.py']"), encoding="utf-8")
    (path / "answer.txt").write_bytes(b"before")
    (path / "dependency.txt").write_bytes(b"fixed")
    (path / "check.py").write_bytes(
        b"from pathlib import Path\nwith Path('count').open('a') as f: f.write('x')\n")
    git(path, "add", ".")
    git(path, "commit", "-m", "base")
    git(path, "update-ref", "refs/remotes/origin/develop", "HEAD")


def setup(tmp_path, multi=False):
    root = tmp_path.resolve()
    anchor = root / "A"
    repository(anchor)
    roots = [anchor]
    if multi:
        for name in ("api", "domain", "infra"):
            module = anchor / name
            module.mkdir()
            roots.append(module)
        for name in ("B", "Angular"):
            repository(root / name)
            roots.append(root / name)
    config = root / "operator.toml"
    config.write_text(
        f"runtime_dir = 'runtime'\n[parallel]\nallowed = ['{root}']\nworktree_dir = '{root / 'wt'}'\n"
        "[mcp]\ncapabilities=['operations','tasks','collaboration','parallel','ecosystem']\n"
        "[ecosystems.demo.projects]\nA='A'\n", encoding="utf-8")
    from aag.application.service import Ecosystem

    runtime = Ecosystem("demo", config_file=config).parallel("idea")
    runtime.windows.setup(anchor)
    file = root / "demo.code-workspace"
    file.write_text(json.dumps({"folders": [{"path": str(p)} for p in roots]}), encoding="utf-8")
    options = {"source": "code-workspace", "inventory": file}
    preview = runtime.windows.sync(**options, dry_run=True)
    report = runtime.windows.sync(**options, admit=preview.get("admission_digest"))
    refs = {p["project_id"]: p["project_ref"] for p in report["projects"]}
    return runtime, refs, config


def create(runtime, reference, *refs):
    r = request("create", reference=reference, request_id=reference)
    work_id = runtime.request(r)["work_id"]
    assert runtime.request(r)["work_id"] == work_id
    return [runtime.worktree("create", work_id, ref, branch="feat/" + reference) for ref in refs]


def binding(tree):
    return {k: tree[k] for k in ("work_id", "project_ref", "worktree_ref")}


def participant(tree, label, role="implementation"):
    return request("join", work_id=tree["work_id"], role=role, request_id=label)


def change(value):
    payload = task_payload()
    payload["changes"][0]["content"] = value
    return payload


def test_operator_recovery_and_alternative_paths(tmp_path, monkeypatch):
    runtime, refs, config = setup(tmp_path)
    tree, = create(runtime, "BUG-123", refs["A"])
    key = binding(tree)
    owner, other = [runtime.request(participant(tree, label))["session_ref"] for label in ("x", "y")]
    claim = request("claim", **key, generation=0, session_ref=owner)
    context = runtime.request(claim)["context"]
    assert runtime.request(claim)["context"] == context
    assert runtime.request(request("renew", **key, generation=1, session_ref=owner))["occupied"]
    svc = runtime.route(context)
    task = svc.prepare_task(task_payload())
    svc.approve_task("fix-answer", 1, task["proposal_digest"])
    child = task["runs"][0]["run"]["run_id"]
    direct = GovernanceService(Path(tree["path"]), config_file=config)
    for operation in (lambda: direct.execute(child), lambda: direct.execute_task("fix-answer", 1),
                      lambda: direct.reconcile(child), lambda: direct.reconcile_task("fix-answer", 1)):
        with pytest.raises(GovernanceError) as denied:
            operation()
        assert denied.value.code == "work_context_required"
    original = local.execute
    calls = []

    def interrupt(root, operation, temporary):
        calls.append(operation.effect)
        result = original(root, operation, temporary)
        if operation.effect == "write":
            raise OSError("interrupted after write")
        return result

    monkeypatch.setattr(local, "execute", interrupt)
    assert svc.execute_task("fix-answer", 1)["status"] == "needs_reconciliation"
    runtime.clock = lambda: 4_000_000_000
    recovery = request("recover", **key, generation=1, session_ref=other)
    sessions = runtime.request(request("sessions", work_id=tree["work_id"]))
    assert sessions["writers"][0]["session_ref"] == owner
    for action in (recovery, request("release", **key, generation=1, session_ref=owner)):
        with pytest.raises(GovernanceError) as pending:
            runtime.request(action)
        assert pending.value.code == "needs_reconciliation"
    svc.reconcile_task("fix-answer", 1)
    new = runtime.request(recovery)["context"]
    with pytest.raises(GovernanceError) as late:
        svc.execute_task("fix-answer", 1)
    assert late.value.code == "reservation_stale"
    assert runtime.route(new).execute_task("fix-answer", 1)["status"] == "completed"
    assert calls == ["write", "execute"]
    assert (Path(tree["path"]) / "count").read_text() == "x"
    assert (tmp_path / "A/answer.txt").read_bytes() == b"before"
    runtime.request(request("release", **key, generation=2, session_ref=other))
    for action, expected in (("pause", "paused"), ("resume", "active"), ("close", "closed")):
        assert runtime.request(request(action, work_id=tree["work_id"]))["status"] == expected
    assert runtime.request(request("status", work_id=tree["work_id"]))["targets"]
    with pytest.raises(GovernanceError):
        runtime.request(claim)


@asynccontextmanager
async def server(config, roots=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import ListRootsResult, Root

    async def folders(_):
        return ListRootsResult(roots=[Root(uri=path.as_uri()) for path in roots])

    params = StdioServerParameters(
        command=sys.executable, cwd=str(config.parent),
        args=["-B", "-m", "aag", "--config", str(config), "--ecosystem", "demo", "mcp"],
        env={"PYTHONPATH": os.pathsep.join(sys.path), "PYTHONUTF8": "1"})
    async with stdio_client(params, errlog=sys.stderr) as (read, write):
        async with ClientSession(read, write, list_roots_callback=folders if roots else None) as client:
            await client.initialize()

            async def call(tool, error=None, **inputs):
                response = await client.call_tool(tool, inputs)
                data = response.structuredContent
                if error:
                    assert response.isError and data["error"]["code"] == error, (tool, data)
                else:
                    assert not response.isError, (tool, response.content)
                return data

            yield call


def test_two_servers_three_chats_and_restart(tmp_path):
    pytest.importorskip("mcp")
    runtime, refs, config = setup(tmp_path, multi=True)
    assert set(refs) == {"A", "B", "Angular"}
    bug, = create(runtime, "BUG-123", refs["A"])
    a, b = create(runtime, "FEAT-456", refs["A"], refs["B"])
    assert len({bug["path"], a["path"], b["path"]}) == 3
    source = runtime.windows.local(runtime.windows.selected(), refs["A"])
    source.register_plan(plan())
    for tree in (bug, a):
        imported = runtime.request(request("import", **binding(tree), plan_id="answer", revision=1))
        assert imported["source"]["project_binding"] != imported["destination"]["project_binding"]
    first = runtime.request(request("handoff", **binding(a), plan_id="answer"))
    runtime.request(request("link", **binding(a), resources=["port:3000"], dependencies=[refs["B"]]))
    runtime.request(request("link", **binding(b), resources=["port:3000"]))

    async def flow():
        async with server(config, [tmp_path / "A", tmp_path / "B"]) as one, server(config) as two:
            assert len((await one("workspace_roots", window="idea"))["projects"]) == 3
            await two("workspace_roots", "roots_unavailable", window="idea")
            await two("work_context", "operator_required", request=request("close", work_id=a["work_id"]))
            s1 = (await one("work_context", request=participant(bug, "first")))["session_ref"]
            s3 = (await one("work_context", request=participant(bug, "third", "review")))["session_ref"]
            s2 = (await two("work_context", request=participant(a, "second")))["session_ref"]
            contexts = []
            for tree, session, call, result in ((bug, s1, one, "bug"), (a, s2, two, "feature"),
                                                (b, s2, two, "backend")):
                receipt = await call("work_context", request=request(
                    "claim", **binding(tree), generation=0, session_ref=session))
                ctx = receipt["context"]
                contexts.append(ctx)
                route = {"project_ref": tree["project_ref"], "work_context": ctx}
                task = (await call("task_prepare", **route, request=change(result)))["result"]
                runtime.route(ctx).approve_task("fix-answer", 1, task["proposal_digest"])
                done = await call("task_execute", **route, task_id="fix-answer", proposal_revision=1)
                assert done["result"]["status"] == "completed"
                runtime.request(request("link", **binding(tree), task_id="fix-answer", proposal_revision=1))
                assert (Path(tree["path"]) / "answer.txt").read_text() == result
            review = await one("work_context", request=request("status", work_id=bug["work_id"], session_ref=s3))
            reviewer = {"project_ref": refs["A"], "work_context": review["targets"][0]["context"]}
            operation = {"task_id": "fix-answer", "proposal_revision": 1}
            assert (await one("task_status", **reviewer, **operation))["result"]["status"] == "completed"
            await one("task_execute", "writer_required", **reviewer, **operation)
            await one("work_context", "writer_required", request=request(
                "claim", **binding(bug), generation=1, session_ref=s3))
            repository(tmp_path / "C")
            file = tmp_path / "demo.code-workspace"
            file.write_text(json.dumps({"folders": [{"path": p} for p in ("A", "B", "Angular", "C")]}))
            preview = runtime.windows.sync(dry_run=True)
            runtime.windows.sync(admit=preview["admission_digest"])
            active = await two("workspace_inventory", window="idea")
            assert len(active["projects"]) == 4
            added = next(p for p in active["projects"] if p["project_id"] == "C")
            explicit = {"project_ref": added["project_ref"], "work_context": added["context"]}
            assert not (await two("pending", **explicit))["result"]["items"]
            await two("task_prepare", "worktree_required", **explicit, request=change("denied"))
            await one("task_status", "inventory_conflict", **reviewer, **operation)
            file.write_text(json.dumps({"folders": [{"path": p} for p in ("A", "B", "Angular")]}))
            assert len((await one("workspace_inventory", window="idea", refresh=True))["projects"]) == 3
        async with server(config) as restarted:
            s4 = (await restarted("work_context", request=participant(a, "resumed")))["session_ref"]
            current = await restarted("work_context", request=request(
                "status", work_id=a["work_id"], session_ref=s2))
            assert len(current["targets"]) == 2
            old = next(t["context"] for t in current["targets"] if t["project_ref"] == refs["A"])
            new = runtime.request(request("transfer", **binding(a), generation=1,
                                          session_ref=s2, to_session=s4))["context"]
            await restarted("task_execute", "reservation_stale", project_ref=refs["A"],
                            work_context=old, **operation)
            done = await restarted("task_execute", project_ref=refs["A"], work_context=new, **operation)
            assert done["result"]["status"] == "completed"
            assert (Path(a["path"]) / "count").read_text() == "x"
            report = await restarted("work_context", request=request(
                "handoff", **binding(a), plan_id="answer", previous=first))
            assert report["status"] == "changed"
            integration = await restarted("work_context", request=request(
                "integration", work_id=bug["work_id"], compare=[a["work_id"]]))
            assert any(any(f["path"] == "answer.txt" for f in risk["overlaps"])
                       for risk in integration["risks"])
            assert any(r["depends_on"] and r["shared_resources"] for r in integration["risks"])
            git(Path(a["path"]), "switch", "-c", "same-sha")
            await restarted("task_status", "checkout_branch_changed", project_ref=refs["A"],
                            work_context=new, **operation)

    asyncio.run(flow())
    assert (tmp_path / "A/answer.txt").read_bytes() == (tmp_path / "B/answer.txt").read_bytes() == b"before"


def test_closed_contracts_and_focal_cost(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path)
    tree, = create(runtime, "BUG-123", refs["A"])
    session = runtime.request(participant(tree, "editor"))["session_ref"]
    status = request("status", work_id=tree["work_id"], session_ref=session)
    context = runtime.request(status)["targets"][0]["context"]
    for kind, payload in (("work_request", status), ("work_context", context)):
        assert validate(kind, payload) == payload
        with pytest.raises(GovernanceError):
            validate(kind, {**payload, "approval": True})
    original = sqlite3.connect
    measurements = {}

    def connect(*args, **kwargs):
        measurements["opens"] += 1
        db = original(*args, **kwargs)
        db.set_trace_callback(lambda _: measurements.update(queries=measurements["queries"] + 1))
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    for steps in ([request("list", reference="BUG-123"), status], [status]):
        measurements.update(opens=0, queries=0, calls=len(steps))
        results = [runtime.request(r) for r in steps]
        measurements["bytes"] = sum(len(json.dumps(r, ensure_ascii=False).encode()) for r in results)
        print("parallel", measurements)
        assert results[-1]["targets"][0]["next"] == "claim"
