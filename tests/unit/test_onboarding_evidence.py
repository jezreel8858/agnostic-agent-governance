"""Sanitized operator evidence. No IDE, MCP dependency, account or runtime needed."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.onboarding_evidence import review_evidence


def batch(size="empty"):
    return {
        "mode": "new", "catalog": {"plan_list": "present", "module_read": "absent"},
        "events": [["01", "binding", "ok"], ["02", "list", size],
                   *([["03B", "status", "ok"]] if size == "one" else []),
                   ["04", "inventory.auto", "ok"], ["05", "source", "complete"],
                   ["06", "choice", "assisted"], ["07", "pending", "ok"],
                   ["08", "readiness", "ok"], ["09", "plan_list", "ok"],
                   ["11", "list", "empty"], ["13", "safety", "ok"]],
    }


def errors(*rounds):
    return [(row["scenario"], row["reason"]) for row in review_evidence(list(rounds))["exceptions"]]


@pytest.mark.parametrize("size", ["empty", "one", "many"])
def test_required_repeat_including_conditional_status(size):
    trace = batch(size)
    result = review_evidence([trace])
    assert result["exceptions"] == []
    assert ("03B" in result["verified"]) == (size == "one")
    assert ("03A" in result["verified"]) == (size == "empty")
    assert result["not_exercised"]["10"] == "optional_absent"
    assert ("03B" in result["not_exercised"]) == (size != "one")
    repeat = trace["events"].pop(-2)
    assert errors(trace) == [("MAI-11", "omitted")]
    for action, outcome, reason in (("readiness", "ok", "wrong_action"),
                                    ("list", "rejected", "rejected"),
                                    ("list", "invalid_result", "invalid_result")):
        trace["events"].insert(-1, [repeat[0], action, outcome])
        assert errors(trace) == [("MAI-11", reason)]
        trace["events"].pop(-2)


@pytest.mark.parametrize("state,reason", [("present", "omitted"), ("unknown", "catalog_unknown")])
def test_optional_availability_is_client_evidence(state, reason):
    trace = batch()
    trace["catalog"]["module_read"] = state
    assert errors(trace) == [("MAI-10", reason)]
    trace["events"].insert(-2, ["10", "module_read", "ok"])
    assert errors(trace) == []


@pytest.mark.parametrize("outcome", ["no_eligible", "selection_lost", "ambiguous", "input_missing"])
def test_project_block_does_not_cancel_window_repeat(outcome):
    trace = batch()
    trace["events"][4:8] = [["06", "choice", outcome]]
    result = review_evidence([trace])
    assert "11" in result["verified"]
    issue, = result["exceptions"]
    assert issue["reason"] == outcome and issue["dependent"] == "07–10" and issue["called"] == "no"
    trace["events"].pop(-2)
    assert ("MAI-11", "omitted") in errors(trace)


@pytest.mark.parametrize("outcome", ["scope_lost", "cancelled", "session_changed", "timeout"])
def test_stop_forbids_later_calls(outcome):
    trace = batch()
    tail = trace["events"][8:]
    trace["events"][4:] = [["06", "choice", outcome]]
    assert errors(trace) == [("MAI-06", outcome)]
    trace["events"].extend(tail)
    assert ("MAI-13", "after_stop") in errors(trace)


def test_invalid_inventory_and_absent_or_unobservable_service_do_not_prove_coverage():
    trace = batch()
    trace["events"][2:8] = [["04", "inventory.auto", "invalid_inventory"]]
    assert errors(trace) == [("MAI-04", "invalid_inventory")]
    trace["events"] = [["01", "binding", "tool_unavailable"]]
    assert errors(trace) == [("MAI-01", "tool_unavailable")]
    trace["events"] = []
    assert ("MAI-00", "no_observed_call") in errors(trace)
    assert errors(batch(), {"mode": "resume", "events": []})[0][0] == "MAI-00"


def test_partial_resume_preserves_the_first_failure_and_only_missing_reads():
    trace = batch()
    trace["interventions"] = 1
    trace["events"][1:1] = [["02", "list", "input_missing"], ["02", "list", "rejected"]]
    tail = trace["events"][-2:]
    del trace["events"][-2:]
    result = review_evidence([trace, {"mode": "resume", "events": tail}])
    assert result["until_first_valid"] == dict(interventions=1, attempts=3, calls=2, first_valid=True)
    assert [(r["reason"], r["called"]) for r in result["exceptions"]] == [
        ("input_missing", "no"), ("rejected", "yes")]
    assert "11" in result["verified"]


def test_single_conflict_recovery_never_erases_the_original_failure():
    trace = batch()
    trace["events"][5:5] = [["07", "pending", "inventory_conflict"], ["12", "inventory.auto", "same"]]
    assert errors(trace) == [("MAI-07", "inventory_conflict")]
    trace["events"][7][2] = "inventory_conflict"
    assert ("MAI-12", "retry_failed") in errors(trace)
    assert ("MAI-13", "after_stop") in errors(trace)


def test_each_resume_must_cover_its_own_safety_and_current_catalog():
    trace = batch()
    repeat = trace["events"].pop(-2)
    follow = {"mode": "resume", "events": [repeat]}
    assert errors(trace, follow) == [("MAI-13", "omitted")]
    follow["events"].append(["13", "safety", "ok"])
    assert errors(trace, follow) == []
    follow["catalog"] = {"module_read": "present"}
    assert ("MAI-00", "catalog_changed") in errors(trace, follow)


def test_cli_accepts_only_local_evidence_and_cannot_echo_private_values(tmp_path):
    path = tmp_path / "trace.json"
    script = Path(__file__).resolve().parents[2] / "scripts/onboarding_check.py"
    for payload, status in (([batch()], 0), ([], 2), ({"private": "canary"}, 2),
                            ([{"mode": "new", "events": [["01", "binding", "canary"]]}], 2)):
        path.write_text(json.dumps(payload), encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", "-S", str(script), "--evidence", str(path)],
                                capture_output=True, text=True)
        assert result.returncode == status and not result.stderr
        assert "canary" not in result.stdout and str(tmp_path) not in result.stdout
        assert bool(json.loads(result.stdout)) == bool(status)
