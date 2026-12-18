"""Disposable scenarios. Fixture reports test the protocol, not the quality of a model."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from test_ecosystem_plans import A, B, artifact, link, target
from test_ecosystem_plans import services as services
from test_modules import EXAMPLE, FLOW, PROMPT, REVIEWER, apply, install
from test_modules import service as service
from test_onboarding import session as session
from test_parallel_scenario import binding, participant, request, reserved, server, setup
from test_parallel_worktrees import git
from test_plans import fact, plan, review
from test_plans import project as project

from aag.application.ecosystem_plans import ecosystem_plan_status
from aag.application.portability import transfer_plan
from aag.application.service import Ecosystem, GovernanceService
from aag.domain.errors import GovernanceError


def required():
    data = plan()
    data["tasks"][0]["review_requirement"] = {"schema_version": "1", "independence": "required"}
    return data


def assignment(**changes):
    return dict({"schema_version": "1", "request_id": "check1", "role": "review",
                 "objective": "Check the implementation against the contract", "scope": ["answer.txt"],
                 "constraints": ["Read only"], "acceptance": ["Double each integer"],
                 "skills": ["code-review"], "limitations": [], "plan": {
                     "plan_id": "answer", "plan_revision": 1, "task_id": "fix"}}, **changes)


def report(context, **changes):
    implementation = context["implementation"]
    return dict({"schema_version": "1", "request_id": context["request"]["request_id"],
                 "context_digest": context["context_digest"], "record_id": "verdict",
                 "scope": ["answer.txt"], "scope_digest": context["scope_digest"], "task_id": "fix",
                 "implementation": implementation, "head": context.get("git", {}).get("head"),
                 "role": "review", "state": "complete", "summary": "Reviewed against the signed-off scope",
                 "origin": "native_subagent", "source": "agent_report", "findings": [],
                 "tests": ["Check an integer example"], "limitations": ["Offline example"],
                 "evidence": [implementation["record_id"]], "verdict": "PASS"}, **changes)


def test_onboarding_uses_same_selection_without_changing_host_profile(session):
    run, publish, _, workspace, tools = session
    flags = ["--module-profile", "custom", "--module", REVIEWER]
    proposal = run("plan", *flags)
    assert proposal["profile"] == "default" and proposal["modules"]["enabled"] == {"aag-reviewer": REVIEWER}
    assert "modules" not in proposal["capabilities"] and not tools.exists()
    result = publish(proposal, *flags)
    assert result["status"] == "applied"
    local = GovernanceService(workspace, config_file=tools / "config/config.toml")
    assert local.modules().read("aag-reviewer")["reference"] == REVIEWER
    again = run("plan", *flags)
    assert again["modules"] == proposal["modules"]
    assert publish(again, *flags)["status"] == "unchanged"
    run("rollback", "--authorize", "--run-id", result["run_id"])
    assert not (tools / "config/config.toml").exists()
    selection, = (row for row in proposal["changes"] if row["kind"] == "selection")
    assert not Path(selection["path"]).exists()


def test_scenario_a_modularity(tmp_path):
    runtime, refs, config = setup(tmp_path)
    local = runtime.windows.local(runtime.windows.selected(), refs["A"])
    personal = local.workspace / "personal.md"
    personal.write_bytes(b"keep")
    settings = config.read_bytes()
    assert local.modules().read()["profile"] == "essential"
    before = runtime.request(request("list"))
    assert not before["items"]
    apply(local, "enable", profile="custom", selectors=[REVIEWER, FLOW, PROMPT])
    local.register_plan(required())
    for index, origin in enumerate(("native_subagent", "other_session")):
        if index:
            apply(local, "disable", selectors=["aag-agents"])
            with pytest.raises(GovernanceError):
                local.modules().read("aag-reviewer")
        (local.workspace / "answer.txt").write_bytes(f"revision {index}".encode())
        current = local.record_plan(fact(index * 2))
        local.record_plan(review(current, index * 2 + 1, origin=origin))
        status = local.plan_status("answer", record_id=f"fact-{index * 2 + 1}")
        assert status["review_provenance"]["origin"] == origin
        assert status["tasks"][0]["state"] == "review_pending"
    root = shutil.copytree(EXAMPLE, tmp_path / "approved")
    install(local, root)
    apply(local, "enable", selectors=["team-java/java-review"], replace=REVIEWER)
    assert local.modules().read("aag-reviewer")["body"]["id"] == "java-review"
    (root / "java-review.json").write_bytes(b"{}")
    with pytest.raises(GovernanceError) as changed:
        local.modules().read("aag-reviewer")
    assert changed.value.code == "module_changed"
    assert local.modules().read("feature")["body"]["steps"]
    assert "text" in local.modules().read("prepare-implementation", {"objective": "fix", "project": "A"})
    apply(local, "enable", profile="essential")
    assert local.modules().read()["enabled"] == []
    assert not local.plan_status("answer", record_id="fact-1")["record_current"]
    assert personal.read_bytes() == b"keep" and config.read_bytes() == settings
    assert runtime.request(request("list")) == before


def test_scenario_b_concurrent_review_artifact_and_restart(tmp_path):
    runtime, config, claimed = reserved(tmp_path)
    writer = claimed["context"]
    owner = runtime.route(writer)
    apply(owner, "enable", selectors=[REVIEWER], host=["codex"])
    owner.register_plan(required())
    path = owner.workspace / "answer.txt"
    path.write_bytes(b"def double(n): return n + n + 1\n")
    owner.record_plan(fact())
    context = owner.delegation().prepare(assignment())
    assert "n + n" not in str(context) and "session_ref" not in str(context)
    assert context["handoff"]["work_id"] == writer["work_id"]
    reader = runtime.request(participant(writer, "audit", "review"))["session_ref"]
    view = request("status", work_id=writer["work_id"], session_ref=reader)
    route = runtime.request(view)["targets"][0]["context"]
    reviewer = runtime.route(route)
    assert reviewer.delegation().read(context, "record/fact-0")["data"]["kind"] == "implementation"
    with pytest.raises(GovernanceError) as denied:
        reviewer.record_plan(fact(1))
    assert denied.value.code == "writer_required"
    finding = dict(severity="high", path="answer.txt", line=1, description="double(0) returns 1")
    old = report(context, verdict="CHANGES_REQUESTED", findings=[finding])
    receipt = owner.delegation().submit(context, old)
    assert owner.plan_status("answer", record_id="verdict")["record"]["findings"][0].startswith("high answer.txt:1")
    path.write_bytes(b"def double(n): return n + n\n")
    owner.record_plan(fact(2))
    assert owner.delegation().submit(context, old) == receipt
    assert not owner.plan_status("answer", record_id="verdict")["record_current"]
    with pytest.raises(GovernanceError):
        reviewer.delegation().verify(context)
    fresh = owner.delegation().prepare(assignment(request_id="check2"))
    portable = json.loads(json.dumps(fresh))
    restarted = Ecosystem("demo", config_file=config).parallel("idea")
    assert restarted.route(route).delegation().verify(portable)["status"] == "current"
    apply(owner, "disable", selectors=["aag-agents"])
    new = report(portable, record_id="second", origin="other_session")
    owner.delegation().submit(portable, new)
    final = owner.plan_status("answer", record_id="second")
    assert final["record_current"] and final["record"]["implementation_id"] == "fact-2"
    assert final["review_provenance"]["independence"] == "unverified"
    assert final["tasks"][0]["state"] == "review_pending"
    runtime.request(request("release", **binding(writer), session_ref=writer["session_ref"],
                            generation=writer["generation"]))
    with pytest.raises(GovernanceError) as outdated:
        reviewer.delegation().verify(portable)
    assert outdated.value.code == "reservation_stale"


@pytest.mark.parametrize("origin", ["self_review", "other_session", "native_subagent", "external", "unspecified"])
def test_review_operator_receipt_is_exact_and_legacy_views_are_conservative(service, tmp_path, origin):
    path = service.workspace / "answer.txt"
    path.write_bytes(b"42")
    config = tmp_path / "operator.toml"
    config.write_bytes(b"")
    local = GovernanceService(service.workspace, tmp_path / "state", config)
    data = required()
    for key, parent in (("middle", "fix"), ("end", "middle")):
        data["tasks"].append(dict(plan()["tasks"][0], task_id=key, depends_on=[parent]))
    local.register_plan(data)
    first = local.record_plan(fact())
    local.record_plan(review(first, origin=origin))
    before = local.plan_status("answer", record_id="fact-1")["review_provenance"]
    assert before["current"] and before["independence"] == "unverified"
    assert local.plan_status("answer", view="resume")["task"]["task_id"] == "fix"
    assert local.plan_status("answer", view="guidance")["available_task_ids"] == ["fix"]
    assert "review_pending" in local.plan_status("answer", view="handoff")["pending"]
    assert local.pending()["items"][0]["record_id"] == "fact-1"
    config.write_text('[review_confirmations]\n' + before["review_digest"] + ' = "receipt-1"\n', encoding="utf-8")
    corroborated = origin not in ("self_review", "unspecified")
    detail = local.plan_status("answer", record_id="fact-1")
    assert (detail["tasks"][0]["state"] == "reported") == corroborated
    assert bool(detail["review_provenance"]["receipt"]) == corroborated
    assert bool(local.pending()["items"]) == (not corroborated)
    assert local.plan_status("answer", task_id="fix", view="guidance")["evidence"]["review"]["independence"] == "unverified"
    path.write_bytes(b"43")
    assert not local.plan_status("answer", record_id="fact-1")["review_provenance"]["current"]
    local.record_plan(fact(2))
    assert local.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    assert local.pending()["items"][0]["record_id"] == "fact-2"
    assert not local.plan_status("answer", record_id="fact-1")["record_current"]


def test_independence_blocks_ecosystem_and_survives_transfer(services):
    a, b, c = services.values()
    shared = artifact([link(A, a, required()), link(B, b, plan())],
                      dependencies=[{"task": target(B), "depends_on": target(A)}])
    a.record_plan(review(a.record_plan(fact()), origin="native_subagent"))
    assert ecosystem_plan_status("demo", shared, services.__getitem__)["ready_tasks"] == [target(A)]
    transfer_plan(a, c, "answer", 1)
    c.record_plan(review(c.record_plan(fact()), origin="self_review"))
    assert c.plan_status("answer", view="resume")["evidence"]["state"] == "review_pending"


def test_clean_context_mismatch_and_result_ordering(service, tmp_path):
    (service.workspace / "answer.txt").write_bytes(b"x")
    d = service.delegation()
    simple = assignment(role="planning")
    del simple["plan"]
    assert "handoff" not in d.prepare(simple)
    service.register_plan(required())
    service.record_plan(fact())
    context = d.prepare(assignment())
    assert d.read(context, "decision/0")["data"]["decision"] == "Keep the API"
    assert "text" in d.read(context, "skill/code-review")["data"]
    for detail in ["record/missing", "decision/8", "skill/planning", "skill/../secret"]:
        with pytest.raises(GovernanceError):
            d.read(context, detail)
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(GovernanceError):
        GovernanceService(other, tmp_path / "state").delegation().verify(context)
    result = report(context)
    for update in ({"scope": ["other"]}, {"context_digest": "a"*64}, {"task_id": "other"},
                   {"implementation": dict(context["implementation"], record_id="fake")},
                   {"evidence": ["other"]}, {"source": "runtime_observation"}):
        with pytest.raises(GovernanceError):
            d.submit(context, dict(result, **update))
    assert d.consolidate(context, [result, result])["duplicates"] == 1
    conflict = dict(result, summary="disagree", verdict="INCONCLUSIVE")
    comparison = d.consolidate(context, [result, conflict])
    assert comparison == d.consolidate(context, [conflict, result])
    assert comparison["status"] == "conflict" and len(comparison["reports"]) == 2
    assert d.submit(context, result) == d.submit(context, result)
    with pytest.raises(GovernanceError):
        d.submit(context, conflict)
    with pytest.raises(GovernanceError):
        d.submit(context, dict(result, record_id="late"))
    for state in ("partial", "cancelled"):
        new = d.prepare(assignment(request_id=state))
        incomplete = report(new, state=state, record_id=state)
        del incomplete["verdict"]
        d.submit(new, incomplete)
        assert service.plan_status("answer")["tasks"][0]["state"] == "pending"


def test_branch_manifest_and_revision_invalidation(tmp_path):
    runtime, refs, _ = setup(tmp_path)
    local = runtime.windows.local(runtime.windows.selected(), refs["A"])
    local.register_plan(plan())
    local.record_plan(fact())
    d = local.delegation()
    for change in ("branch", "head", "manifest", "revision"):
        ctx = d.prepare(assignment())
        if change == "branch":
            git(local.workspace, "switch", "-c", "topic")
        elif change == "head":
            git(local.workspace, "commit", "--allow-empty", "-m", "revision")
        elif change == "manifest":
            with (local.workspace / ".aag/project.yaml").open("ab") as f:
                f.write(b"\n# changed")
        else:
            local.register_plan(plan(plan_revision=2))
        with pytest.raises(GovernanceError):
            d.verify(ctx)


def test_modules_real_stdio_authorized_progressive_read(tmp_path):
    pytest.importorskip("mcp")
    runtime, refs, config = setup(tmp_path)
    snapshot = runtime.windows.selected()
    route = runtime.windows.inventory(snapshot)["projects"][0]["context"]
    local = runtime.route(route)
    apply(local, "enable", selectors=[REVIEWER])
    local.register_plan(plan())
    local.record_plan(fact())
    ctx = local.delegation().prepare(assignment())
    config.write_text(config.read_text(encoding="utf-8").replace("['operations'", "['modules','operations'"),
                      encoding="utf-8")

    async def scenario():
        inputs = dict(project_ref=refs["A"], work_context=route)
        async with server(config) as call:
            catalog = (await call("module_read", **inputs))["result"]
            assert "trigger" not in str(catalog) and "available" not in catalog
            selection = catalog["selection"]
            current = dict(resource="aag-reviewer", selection_id=selection, **inputs)
            assert (await call("module_read", **current))["result"]["loaded"] == [REVIEWER]
            assert "data" in (await call("module_read", context=ctx, detail="record/fact-0", **inputs))["result"]
        async with server(config) as call:
            await call("module_read", "module_selection_changed", **current)
            listed = (await call("module_read", **inputs))["result"]
            apply(local, "enable", profile="essential")
            await call("module_read", "module_selection_changed",
                       resource="aag-reviewer", selection_id=listed["selection"], **inputs)

    asyncio.run(scenario())

def test_strict_review_invalidation_by_identical_commit_tree(tmp_path):
    runtime, refs, _ = setup(tmp_path)
    owner = runtime.windows.local(runtime.windows.selected(), refs["A"])
    owner.register_plan(required())
    owner.record_plan(review(owner.record_plan(fact())))
    assert owner.plan_status("answer", record_id="fact-1")["record_current"]
    git(owner.workspace, "commit", "--allow-empty", "-m", "new revision")
    assert not owner.plan_status("answer", record_id="fact-1")["record_current"]
    assert owner.plan_status("answer")["tasks"][0]["state"] == "stale"


def test_delegated_implementation_and_missing_review_cannot_grant_authority(service):
    (service.workspace / "answer.txt").write_bytes(b"example")
    service.register_plan(required())
    delegate = service.delegation()
    with pytest.raises(GovernanceError):
        delegate.prepare(assignment())
    context = delegate.prepare(assignment(role="implementation"))
    result = {"schema_version": "1", "request_id": "check1", "context_digest": context["context_digest"],
              "record_id": "implementation", "role": "implementation", "state": "complete",
              "scope": ["answer.txt"], "scope_digest": context["scope_digest"], "task_id": "fix",
              "summary": "Prepared", "origin": "other_session", "source": "host_observation",
              "findings": [], "tests": [], "limitations": [], "evidence": []}
    assert delegate.submit(context, result)["position"] == 1
    assert service.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    with pytest.raises(GovernanceError):
        delegate.submit(context, dict(result, independent=True))


def test_reserved_agent_publication_is_writer_only(tmp_path, capsys):
    from test_parallel_scenario import create

    from aag.interfaces.cli import main

    runtime, config, claimed = reserved(tmp_path)
    context = claimed["context"]
    writer = runtime.route(context)
    session = runtime.request(participant(context, "audit", "review"))["session_ref"]
    view = runtime.request(request("status", work_id=context["work_id"], session_ref=session))
    reader = runtime.route(view["targets"][0]["context"])
    target = writer.workspace / ".codex/agents/aag-reviewer.toml"
    options = dict(selectors=[REVIEWER], host=["codex"])

    def rejected(svc, action, code="writer_required", **args):
        preview = svc.modules("project").change(action, **args)
        with pytest.raises(GovernanceError) as denied:
            svc.modules("project").change(action, confirm=preview["plan_digest"], **args)
        assert denied.value.code == code

    rejected(reader, "enable", **options)
    assert not target.exists() and writer.modules().read()["source"] == "default"
    flags = ["modules", "enable", "--scope", "project", "--host", "codex", REVIEWER]
    direct = ["--config", str(config), "--workspace", str(writer.workspace), *flags]
    assert main(direct) == 0
    digest = json.loads(capsys.readouterr().out)["plan_digest"]
    assert main([*direct, "--confirm", digest]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "work_context_required"
    assert not target.exists()
    file = tmp_path / "writer.json"
    file.write_bytes(json.dumps(context).encode())
    routed = ["--config", str(config), "--ecosystem", "demo", "--work-context", str(file), *flags]
    assert main(routed) == 0
    digest = json.loads(capsys.readouterr().out)["plan_digest"]
    assert main([*routed, "--confirm", digest]) == 0
    run = json.loads(capsys.readouterr().out)["run_id"]
    contents = target.read_bytes()
    rejected(reader, "disable", selectors=[REVIEWER])
    rejected(reader, "enable", profile="specialists")
    rejected(reader, "rollback", run_id=run)
    assert target.read_bytes() == contents and reader.modules().read("aag-reviewer")
    assert not (target.parent / "aag-architect.toml").exists()
    removed = apply(writer, "disable", selectors=[REVIEWER])
    rejected(reader, "rollback", run_id=removed["run_id"])
    assert not target.exists()
    apply(writer, "rollback", run_id=removed["run_id"])
    assert target.read_bytes() == contents
    other, = create(runtime, "OTHER", context["project_ref"])
    foreign = GovernanceService(Path(other["path"]), config_file=config)
    with pytest.raises(GovernanceError) as wrong:
        foreign.modules("project").change("rollback", run_id=run)
    assert wrong.value.code == "onboarding_run_mismatch"
    assert not (foreign.workspace / target.relative_to(writer.workspace)).exists()
    apply(reader, "enable", scope="user", selectors=[FLOW])
    assert target.read_bytes() == contents


@pytest.mark.parametrize("transition", ["expired", "released", "reassigned"])
def test_agent_preview_does_not_freeze_writer(tmp_path, transition):
    runtime, _, claimed = reserved(tmp_path)
    context = claimed["context"]
    svc = runtime.route(context)
    options = dict(selectors=[REVIEWER], host=["codex"])
    preview = svc.modules("project").change("enable", **options)
    if transition == "expired":
        runtime.clock = lambda: 4_000_000_000
    else:
        runtime.request(request("release", **binding(context), generation=1, session_ref=context["session_ref"]))
        if transition == "reassigned":
            new = runtime.request(participant(context, "new"))["session_ref"]
            runtime.request(request("claim", **binding(context), session_ref=new, generation=2))
    with pytest.raises(GovernanceError) as stale:
        svc.modules("project").change("enable", confirm=preview["plan_digest"], **options)
    assert stale.value.code == ("reservation_expired" if transition == "expired" else "reservation_stale")
    assert not Path(preview["hosts"][0]["path"]).exists()
    assert svc.modules().read()["source"] == "default"


def test_agent_write_cannot_escape_task_scope(tmp_path):
    from test_parallel_scenario import scoped_claims

    runtime, _, _, claims, _ = scoped_claims(tmp_path)
    owner = runtime.route(runtime.request(claims[0])["context"])
    apply(owner, "enable", selectors=[FLOW])
    with pytest.raises(GovernanceError) as error:
        apply(owner, "enable", selectors=[REVIEWER], host=["codex"])
    assert error.value.code == "reservation_task_mismatch"
    assert [row["reference"] for row in owner.modules().read()["enabled"]] == [FLOW]


def stale_review(local):
    from aag.domain.delegation import plan_fact

    local.register_plan(plan())
    implementation = local.record_plan(fact())
    context = local.delegation().prepare(assignment())
    result = report(context)
    local.record_plan(review(implementation, verdict="CHANGES_REQUESTED", findings=["Fix answer.txt"]))
    with pytest.raises(GovernanceError) as stale:
        local.delegation().submit(context, result)
    assert stale.value.code == "delegation_stale"
    return dict(plan_fact(context, result), expected_version=2)


def test_public_record_cannot_repackage_delegation(service, tmp_path, capsys):
    from aag.interfaces.cli import main

    (service.workspace / "answer.txt").write_bytes(b"42")
    record = stale_review(service)
    file = tmp_path / "record.json"
    file.write_bytes(json.dumps(record).encode())
    args = ["--workspace", str(service.workspace), "--runtime-dir", str(tmp_path / "state")]
    assert main([*args, "plan", "record", "--file", str(file)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_contract"
    for patch in ({}, {"context_digest": "0" * 64, "result_digest": "1" * 64}, {"evidence": ["missing"]}):
        with pytest.raises(GovernanceError) as denied:
            service.record_plan(dict(record, delegation={**record["delegation"], **patch}))
        assert denied.value.code == "invalid_contract"
    assert service.plan_status("answer")["tasks"][0]["state"] == "changes_requested"
    manual = {k: v for k, v in record.items() if k != "delegation"}
    assert service.record_plan(manual)["position"] == 3
    assert "delegation" not in service.plan_status("answer", record_id="verdict")["record"]


def test_public_record_rejects_delegation_stdio(tmp_path):
    pytest.importorskip("mcp")
    runtime, refs, config = setup(tmp_path)
    route = runtime.windows.inventory(runtime.windows.selected())["projects"][0]["context"]
    local = runtime.route(route)
    record = stale_review(local)

    async def send():
        inputs = dict(project_ref=refs["A"], work_context=route)
        async with server(config) as call:
            await call("plan_record", "invalid_contract", record=record, **inputs)
            current = (await call("plan_status", plan_id="answer", **inputs))["result"]
            assert current["version"] == 2 and current["tasks"][0]["state"] == "changes_requested"

    asyncio.run(send())


def test_delegation_rejects_foreign_evidence_and_replaced_implementation(service):
    (service.workspace / "answer.txt").write_bytes(b"42")
    data = required()
    data["tasks"].append(dict(data["tasks"][0], task_id="second"))
    service.register_plan(data)
    service.record_plan(fact())
    service.record_plan(fact(1, task_id="second"))
    delegate = service.delegation()
    context = delegate.prepare(assignment())
    with pytest.raises(GovernanceError) as foreign:
        delegate.submit(context, report(context, evidence=["fact-0", "fact-1"]))
    assert foreign.value.code == "delegation_reference"
    service.record_plan(fact(2))
    with pytest.raises(GovernanceError) as stale:
        delegate.submit(context, report(context))
    assert stale.value.code == "delegation_stale"
    current = delegate.prepare(assignment())
    assert delegate.submit(current, report(current)) == delegate.submit(current, report(current))
    assert service.plan_status("answer")["version"] == 4
    assert service.plan_status("answer", record_id="verdict")["tasks"][0]["state"] == "review_pending"


@pytest.mark.parametrize("strict,explicit", [(False, True), (False, None), (True, True), (True, None), (True, False)])
def test_resume_validates_against_frozen_v1(service, strict, explicit):
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    frozen = Path(__file__).parents[1] / "fixtures/resume-53992f9.json"
    schemas = json.loads(frozen.read_bytes())["schemas"]
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    data = required() if strict else plan()
    task = data["tasks"][0]
    if explicit is None:
        del task["review_required"]
    else:
        task["review_required"] = explicit
    (service.workspace / "answer.txt").write_bytes(b"42")
    baseline = service.register_plan(data)
    for step in range(3):
        for view in ("resume", "resume_with_reuse"):
            result = service.plan_status("answer", view=view)
            Draft202012Validator(schemas["plan_" + view], registry=registry).validate(result)
            resume = result.get("resume", result)
            assert resume["plan_digest"] == baseline["plan_digest"]
            if strict:
                assert resume["task"]["review_required"] is True
                assert "review_requirement" not in resume["task"]
                if step:
                    assert resume["evidence"]["state"] == "review_pending"
                if step == 2:
                    assert resume["evidence"]["review"]["independence"] == "unverified"
            elif step == 0:
                assert resume["task"] == task
        if step == 0:
            impl = service.record_plan(fact())
        if step == 1:
            service.record_plan(review(impl))
    assert service.plan_status("answer", export="json") == data


def test_verify_demands_effective_module_selection(session):
    run, publish, _, workspace, tools = session
    initial = run("plan")
    publish(initial)
    local = GovernanceService(workspace, config_file=tools / "config/config.toml")
    success = 0 if initial["environment"]["mcp"] else 1
    for name in ("specialists", "engineering", "essential"):
        flags = ["--module-profile", name]
        before = run("verify", *flags, status=1)
        assert before["status"] == "incomplete" and "selection_update" in before["diagnostics"]
        assert local.modules().read()["profile"] != name
        publish(run("plan", *flags), *flags)
        after = run("verify", *flags, status=success)
        assert not after["changes"] and local.modules().read()["profile"] == name
        assert after["evidence"]["load_observed"] == "not_verified"
        assert run("verify", status=success)["status"] == after["status"]


def test_module_owner_shared_across_project_entries(session, capsys):
    from aag.interfaces.cli import main

    run, publish, home, workspace, tools = session
    opts = dict(flags=["--home", tools, "--user-home", home, "--host", "copilot-jetbrains",
                       "--mcp-file", home / "mcp.json", "--scope", "project"])
    initial = run("plan", **opts)
    publish(initial, **opts)
    config = tools / "config/config.toml"
    local = GovernanceService(workspace, config_file=config)
    args = ["--config", str(config), "--workspace", str(workspace),
            "modules", "enable", "--scope", "project", "--host", "copilot-jetbrains", REVIEWER]
    assert main(args) == 0
    digest = json.loads(capsys.readouterr().out)["plan_digest"]
    assert main([*args, "--confirm", digest]) == 0
    installed = json.loads(capsys.readouterr().out)
    path = Path(installed["hosts"][0]["path"])
    raw = path.read_bytes()
    same = ["--module-profile", "custom", "--module", REVIEWER]
    assert not run("plan", *same, **opts)["changes"]
    flags = ["--module-profile", "essential"]
    plan = run("plan", *flags, **opts)
    assert any(c["kind"] == "agent" and c["after"] is None for c in plan["changes"])
    removed = publish(plan, *flags, **opts)
    assert not path.exists()
    assert run("rollback", "--authorize", "--run-id", removed["run_id"], **opts)["status"] == "rolled_back"
    assert path.read_bytes() == raw
    extra = ["--module-profile", "specialists"]
    publish(run("plan", *extra, **opts), *extra, **opts)
    assert apply(local, "enable", profile="specialists")["status"] == "unchanged"
    withdrew = apply(local, "enable", profile="essential")
    assert not path.exists()
    apply(local, "rollback", run_id=withdrew["run_id"])
    current = path.read_bytes()
    path.rename(path.with_suffix(".saved"))
    negative = run("verify", *extra, status=1, **opts)
    assert "agent_missing" in negative["diagnostics"]
    path.write_bytes(b"personal")
    assert run("plan", *flags, status=2, **opts) == "module_file_conflict"
    replacement = path.with_suffix(".other")
    replacement.write_bytes(current)
    replacement.replace(path)
    assert run("plan", *flags, status=2, **opts) == "module_file_conflict"


def test_onboarding_native_batch_denied_before_first_effect(session, monkeypatch):
    from aag.adapters.storage.coordination import Coordination

    run, publish, home, workspace, tools = session
    flags = ["--home", tools, "--user-home", home, "--host", "codex", "--scope", "project"]
    publish(run("plan", flags=flags), flags=flags)
    local = GovernanceService(workspace, config_file=tools / "config/config.toml")
    result = apply(local, "enable", selectors=[REVIEWER], host=["codex"])
    path = Path(result["hosts"][0]["path"])
    original = path.read_bytes()
    opts = dict(flags=[*flags, "--module-profile", "essential"])
    plan = run("plan", **opts)
    assert not plan["conflicts"] and any(row["kind"] == "agent" for row in plan["changes"])

    def managed(index, target):
        assert workspace == target
        raise GovernanceError("work_context_required", "Managed after preview")

    with monkeypatch.context() as patch:
        patch.setattr(Coordination, "require_unmanaged", managed)
        assert publish(plan, status=2, **opts) == "work_context_required"
    assert path.read_bytes() == original
    assert local.modules().read("aag-reviewer")["reference"] == REVIEWER
    operation = publish(plan, **opts)
    assert not path.exists()
    monkeypatch.setattr(Coordination, "require_unmanaged", managed)
    assert run("rollback", "--authorize", "--run-id", operation["run_id"],
               flags=flags, status=2) == "work_context_required"
    assert not path.exists() and local.modules().read()["profile"] == "essential"


def test_rollback_recovery_observes_current_writer(tmp_path, monkeypatch):
    from aag.adapters.storage.onboarding import OnboardingFiles

    runtime, _, claimed = reserved(tmp_path)
    ctx = claimed["context"]
    owner = runtime.route(ctx)
    session = runtime.request(participant(ctx, "observer", "review"))["session_ref"]
    view = runtime.request(request("status", work_id=ctx["work_id"], session_ref=session))
    reader = runtime.route(view["targets"][0]["context"])
    opts = dict(selectors=[REVIEWER], host=["codex"])
    preview = owner.modules("project").change("enable", **opts)
    path = Path(preview["hosts"][0]["path"])
    original = OnboardingFiles.write

    def interrupt(files, change):
        original(files, change)
        if change["kind"] == "agent":
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(OnboardingFiles, "write", interrupt)
        manager = owner.modules("project")
        with pytest.raises(KeyboardInterrupt):
            manager.change("enable", confirm=preview["plan_digest"], **opts)
        run_id = manager.files.record["run_id"]
    assert path.exists()
    with pytest.raises(GovernanceError) as denied:
        apply(reader, "rollback", run_id=run_id)
    assert denied.value.code == "writer_required" and path.exists()
    apply(owner, "rollback", run_id=run_id)
    assert not path.exists() and owner.modules().read()["source"] == "default"
