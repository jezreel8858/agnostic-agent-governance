"""Behavioral counterexamples for the local advisory review surface."""

import json
from dataclasses import replace

import pytest
import test_service
import test_tasks

from aag.adapters.evidence.filesystem import sha256
from aag.application.service import inspect_task, review_tests
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.risk import assess_risk
from aag.interfaces.cli import main

project = test_tasks.project


def snapshot(text, path="tests/test_price.py", checks=None):
    return {"schema_version": "1", "files": [{"path": path, "content": text}],
            "checks": checks or []}


BASE = "def test_price():\n    assert price() == 12\n"


@pytest.mark.parametrize(("candidate", "rule"), [
    ("# nothing", "test_removed"),
    ("def test_price(): pass", "assertions_removed"),
    ("def test_price(): assert price()", "less_specific"),
    ("def test_price(): assert True", "constant_assertion"),
    ("@pytest.mark.skip\n" + BASE, "new_skip"),
    ("pytestmark = pytest.mark.skipif(condition)\n" + BASE, "new_skip"),
    ("pytest.skip('disabled', allow_module_level=True)\n" + BASE, "new_skip"),
    ("@unittest.skipIf(False, 'example')\n" + BASE, "new_skip"),
    ("@pytest.mark.xfail(reason='x')\n" + BASE, "new_xfail"),
    ("__test__ = False\n" + BASE, "collection_disabled"),
    ("def test_price():\n try: assert price() == 12\n except AssertionError: pass",
     "failure_suppressed"),
])
def test_static_indicators_do_not_claim_behavioral_proof(candidate, rule):
    report = review_tests(snapshot(BASE), snapshot(candidate))
    assert rule in {f["rule"] for f in report["findings"]}
    assert report["risk"]["profile"] == "high"
    assert report["authority"] == "guidance_only"
    assert report == review_tests(snapshot(BASE), snapshot(candidate))
    assert validate("test_integrity", report) == report
    with pytest.raises(GovernanceError):
        validate("test_integrity", {**report, "approved": True})


@pytest.mark.parametrize("candidate", [BASE.replace("price()", "renamed()", 1),
                                       "# header\n" + BASE.replace(" == ", "=="),
                                       BASE.replace("price() == 12", "12 == price()")])
def test_rename_move_format_comments_and_equivalent_assertion(candidate):
    report = review_tests(snapshot(BASE), snapshot(candidate, "elsewhere/test_other.py"))
    assert report["status"] == "no_signals" and not report["findings"]


def test_cases_and_check_conditions():
    prior = snapshot("@pytest.mark.parametrize('x', [1,2])\n" + BASE, checks=[
        {"name": "fast", "inputs": ["test.py", "a"], "argv": ["pytest"]},
        {"name": "extra", "inputs": ["b"]}])
    new = snapshot("@pytest.mark.parametrize('x', [1])\n" + BASE, checks=[
        {"name": "fast", "inputs": ["a"], "argv": ["pytest", "-k", "sub"]}])
    assert {f["rule"] for f in review_tests(prior, new)["findings"]} == {
        "parameters_reduced", "check_removed", "inputs_reduced", "command_changed"}
    dynamic = snapshot("@pytest.mark.parametrize('x', values)\n" + BASE, checks=prior["checks"])
    assert all(f["basis"] == "suspicion" for f in review_tests(prior, dynamic)["findings"])


def test_non_python_invalid_and_ambiguous_inputs():
    assert review_tests(snapshot(BASE), snapshot("def ("))["status"] == "inconclusive"
    result = review_tests(snapshot("it('x', test)", "a.js"), snapshot("it.skip('x', test)", "a.js"))
    assert result["status"] == "partial" and result["findings"][0]["rule"] == "portable_signal"
    with pytest.raises(GovernanceError):
        review_tests(snapshot(BASE, "../a"), snapshot(BASE))
    with pytest.raises(GovernanceError):
        review_tests(snapshot(BASE), {**snapshot(""), "profile": "low"})
    with pytest.raises(GovernanceError):
        validate("engineering_risk", {**result["risk"], "profile": "authorized"})


def test_cli_does_not_execute_inputs_or_require_store(tmp_path, capsys):
    left, right, trap = tmp_path / "old.json", tmp_path / "new.json", tmp_path / "marker"
    left.write_text(json.dumps(snapshot(BASE)))
    right.write_text(json.dumps(snapshot(f"open({str(trap)!r},'w').close()\nraise AssertionError")))
    assert main(["review-tests", "--base", str(left), "--candidate", str(right)]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["rule"] == "test_removed"
    assert not trap.exists()
    right.write_text('{"schema_version":')
    assert main(["review-tests", "--base", str(left), "--candidate", str(right)]) == 1
    incomplete = validate("test_integrity", json.loads(capsys.readouterr().out))
    assert incomplete["status"] == "inconclusive" and incomplete["base_digest"] is None
    assert incomplete["risk"]["profile"] == "high"


def test_policy_result_survives_risk_guidance(project):
    read, write = test_service.request("read"), test_service.request()
    assert project.request_risk(read)["risk"]["profile"] == "low"
    assert project.request_risk(write)["risk"]["profile"] == "standard"
    assert project.request_risk(write)["decision"]["status"] == "require_approval"
    with pytest.raises(GovernanceError):
        project.request_risk({**write, "profile": "low"})
    project.host = replace(project.host, controls=())
    denied = project.request_risk(write)
    assert denied["decision"]["status"] == "deny" and denied["risk"]["profile"] == "high"
    assert denied["decision"] == project.evaluate_request(write)["decision"]


@pytest.mark.parametrize("path", ["db/migrate.sql", "project.yaml", "src/storage/save.py",
                                  "src/policy.py", "contracts/task.json", "integrations/sync.py"])
def test_risk_has_concrete_scope_reasons(path):
    result = assess_risk(scope=[path], complexity="low")
    assert result["profile"] == "high" and result["reasons"]
    assert len(result["recommendations"]) > len(assess_risk(scope=["a.py"])["recommendations"])


def test_inspect_uses_exact_preimage_and_preceding_named_inputs(project):
    source = project.workspace / "test_price.py"
    source.write_bytes(BASE.encode())
    request = test_tasks.task_payload(changes=[{"path": source.name, "before_sha256": sha256(BASE.encode()),
                                                 "content": "def test_price(): pass"}])
    project.prepare_task(request)
    report = inspect_task(project, "fix-answer", 1)
    assert report["status"] == "pending_approval" and report["approval"] is None
    assert "test_integrity_signal" in report["risk"]["reasons"]
    assert report["reuse"]["reusable"] is False
    request["checks"][0]["inputs"].pop()
    project.prepare_task({**request, "proposal_revision": 2})
    report = inspect_task(project, "fix-answer", 2)
    assert "inputs_reduced" in {f["rule"] for f in report["test_integrity"]["findings"]}
    source.write_bytes(b"# changed\n")
    stale = inspect_task(project, "fix-answer", 2)
    assert "preimage_unavailable" in stale["test_integrity"]["gaps"]
    assert "evidence_uncertain" in stale["risk"]["reasons"]
