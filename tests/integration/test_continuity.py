"""Real SQLite workspaces and public continuation contracts, without accounts or IDEs."""

from __future__ import annotations

import asyncio
import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import redirect_stdout

import pytest
import test_consultations
import test_ecosystems
import test_service
import test_tasks
from test_plans import fact, plan, review

from aag.application.project import initialize
from aag.application.service import Ecosystem, GovernanceService
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_json
from aag.interfaces import cli

project = test_tasks.project
config = test_ecosystems.config
setup = test_consultations.setup


def test_cli_and_stdio_share_resolution_discovery_and_pending_references(config):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    root = str(config.parent / "a")
    common = ["--config", str(config), "--ecosystem", "dev"]

    def command(*args):
        with redirect_stdout(io.StringIO()) as stream:
            assert cli.main([*common, *args]) == 0
            return json.loads(stream.getvalue())

    resolved = command("project", "resolve", "--path", root)
    ref = resolved["project_ref"]
    service = Ecosystem("dev", config_file=config).service(ref)
    service.register_plan(plan())
    service.record_plan(fact(kind="progress", pending=["Check implementation"]))
    cases = [
        ("plan_list", {"query": "answer"}, ["plan", "list", "--query", "answer"]),
        ("plan_status", {"plan_id": "answer", "view": "resume"}, ["plan", "status", "answer", "--view", "resume"]),
        ("pending", {}, ["pending"]),
    ]
    expected = {op: command("--project", ref, *args) for op, _, args in cases}
    assert expected["plan_status"]["result"]["pending"] == ["Check implementation"]
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "aag", *common, "mcp"], cwd=str(config.parent),
        env={"PYTHONPATH": os.pathsep.join(sys.path), "PYTHONDONTWRITEBYTECODE": "1"},
    )

    async def compare(errlog):
        async with stdio_client(params, errlog=errlog) as streams, ClientSession(*streams) as client:
            await client.initialize()
            match = await client.call_tool("project_resolve", {"workspace": root})
            assert not match.isError and match.structuredContent == resolved
            for op, args, _ in cases:
                reply = await client.call_tool(op, {"project_ref": ref, **args})
                assert not reply.isError and reply.structuredContent == expected[op]

    # The SDK passes stderr to the child by file descriptor.
    with (config.parent / "mcp.stderr").open("w", encoding="utf-8") as stream:
        asyncio.run(compare(stream))


def test_resolve_explicit_registered_root_and_same_plan_id_in_two_projects(config):
    root = config.parent
    initialize(root / "b", "same-id")
    ecosystem = Ecosystem("dev", config_file=config)
    for name in (".", "a", str(root / "b" / "nested"), str(root / "missing"), str(root / "a" / ".." / "b")):
        with pytest.raises(GovernanceError):
            ecosystem.project_resolve(name)
    for name, alias in (("a", "api"), ("b", "web")):
        item = ecosystem.project_resolve(str(root / name))
        assert item["alias"] == alias and item["initialized"] and item["available"]
        assert str(root) not in str(item)
        assert item["project_ref"] in {p["project_ref"] for p in ecosystem.projects()["projects"]}
        ecosystem.service(item["project_ref"]).register_plan(plan(objective=alias))
    fresh = Ecosystem("dev", config_file=config)
    for item in fresh.projects()["projects"]:
        service = fresh.service(item["project_ref"])
        assert service.plan_list()["plans"][0]["objective"] == item["alias"]
        assert service.plan_status("answer", view="resume")["objective"] == item["alias"]
    previous = fresh.project_resolve(str(root / "a"))
    (root / "a").rename(root / "archived")
    (root / "a").mkdir()
    initialize(root / "a", "new")
    replacement = Ecosystem("dev", config_file=config)
    with pytest.raises(GovernanceError) as stale:
        replacement.service(previous["project_ref"])
    assert stale.value.code == "invalid_project_ref"
    with pytest.raises(GovernanceError) as mismatch:
        replacement.project_resolve(str(root / "a"))
    assert mismatch.value.code == "workspace_identity_mismatch"


@pytest.mark.parametrize("invalid", [{"limit": 0}, {"limit": 51}, {"limit": True}, {"after": "a/b"},
                                     {"query": "x" * 129}, {"query": None}, {"query": "\x00"}])
def test_invalid_search_is_rejected(project, invalid):
    with pytest.raises(GovernanceError):
        project.plan_list(**invalid)
    if "limit" in invalid:
        with pytest.raises(GovernanceError):
            project.pending(invalid["limit"])


def test_page_is_latest_literal_search_and_one_query_without_evidence_reads(project, monkeypatch):
    for plan_id in ("a", "B", "aa", "b"):
        project.register_plan(plan(plan_id=plan_id, objective="Ótimo %"))
    ref = project.register_plan(plan(plan_id="B", plan_revision=2, objective="new"))
    project.record_plan(fact(plan_id="a"))
    statements = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    def unexpected(*args):
        pytest.fail("Discovery must not read evidence")

    monkeypatch.setattr(sqlite3, "connect", traced)
    monkeypatch.setattr(project._operations, "observe", unexpected)
    page = project.plan_list(limit=2)
    assert len([s for s in statements if " FROM plans " in s]) == 1
    assert not any("FROM plan_records" in s for s in statements)
    assert page["plans"][0] == {**ref, "objective": "new"}
    assert page["next_after"] == "a"
    project.register_plan(plan(plan_id="A"))
    rest = project.plan_list(limit=2, after=page["next_after"])
    assert [item["plan_id"] for item in rest["plans"]] == ["aa", "b"]
    assert rest["next_after"] is None
    assert [p["plan_id"] for p in project.plan_list("ÓTIMO %")["plans"]] == ["a", "aa", "b"]
    assert [p["plan_id"] for p in project.plan_list("b")["plans"]] == ["B", "b"]
    assert project.plan_list("absent")["plans"] == []
    assert all("tasks" not in item for item in page["plans"])


def test_plan_page_does_not_project_tampered_revision(project):
    project.register_plan(plan())
    with sqlite3.connect(project.store.database) as db:
        db.execute("UPDATE plans SET plan_digest = ?", ("0" * 64,))
    with pytest.raises(GovernanceError) as mismatch:
        project.plan_list()
    assert mismatch.value.code == "stored_plan_mismatch"


def test_resume_in_a_fresh_process_and_invalidation(project):
    project.register_plan(plan(open_decisions=["Choose target"]))
    project.record_plan(fact(kind="progress", pending=["Confirm scope"]))
    result = subprocess.run([
        sys.executable, "-c", "import json,sys; from pathlib import Path; "
        "from aag.application.service import GovernanceService; "
        "s=GovernanceService(Path(sys.argv[1]),Path(sys.argv[2])); "
        "print(json.dumps(s.plan_status(s.plan_list()['plans'][0]['plan_id'],view='resume')))",
        str(project.workspace), str(project.paths.state.parent),
    ], cwd=project.workspace.parent, env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        check=True, capture_output=True, timeout=30)
    resumed = json.loads(result.stdout)
    assert resumed["pending"] == ["Confirm scope"] and resumed["version"] == 1
    assert resumed["open_decisions"] == ["Choose target"]
    assert resumed["task"] == plan()["tasks"][0]
    assert resumed["authority"] == "guidance_only"
    implementation = project.record_plan(fact(1))
    project.record_plan(review(implementation, 2, verdict="CHANGES_REQUESTED", findings=["Wrong answer"]))
    attention = project.plan_status("answer", view="resume")
    assert attention["pending"] == []
    assert attention["review_refs"][0]["findings"] == 1
    assert attention["review_refs"][0]["independence"] == "unverified"
    project.record_plan(review(implementation, 3))
    done = project.plan_status("answer", view="resume")
    assert done["resume_state"] == "reported" and done["next_task_id"] is None
    (project.workspace / "answer.txt").write_text("another version", encoding="utf-8")
    stale = project.plan_status("answer", view="resume")
    assert stale["evidence"]["state"] == "stale"
    assert not stale["review_refs"][0]["current"]
    project.register_plan(plan(plan_revision=2))
    old = project.plan_status("answer", plan_revision=1, view="resume")
    assert old["resume_state"] == "superseded" and old["task"] is None


def test_resume_reuses_full_election_and_cas(project, monkeypatch):
    tasks = [dict(plan()["tasks"][0], task_id=f"task{i}") for i in range(16)]
    tasks[1]["depends_on"] = ["task0"]
    project.register_plan(plan(tasks=tasks))
    receipt = project.record_plan(fact(task_id="task0"))
    project.record_plan(review(receipt, task_id="task0"))
    full, resume = project.plan_status("answer"), project.plan_status("answer", view="resume")
    assert full["next_task_id"] == resume["next_task_id"] == "task1"
    assert resume["task"]["depends_on"] == ["task0"]
    assert len(canonical_json(resume)) < len(canonical_json(full))
    writer = GovernanceService(project.workspace, project.paths.state.parent)
    observe = project._operations.observe

    def revise(paths):
        manifest = observe(paths)
        writer.register_plan(plan(plan_revision=2))
        return manifest

    monkeypatch.setattr(project._operations, "observe", revise)
    with pytest.raises(GovernanceError) as changed:
        project.plan_status("answer", view="resume")
    assert changed.value.code == "revision_conflict"


@pytest.mark.parametrize("verdict,state", [
    ("CHANGES_REQUESTED", "changes_requested"), ("INCONCLUSIVE", "inconclusive"),
])
def test_pending_review_survives_empty_progress(project, verdict, state):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    project.record_plan(review(implementation, verdict=verdict, findings=["Needs attention"]))
    project.record_plan(fact(2, "progress", pending=[]))
    assert project.plan_status("answer")["tasks"][0]["state"] == state
    assert [item["record_id"] for item in project.pending()["items"]] == ["fact-1"]


def test_pending_progress_survives_passing_review(project):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    project.record_plan(fact(1, "progress", pending=["Confirm scope"]))
    project.record_plan(review(implementation, 2))
    assert project.plan_status("answer")["tasks"][0]["state"] == "pending"
    assert [item["record_id"] for item in project.pending()["items"]] == ["fact-1"]


def test_pending_reports_both_kinds_until_each_is_superseded(project):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    project.record_plan(review(implementation, record_id="z", verdict="CHANGES_REQUESTED",
                               findings=["Correct this"]))
    project.record_plan(fact(2, "progress", pending=["Confirm scope"]))

    def ids():
        return [item["record_id"] for item in project.pending()["items"]]

    assert ids() == ["z", "fact-2"]
    first = project.pending(limit=1)
    both = project.pending(limit=2)
    assert first["items"] == both["items"][:1]
    assert first["has_more"] and not both["has_more"]
    project.record_plan(review(implementation, 3, verdict="INCONCLUSIVE"))
    assert ids() == ["fact-2", "fact-3"]
    project.record_plan(fact(4, "progress", pending=["New note"]))
    assert ids() == ["fact-3", "fact-4"]
    project.record_plan(review(implementation, 5))
    assert ids() == ["fact-4"]
    project.record_plan(fact(6, "progress", pending=[]))
    assert ids() == []


@pytest.mark.parametrize("mismatch", [{"binding_digest": "0" * 64}, {"implementation_id": "other"}])
def test_pending_requires_both_implementation_id_and_digest(project, mismatch):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    # Simulate a stored review from a different observation. The normal application
    # API rejects mismatched receipts before append.
    record = review(implementation, verdict="INCONCLUSIVE", **mismatch)
    project.store.append_plan_record(record, {"binding_digest": record["binding_digest"]})
    assert project.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    assert project.pending()["items"] == []


def test_pending_new_implementation_and_revision_preserve_history(project):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    project.record_plan(fact(1, "progress", pending=["Follow up"]))
    project.record_plan(review(implementation, 2, verdict="INCONCLUSIVE"))
    assert len(project.pending()["items"]) == 2
    project.record_plan(fact(3))
    assert project.pending()["items"] == []
    assert project.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    project.record_plan(fact(4, "progress", pending=["Inspect"]))
    assert project.pending()["items"][0]["record_id"] == "fact-4"
    project.register_plan(plan(plan_revision=2))
    assert project.pending()["items"] == []
    history = project.plan_status("answer", 1, record_id="fact-2")
    assert not history["record_current"] and history["record"]["verdict"] == "INCONCLUSIVE"
    project.record_plan(fact(0, "progress", plan_revision=2, pending=["Other revision"]))
    assert [item["plan_revision"] for item in project.pending()["items"]] == [2]


def test_pending_is_local_ordered_and_never_revalidates_evidence(config, monkeypatch):
    initialize(config.parent / "b", "second")
    ecosystem = Ecosystem("dev", config_file=config)
    services = [ecosystem.service(item["project_ref"]) for item in ecosystem.projects()["projects"]]
    for service in services:
        service.register_plan(plan())
    services[0].record_plan(fact(kind="progress", pending=["Sensitive details"]))
    assert services[1].pending()["items"] == []
    (services[0].workspace / "answer.txt").write_bytes(b"initial")
    tasks = [dict(plan()["tasks"][0], task_id=task) for task in ("z", "a")]
    services[0].register_plan(plan(plan_id="A", tasks=tasks))
    implementation = services[0].record_plan(fact(plan_id="A", task_id="z"))
    services[0].record_plan(review(implementation, plan_id="A", task_id="z", verdict="INCONCLUSIVE"))
    services[0].record_plan(fact(2, "progress", plan_id="A", task_id="a", pending=["Inspect"]))
    (services[0].workspace / "answer.txt").write_bytes(b"changed")

    queries = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_trace_callback(queries.append)
        return conn

    def unexpected(*args):
        pytest.fail("A historical lookup must not observe current files")

    monkeypatch.setattr(sqlite3, "connect", traced)
    monkeypatch.setattr(services[0]._operations, "observe", unexpected)
    report = services[0].pending()
    assert len([q for q in queries if "FROM plan_records" in q]) == 1
    assert report["validity"] == "historical" and "Sensitive details" not in str(report)
    assert [(item["plan_id"], item["task_id"]) for item in report["items"]] == [
        ("A", "a"), ("A", "z"), ("answer", "fix"),
    ]
    page = services[0].pending(2)
    assert page["has_more"] and page["items"] == report["items"][:2]


def test_compact_preserves_pending_authority_failure_and_uncertainty(project):
    prepared = project.prepare_task(test_tasks.task_payload())
    scope = ["answer.txt", "check.py", "dependency.txt"]
    task = dict(plan()["tasks"][0], scope=scope, bounded_change={
        name: prepared[name] for name in ("task_id", "proposal_revision", "proposal_digest")
    })
    project.register_plan(plan(tasks=[task], scope=scope))
    project.record_plan(fact(kind="progress", pending=["Await operator"]))
    resume = project.plan_status("answer", view="resume")
    assert resume["resume_state"] == "blocked"
    assert resume["evidence"]["bounded_status"] == "pending_approval"
    assert project.pending()["items"][-1]["record_id"] == "fact-0"
    compact = project.task_status("fix-answer", 1, view="compact")
    assert not compact["approval_recorded"] and not compact["completion_recorded"]
    assert "task_not_approved" in compact["current_verification"]["reasons"]
    assert len(canonical_json(compact)) < len(canonical_json(prepared))
    assert (project.workspace / "answer.txt").read_bytes() == b"before"
    run = project.prepare(test_service.request())
    assert project.pending(limit=1)["has_more"]
    assert [item["kind"] for item in project.pending()["items"]] == ["run", "task", "plan_record"]
    ready = project.approve(run["run_id"], run["request_digest"])
    started = project.store.advance(run["run_id"], ready["revision"], "running")
    assert project.pending(1)["items"][0]["status"] == "running"
    project.store.advance(run["run_id"], started["revision"], "needs_reconciliation",
                          result={"schema_version": "1", "outcome": "unknown", "reason": "interrupted"})
    item = project.pending(1)["items"][0]
    assert item["status"] == "needs_reconciliation" and item["run_id"] == run["run_id"]
    short = project.status(run["run_id"], view="compact")
    assert short["status"] == "needs_reconciliation" and short["result"]["reason"] == "interrupted"
    assert short["details"]["view"] == "full"
    assert len(canonical_json(short)) < len(canonical_json(project.status(run["run_id"])))
    assert project.pending()["validity"] == "historical"


def test_compact_task_retains_failed_check_and_reasons(project):
    (project.workspace / "check.py").write_text("raise SystemExit(7)\n", encoding="utf-8")
    test_tasks.approved(project)
    full = project.execute_task("fix-answer", 1)
    compact = project.task_status("fix-answer", 1, view="compact")
    assert compact["status"] == "failed"
    assert compact["current_verification"]["reasons"] == full["current_verification"]["reasons"]
    failed = compact["runs"][1]["run"]
    assert failed["status"] == "failed" and failed["result"]["checks"][0]["exit_code"] == 7


def test_interrupted_task_is_a_reference_and_never_auto_completed(project, monkeypatch):
    test_tasks.approved(project)

    def crash(*args, **kwargs):
        raise OSError("interrupted")

    monkeypatch.setattr(project.store, "record_task_completion", crash)
    with pytest.raises(OSError, match="interrupted"):
        project.execute_task("fix-answer", 1)
    reopened = GovernanceService(project.workspace, project.paths.state.parent)
    assert reopened.pending()["items"] == [{
        "kind": "task", "status": "completion_missing", "task_id": "fix-answer", "proposal_revision": 1,
    }]
    assert reopened.task_status("fix-answer", 1)["completion"] is None
    assert (project.workspace / "executions.txt").read_bytes() == b"x"


def test_compact_knowledge_keeps_consultative_limits_without_repeating_query(setup):
    service = setup["service"]
    run_id = test_consultations.approved(setup)["run_id"]
    service.execute_consultation(run_id)
    short = service.consultation_status(run_id, view="compact")
    full = service.consultation_status(run_id)
    assert short["consultation"]["analysis"]["gaps"] == full["consultation"]["analysis"]["gaps"]
    assert short["consultation"]["analysis"]["semantic_support"] == "not_evaluated"
    assert short["consultation"]["authority"] == "consultative_only"
    assert short["consultation"]["current_verification"]["valid"]
    assert setup["query"]["question"] not in str(short)
    assert len(canonical_json(short)) < len(canonical_json(full))
    assert len(setup["provider"].calls) == 1


def test_discovery_contracts_refuse_unexpected_authority(project, config):
    project.register_plan(plan())
    resolution = Ecosystem("dev", config_file=config).project_resolve(str(config.parent / "a"))
    for kind, report in (
        ("plan_list", project.plan_list()), ("pending", project.pending()),
        ("project_resolution", resolution), ("plan_resume", project.plan_status("answer", view="resume")),
    ):
        with pytest.raises(GovernanceError):
            validate(kind, {**report, "approval": True})
    with pytest.raises(GovernanceError):
        project.plan_status("answer", view="resume", task_id="fix")
    with pytest.raises(GovernanceError):
        project.status("missing", view="unknown")
