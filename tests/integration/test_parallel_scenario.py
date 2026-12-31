"""Disposable A + B + Angular. The two servers below are actual stdio subprocesses."""

import asyncio
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from test_parallel_worktrees import git
from test_plans import fact, plan
from test_service import approve
from test_service import request as run_request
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


def reserved(tmp_path):
    """One prepared worktree with a general editing reservation."""
    runtime, refs, config = setup(tmp_path)
    tree, = create(runtime, "BUG", refs["A"])
    actor = runtime.request(participant(tree, "implement"))["session_ref"]
    receipt = runtime.request(request("claim", **binding(tree), session_ref=actor, generation=0))
    return runtime, config, receipt


def scoped_claims(tmp_path):
    runtime, refs, config = setup(tmp_path)
    tree, = create(runtime, "scoped", refs["A"])
    owner = runtime.request(participant(tree, "editor"))["session_ref"]
    key = {**binding(tree), "session_ref": owner}
    ctx = runtime.request(request("claim", **key, generation=0))["context"]
    service = runtime.route(ctx)
    standalone = approve(service)
    scope = ["answer.txt", "dependency.txt", "check.py"]
    claims = []
    for name in ("p1", "p2"):
        prepared = service.prepare_task(task_payload(task_id="edit-" + name))
        link = {k: prepared[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
        service.approve_task(link["task_id"], 1, link["proposal_digest"])
        logical = dict(plan()["tasks"][0], scope=scope, bounded_change=link)
        service.register_plan(plan(plan_id=name, scope=scope, tasks=[logical]))
        claims.append(request("claim", **key, generation=2, plan_id=name, revision=1,
                              task_id="fix", expected_version=0))
    runtime.request(request("release", **key, generation=1))
    return runtime, tree, config, claims, standalone


def test_same_logical_task_in_different_plans_is_not_a_retry(tmp_path, monkeypatch):
    runtime, tree, _, (first, second), _ = scoped_claims(tmp_path)
    receipt = runtime.request(first)
    assert runtime.request(first) == receipt
    with pytest.raises(GovernanceError) as mismatch:
        runtime.request(second)
    assert mismatch.value.code == "checkout_reserved"
    service = runtime.route(receipt["context"])
    status = runtime.request(request("status", work_id=tree["work_id"], session_ref=first["session_ref"]))
    target, = status["targets"]
    assert target["plan"]["plan_id"] == "p1" and target["proposal"]["task_id"] == "edit-p1"
    with pytest.raises(GovernanceError) as denied:
        service.execute_task("edit-p2", 1)
    assert denied.value.code == "reservation_task_mismatch"
    with monkeypatch.context() as changed:
        original = service.store.get_task
        changed.setattr(service.store, "get_task", lambda *args: dict(original(*args), proposal_digest="0" * 64))
        with pytest.raises(GovernanceError) as mismatch:
            service.execute_task("edit-p1", 1)
        assert mismatch.value.code == "reservation_task_mismatch"
    assert service.execute_task("edit-p1", 1)["status"] == "completed"
    assert (Path(tree["path"]) / "count").read_bytes() == b"x"


def test_claim_progress_transfer_expiry_and_local_proposal(tmp_path):
    from aag.application.service import Ecosystem

    runtime, tree, config, (first, _), standalone = scoped_claims(tmp_path)
    runtime.clock = lambda: 1000
    receipt = runtime.request(first)
    service = runtime.route(receipt["context"])
    service.record_plan(fact(kind="progress", pending=["Check result"], plan_id="p1"))
    restarted = Ecosystem("demo", config_file=config).parallel("idea")
    restarted.clock = lambda: 1010
    assert restarted.request(first) == receipt
    owner, target = first["session_ref"], binding(tree)
    general = request("claim", **target, session_ref=owner, generation=2)
    for different in (dict(first, expected_version=1), general, dict(general, task_id="fix")):
        with pytest.raises(GovernanceError) as error:
            restarted.request(different)
        assert error.value.code == "checkout_reserved"
    renewed = restarted.request(request("renew", **target, session_ref=owner, generation=3))
    assert renewed["expires"] == receipt["expires"] + 10
    other = restarted.request(participant(tree, "substitute"))["session_ref"]
    transferred = restarted.request(request("transfer", **target, session_ref=owner,
                                            to_session=other, generation=3))
    substitute = restarted.route(transferred["context"])
    with pytest.raises(GovernanceError) as mismatch:
        substitute.execute_task("edit-p2", 1)
    assert mismatch.value.code == "reservation_task_mismatch"
    restarted.clock = lambda: transferred["expires"]
    recovered = restarted.request(request("recover", **target, session_ref=owner, generation=4))
    with pytest.raises(GovernanceError) as late:
        service.execute_task("edit-p1", 1)
    assert late.value.code == "reservation_stale"
    current = restarted.route(recovered["context"])
    for attempt in (
        lambda: current.execute(run_id=standalone["run_id"]),
        lambda: current.prepare(request=run_request(request_id="denied")),
        lambda: current.approve(standalone["run_id"], standalone["request_digest"]),
        lambda: current.prepare_task(payload=task_payload(task_id="edit-p1", proposal_revision=2)),
        lambda: current.execute_task("edit-p1", proposal_revision=2),
        lambda: current.approve_task("edit-p2", 1, "0" * 64),
    ):
        with pytest.raises(GovernanceError) as mismatch:
            attempt()
        assert mismatch.value.code == "reservation_task_mismatch"
    assert (Path(tree["path"]) / "answer.txt").read_bytes() == b"before"
    assert current.status(standalone["run_id"])["status"] == "ready"
    assert current.prepare_task(task_payload(task_id="edit-p1"))["approval"]
    assert current.execute_task(task_id="edit-p1", proposal_revision=1)["status"] == "completed"
    restarted.request(request("release", **target, session_ref=owner, generation=5))
    saved, = restarted.index.detail(restarted.windows.selected(), tree["work_id"])["trees"]
    assert saved["lease"] == {"holder": None, "task_id": None, "generation": 6, "expires": 0}


def test_approved_run_needs_general_lease_but_reads_do_not(tmp_path, capsys):
    from aag.interfaces.cli import main

    runtime, tree, config, (first, _), standalone = scoped_claims(tmp_path)
    reviewer = runtime.request(participant(tree, "reader", "review"))["session_ref"]
    view = request("status", work_id=tree["work_id"], session_ref=reviewer)
    reader = runtime.route(runtime.request(view)["targets"][0]["context"])
    read = reader.prepare(run_request("read", "inspect"))
    assert reader.execute(read["run_id"])["status"] == "succeeded"
    ctx = runtime.request(first)["context"]
    path = tmp_path / "context.json"
    path.write_text(json.dumps(ctx), encoding="utf-8")
    args = ["--config", str(config), "--ecosystem", "demo", "--work-context", str(path)]
    assert main([*args, "execute", standalone["run_id"]]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "reservation_task_mismatch"

    assert (Path(tree["path"]) / "answer.txt").read_bytes() == b"before"
    target = dict(binding(tree), session_ref=first["session_ref"])
    runtime.request(request("release", **target, generation=3))
    general = runtime.request(request("claim", **target, generation=4))["context"]
    assert runtime.route(general).execute(standalone["run_id"])["status"] == "succeeded"
    assert (Path(tree["path"]) / "answer.txt").read_bytes() == b"after"


def test_scoped_mcp_allows_only_the_bound_proposal(tmp_path):
    pytest.importorskip("mcp")
    runtime, tree, config, (first, _), standalone = scoped_claims(tmp_path)
    ctx = runtime.request(first)["context"]

    async def flow():
        async with server(config) as call:
            route = {"project_ref": tree["project_ref"], "work_context": ctx}
            await call("execute", "reservation_task_mismatch", **route, run_id=standalone["run_id"])
            await call("prepare", "reservation_task_mismatch", **route, request=run_request())
            await call("task_execute", "reservation_task_mismatch", **route,
                       task_id="edit-p2", proposal_revision=1)
            done = await call("task_execute", **route, task_id="edit-p1", proposal_revision=1)
            assert done["result"]["status"] == "completed"

    asyncio.run(flow())
    assert (Path(tree["path"]) / "count").read_bytes() == b"x"


def test_legacy_lease_allows_only_recovery_before_a_fresh_claim(tmp_path, monkeypatch):
    from aag.application.service import Ecosystem

    runtime, tree, config, (first, _), standalone = scoped_claims(tmp_path)
    receipt = runtime.request(first)
    owner = first["session_ref"]
    current = runtime.route(receipt["context"])
    original = local.execute
    calls = []

    def interrupt(root, operation, temporary):
        calls.append(operation.effect)
        result = original(root, operation, temporary)
        if operation.effect == "write":
            raise OSError("lost reply")
        return result

    monkeypatch.setattr(local, "execute", interrupt)
    assert current.execute_task("edit-p1", 1)["status"] == "needs_reconciliation"
    old = {"generation": 3, "holder": owner, "claimed": True, "task_id": "fix",
           "proposal": "edit-p1", "expires": receipt["expires"]}
    with runtime.index.transaction(True) as db:
        db.execute("UPDATE trees SET lease=? WHERE worktree_ref=?",
                   (json.dumps(old), tree["worktree_ref"]))
    restarted = Ecosystem("demo", config_file=config).parallel("idea")
    info = restarted.request(request("status", work_id=tree["work_id"], session_ref=owner))
    target, = info["targets"]
    assert target["reason"] == "reservation_scope_unknown"
    service = restarted.route(target["context"])
    key = dict(binding(tree), session_ref=owner, generation=3)
    for attempt in (
        lambda: restarted.request(first),
        lambda: restarted.request(request("renew", **key)),
        lambda: service.execute_task("edit-p1", 1),
        lambda: service.execute(standalone["run_id"]),
    ):
        with pytest.raises(GovernanceError) as unknown:
            attempt()
        assert unknown.value.code == "reservation_scope_unknown"
    restarted.clock = lambda: receipt["expires"]
    with pytest.raises(GovernanceError) as blocked:
        restarted.request(request("recover", **key))
    assert blocked.value.code == "needs_reconciliation"
    service.reconcile_task("edit-p1", 1)
    recovered = restarted.request(request("recover", **key))
    with pytest.raises(GovernanceError) as unknown:
        restarted.route(recovered["context"]).execute_task("edit-p1", 1)
    assert unknown.value.code == "reservation_scope_unknown"
    restarted.request(request("release", **dict(key, generation=4)))
    fresh = restarted.request(request("claim", **dict(key, generation=5)))
    assert restarted.route(fresh["context"]).execute_task("edit-p1", 1)["status"] == "completed"
    assert calls == ["write", "execute"]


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
async def server(config, roots=None, *, window=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import ListRootsResult, Root

    async def folders(_):
        return ListRootsResult(roots=[Root(uri=path.as_uri()) for path in roots])

    params = StdioServerParameters(
        command=sys.executable, cwd=str(config.parent),
        args=["-B", "-m", "aag", "--config", str(config), "--ecosystem", "demo", "mcp",
              *(["--window", window] if window else [])],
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


def test_closing_one_stdio_client_preserves_the_other_in_the_same_window(tmp_path):
    pytest.importorskip("mcp")
    _, refs, config = setup(tmp_path)

    async def verify(call):
        inventory = await call("workspace_inventory", observe="force")
        project, = inventory["projects"]
        assert inventory["window"] == "idea" and project["project_ref"] == refs["A"]

    async def scenario():
        async with asyncio.timeout(90), server(config, window="idea") as first:
            await verify(first)
            async with server(config, window="idea") as second:
                await verify(second)
            await verify(first)

    asyncio.run(scenario())


def test_window_rejects_publication_on_main_before_looking_up_approval(tmp_path):
    pytest.importorskip("mcp")
    _, refs, config = setup(tmp_path)
    config.write_text(config.read_text(encoding="utf-8").replace(
        "'operations'", "'operations','work_items','work_item_publication'"), encoding="utf-8")

    async def attempt():
        async with server(config, window="idea") as call:
            inventory = await call("workspace_inventory", observe="auto")
            context = inventory["projects"][0]["context"]
            assert context["project_ref"] == refs["A"] and "work_id" not in context
            # Even a nonexistent proposal must be refused at the routing boundary.
            denied = await call("work_item_execute", "worktree_required", project_ref=refs["A"],
                                work_context=context, request_id="absent-proposal")
            assert denied["error"]["retryable"] is False

    asyncio.run(attempt())


def test_observed_worktree_preserves_demand_and_lease_across_project_absence(tmp_path):
    runtime, refs, config = setup(tmp_path, multi=True)
    tree, = create(runtime, "REOPEN", refs["B"])
    owner = runtime.request(participant(tree, "agent"))["session_ref"]
    runtime.request(request("claim", **binding(tree), generation=0, session_ref=owner))
    status = request("status", work_id=tree["work_id"], session_ref=owner)
    original = runtime.request(status)
    window = runtime.windows
    snapshot = window.selected()
    active = Path(tree["path"]) / "answer.txt"
    source = tmp_path / "demo.code-workspace"
    previous = source.read_bytes()
    source.write_text(json.dumps({"folders": [{"path": "A"}, {"path": tree["path"]}]}), encoding="utf8")
    result = window.observe(snapshot, window.capture(snapshot), target=str(active))
    assert result["observation"]["target"] == {
        "alias": "B", "status": "worktree", "worktree_ref": tree["worktree_ref"], "work_id": tree["work_id"]}
    assert not any(item["status"] == "new_candidate" for item in result["observation"]["changes"])
    assert len(result["projects"]) == 3 and runtime.request(status) == original
    assert not window.sync(dry_run=True)["admission_digest"]
    from aag.application.service import parallel_runtime

    empty = parallel_runtime("fresh", config_file=config).windows
    empty.setup(tmp_path / "A")
    preview = empty.sync(source="code-workspace", inventory=source, dry_run=True)
    assert not preview["admission_digest"]
    assert any(row.get("reason") == "work_context_required" for row in preview["projects"])
    source.write_text('{"folders":[{"path":"A"}]}', encoding="utf8")
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    current = window.selected()
    hidden = window.observe(current, window.capture(current), target=str(active))
    assert tree["worktree_ref"] not in str(hidden) and tree["work_id"] not in str(hidden)
    with pytest.raises(GovernanceError) as removed:
        runtime.request(dict(status, project_ref=refs["B"]))
    assert removed.value.code == "project_not_in_window"
    source.write_bytes(previous)
    window.sync(confirm=window.sync(dry_run=True)["selection_digest"])
    recovered = runtime.request(status)
    for key in ("work_id", "worktree_ref", "project_ref", "revision", "session_ref", "generation"):
        assert recovered["targets"][0]["context"][key] == original["targets"][0]["context"][key]


def test_shared_work_only_discloses_targets_and_links_in_the_selected_window(tmp_path, monkeypatch):
    from aag.application.service import Ecosystem
    from aag.interfaces.presentation import human

    full, refs, config = setup(tmp_path, multi=True)
    a, b = create(full, "SHARED", refs["A"], refs["B"])
    work = a["work_id"]
    owner = full.request(participant(b, "owner"))["session_ref"]
    full.request(request("claim", **binding(b), generation=0, session_ref=owner))
    visible = full.request(request("link", **binding(a), resources=["visible"]))
    full.request(request("link", **binding(a), resources=["hidden-dependency"], dependencies=[refs["B"]]))
    full.request(request("link", **binding(b), resources=["hidden-checkout"]))
    full.request(request("link", work_id=work, project_ref=refs["B"], resources=["hidden-project"]))

    def interrupted(*args, **kwargs):
        raise OSError("interrupted creation")

    monkeypatch.setattr(full.git, "create_worktree", interrupted)
    with pytest.raises(OSError, match="interrupted creation"):
        full.worktree("create", work, refs["Angular"], branch="feat/pending")

    status = request("status", work_id=work, session_ref=owner)
    before = full.request(status)
    original = {row["project_ref"]: row for row in before["targets"]}
    assert original[refs["B"]]["path"] == b["path"] and original[refs["B"]]["context"]
    assert original[refs["Angular"]]["reason"] == "registration_pending"
    assert len(before["links"]) == 4

    limited = Ecosystem("demo", config_file=config).parallel("editor")
    limited.windows.setup(tmp_path / "A")
    limited.windows.sync(source="registry")
    result = limited.request({**status, "window": "editor"})
    targets = {row["project_ref"]: row for row in result["targets"]}
    assert targets[refs["A"]]["context"]["window"] == "editor"
    for ref in (refs["B"], refs["Angular"]):
        assert targets[ref] == {"project_ref": ref, "next": "inspect", "reason": "project_not_in_window"}
    assert result["links"] == [visible]
    for table in (False, True):
        display = human(result, table)
        assert b["worktree_ref"] not in display and "hidden-" not in display
    assert not limited.request(request("sessions", window="editor", work_id=work))["writers"]
    limited.windows.bind_scope()
    focal = limited.request(dict(status, window="editor", project_ref=refs["A"]))
    assert focal["links"] == [visible] and len(focal["targets"]) == 1
    assert refs["B"] not in str(focal) and b["worktree_ref"] not in str(focal)
    assert full.request(request("sessions", work_id=work))["writers"][0]["worktree_ref"] == b["worktree_ref"]
    assert full.request(status) == before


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
    git_command = runtime.git._git
    measurements = {}

    def count_git(*args, **kwargs):
        measurements["git"] += 1
        return git_command(*args, **kwargs)

    def connect(*args, **kwargs):
        measurements["opens"] += 1
        db = original(*args, **kwargs)
        db.set_trace_callback(lambda _: measurements.update(queries=measurements["queries"] + 1))
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    monkeypatch.setattr(runtime.git, "_git", count_git)
    for steps, commands in (([request("list", reference="BUG-123"), status], 3), ([status], 3),
                            ([request("readiness", project_ref=refs["A"])], 2),
                            ([dict(status, project_ref=refs["A"])], 4)):
        measurements.update(opens=0, queries=0, calls=len(steps), git=0)
        start = time.perf_counter()
        results = [runtime.request(r) for r in steps]
        measurements["ms"] = round((time.perf_counter() - start) * 1000, 1)
        measurements["bytes"] = sum(len(json.dumps(r, ensure_ascii=False).encode()) for r in results)
        print("parallel", [r["action"] for r in steps], measurements)
        assert measurements["git"] == commands
        if steps[-1]["action"] == "status":
            assert results[-1]["targets"][0]["next"] == "claim"
