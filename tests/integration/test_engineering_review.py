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
CLASS = "class TestPrice:\n    def test_total(self):\n        price = 42\n        assert price == 42\n"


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


@pytest.mark.parametrize(("header", "rule", "line"), [
    ("class TestPrice:\n    __test__ = False", "collection_disabled", 2),
    ("class TestPrice:\n    __test__: bool = False", "collection_disabled", 2),
    ("class Price:", "discovery_changed", 1),
    ("@pytest.mark.skip(reason='example')\nclass TestPrice:", "new_skip", 1),
    ("class TestPrice:\n    pytestmark = pytest.mark.xfail", "new_xfail", 2),
    ("@unittest.expectedFailure\nclass TestPrice:", "new_xfail", 1),
])
def test_class_collection_signals(header, rule, line):
    report = review_tests(snapshot(CLASS), snapshot(CLASS.replace("class TestPrice:", header)))
    assert report["status"] == "signals" and report["risk"]["profile"] == "high"
    finding, = report["findings"]
    assert (finding["rule"], finding["line"]) == (rule, line)
    assert finding["basis"] == ("suspicion" if rule == "discovery_changed" else "structure")
    assert validate("test_integrity", report) == report


@pytest.mark.parametrize(("imports", "original", "renamed"), [
    ("", "TestPrice:", "TestAmount:"),
    ("", "TestPrice:", "Amount:\n    __test__ = True"),
    ("", "TestPrice:", "TestAmount:\n    __test__ = False\n    __test__ = True"),
    ("import unittest\n", "TestPrice(unittest.TestCase):", "Amount(unittest.TestCase):"),
    ("from unittest import TestCase as TC\n", "TestPrice(TC):", "Amount(TC):"),
    ("import unittest as ut\n", "TestPrice(ut.TestCase):", "Amount(ut.TestCase):"),
])
def test_classes_preserving_collection(imports, original, renamed):
    prior = imports + CLASS.replace("TestPrice:", original)
    changed = prior.replace(original, renamed).replace("test_total", "test_amount")
    assert review_tests(snapshot(prior), snapshot(changed))["status"] == "no_signals"
    equivalent = prior.replace("price == 42", "42 == price")
    assert review_tests(snapshot(prior), snapshot(equivalent))["status"] == "no_signals"


@pytest.mark.parametrize("header", [
    "class TestPrice:\n    __test__ = configured()",
    "class TestPrice:\n    if configured(): __test__ = False",
    "class Price(CustomCase):",
    "class TestPrice:\n    def __init__(self): pass",
])
def test_uncertain_collection_requires_review(header):
    report = review_tests(snapshot(CLASS), snapshot(CLASS.replace("class TestPrice:", header)))
    assert report["status"] == "partial" and "uncertain_collection" in report["gaps"]
    assert report["risk"]["profile"] == "high"
    assert not report["findings"]


def test_class_markers_stay_with_their_owner_for_identical_methods():
    other = CLASS.replace("TestPrice", "TestTax")
    marker = "@pytest.mark.skip\n"
    prior = snapshot(marker + CLASS + other)
    assert review_tests(prior, snapshot(other + marker + CLASS))["status"] == "no_signals"
    report = review_tests(prior, snapshot(CLASS + marker + other))
    finding, = report["findings"]
    assert finding["rule"] == "new_skip" and finding["line"] == 5


def test_unittest_base_and_custom_class_patterns_are_not_behavioral_proof():
    base = "from unittest import TestCase\n" + CLASS.replace("TestPrice", "Price(TestCase)")
    custom = CLASS.replace("TestPrice", "Price")
    for prior, changed in ((base, custom), (custom, custom.replace("Price", "Amount"))):
        finding, = review_tests(snapshot(prior), snapshot(changed))["findings"]
        assert (finding["rule"], finding["basis"]) == ("discovery_changed", "suspicion")


def test_class_disabled_once_for_multiple_methods_and_same_names_in_another_file():
    prior = snapshot(CLASS + "    def test_tax(self): assert tax() == 1\n")
    prior["files"].append({"path": "other/test_price.py", "content": CLASS})
    changed = snapshot(prior["files"][0]["content"].replace(
        "class TestPrice:", "class TestPrice:\n    __test__ = False"))
    changed["files"].append(prior["files"][1])
    finding, = review_tests(prior, changed)["findings"]
    assert finding["rule"] == "collection_disabled" and finding["path"] == "tests/test_price.py"
    assert review_tests(changed, changed)["status"] == "no_signals"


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
