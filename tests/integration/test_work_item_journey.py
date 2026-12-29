"""One end-to-end synthetic handoff. The peer and all evidence are local fixtures."""
import json
import os
import subprocess
import sys
from pathlib import Path

import jira_fixture
import pytest
import test_plans
import test_tasks
from test_work_items import call

from aag.application.service import GovernanceService
from aag.domain.errors import GovernanceError

project = test_tasks.project


def enable(service, mode):
    modules = service.modules("project")
    preview = modules.change("enable", jira_mode=mode)
    assert not preview["conflicts"]
    service.modules("project").change("enable", jira_mode=mode, confirm=preview["plan_digest"])


def test_ticket_to_verified_delivery_comment(project, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    private = tmp_path / "operator"
    jira_fixture.provider_config(private, monkeypatch)
    config = private / "config.toml"
    config.write_text("", encoding="utf-8")

    def reopen():
        return GovernanceService(project.workspace, tmp_path / "runtime", config)

    svc = reopen()
    assert not call(svc, "capabilities")["operations"]
    enable(svc, "publish")
    target = {"project": "DEMO", "key": "DEMO-1"}
    data = call(svc, "read", **target, fields=["summary", "criteria", "requirements"], criteria=["AC1"])
    assert data["status"] == "succeeded", data
    item = data["items"][0]
    assert "AC1" in item["criteria"] and "R1" in item["requirements"]
    assert not reopen().plan_list()["plans"]
    # The tiny consumer restores a stored choice from answer.txt.
    assert (svc.workspace / "answer.txt").read_text() == "before"
    assert "answer.txt" in (svc.workspace / "check.py").read_text()
    proposal = svc.prepare_task(test_tasks.task_payload(objective=item["requirements"]))
    link = {k: proposal[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
    fields = dict(scope=["answer.txt", "dependency.txt", "check.py"],
                  objective=item["requirements"], acceptance_criteria=[item["criteria"]])
    task = dict(test_plans.plan()["tasks"][0], bounded_change=link, **fields)
    baseline = {"repository": data["instance"] + "/" + item["key"], "revision": item["updated"]}
    svc.register_plan(test_plans.plan(**fields, tasks=[task], baseline=baseline,
                                     decisions=["R1 → AC1: restore the persisted choice 'after'"]))
    svc.approve_task("fix-answer", 1, link["proposal_digest"])
    completed = svc.execute_task("fix-answer", 1)
    assert (svc.workspace / "executions.txt").read_text() == "x"
    receipt = svc.record_plan(test_plans.fact(summary="Stored the selected value."))
    reviewer = reopen()
    reviewer.record_plan(test_plans.review(receipt, summary="AC1 checked against the new file."))
    current = reviewer.plan_status("answer", record_id=receipt["record_id"])
    assert current["record_current"]
    assert current["tasks"][0]["observed_check_runs"] == completed["completion"]["run_ids"][1:]
    assert not call(reviewer, "resume", **target)["affected_criteria"]
    body = f"R1 / AC1 verificado por focused. Revisão {receipt['binding_digest']}. PR sintético pendente."
    change = {"action": "comment", **target, "audience": "internal", "fields": {"body": body}}
    preview = call(reviewer, "prepare", change=change)
    assert preview["status"] == "pending_approval"
    with pytest.raises(GovernanceError):
        call(svc, "execute")
    with pytest.raises(GovernanceError):
        svc.approve(preview["run_id"], link["proposal_digest"])
    assert "jira_add_comment" not in (private / "calls.jsonl").read_text(encoding="utf-8")
    svc.approve(preview["run_id"], preview["request_digest"])
    result = call(reopen(), "execute")
    assert result["reason"] == "CONFIRMED", result
    assert call(reopen(), "execute") == result
    # A fresh interpreter sees the same final result and cannot resend the comment.
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "aag", "--config", str(config), "--workspace",
         str(svc.workspace), "--runtime-dir", str(tmp_path / "runtime"),
         "work-item", "execute", "publication"],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
             "PYTHONUTF8": "1"}, capture_output=True, encoding="utf-8", timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["reason"] == "CONFIRMED"
    rows = [json.loads(x) for x in (private / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    sent = [args for role, name, args in rows if name == "jira_add_comment"]
    assert len(sent) == 1 and sent[0]["body"] == body and not sent[0]["public"]
    assert rows[-1][:2] == ["publisher", "jira_get_issue"]
    assert "fixture-publisher-credential" not in json.dumps(result)
