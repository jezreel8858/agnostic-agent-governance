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


@pytest.mark.parametrize("size", ["one", "empty"])
def test_discovery_before_demands_is_one_explicit_sequence(size):
    trace = batch(size)
    events = trace["events"]
    start = 3 if size == "one" else 2
    events[1:start + 2] = events[start:start + 2] + events[1:start]
    assert errors(trace) == []
    events[2], events[3] = events[3], events[2]
    result = review_evidence([trace])
    assert errors(trace) == [("MAI-05", "out_of_order")]
    assert "05" not in result["verified"] and result["until_first_valid"]["first_valid"]
    events[-2][2] = "reused"
    result = review_evidence([trace])
    assert result["exceptions"][-1]["called"] == "no" and "11" not in result["verified"]


def test_isolated_pilot_checks_two_lists_in_the_bound_client_order(tmp_path):
    trace = batch()
    trace["catalog"]["module_read"] = "present"
    events = trace["events"]
    events.insert(3, events.pop(1))
    events.insert(-2, ["10", "module_read", "ok"])
    path = tmp_path / "round.json"
    script = Path(__file__).resolve().parents[2] / "scripts/onboarding_check.py"

    def check(expected):
        path.write_text(json.dumps([trace]), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(script), "--evidence", str(path), "--details"],
            cwd=tmp_path, capture_output=True, text=True,
        )
        assert result.returncode == expected, result.stderr
        return json.loads(result.stdout)

    report = check(0)
    assert not report["exceptions"] and {"02", "03A", "11"} <= set(report["verified"])
    events[-2][2] = "reused"
    blocked = check(1)
    assert blocked["exceptions"][0]["reason"] == "reused" and "11" not in blocked["verified"]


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


def conflict_trace():
    trace = batch()
    trace["events"][5:5] = [["07", "pending", "inventory_conflict"], ["12", "inventory.auto", "same"]]
    return trace


def test_single_conflict_recovery_never_erases_the_original_failure(tmp_path):
    trace = conflict_trace()
    report = review_evidence([trace])
    assert errors(trace) == [("MAI-07", "inventory_conflict")]
    assert {"07", "12", "13"} <= set(report["verified"])
    assert "12" not in report["not_exercised"]
    path = tmp_path / "recovery.json"
    path.write_text(json.dumps([trace]), encoding="utf-8")
    script = Path(__file__).resolve().parents[2] / "scripts/onboarding_check.py"
    for args, expected in (([], report["exceptions"]), (["--details"], report)):
        result = subprocess.run([sys.executable, "-B", "-S", str(script), "--evidence", str(path), *args],
                                capture_output=True, text=True)
        assert result.returncode == 1 and json.loads(result.stdout) == expected


@pytest.mark.parametrize("limit", [6, 7], ids=["no_refresh", "no_retry"])
def test_incomplete_recovery_needs_both_identity_and_retry(limit):
    trace = conflict_trace()
    tail = trace["events"][limit:]
    del trace["events"][limit:]
    report = review_evidence([trace])
    assert errors(trace)[:2] == [("MAI-07", "inventory_conflict"), ("MAI-12", "incomplete_recovery")]
    assert report["exceptions"][1]["status"] == "NOT_VERIFIED"
    assert "12" not in report["verified"] and "12" not in report["not_exercised"]
    resumed = review_evidence([trace, {"mode": "resume", "events": tail}])
    assert "12" in resumed["verified"]


@pytest.mark.parametrize("outcome", ["rejected", "inventory_conflict"])
def test_failed_retry_keeps_operation_diagnosis_and_stops(outcome):
    trace = conflict_trace()
    trace["events"][7][2] = outcome
    report = review_evidence([trace])
    assert errors(trace)[0] == ("MAI-07", "inventory_conflict")
    assert ("MAI-07", outcome) in errors(trace)
    assert errors(trace)[-2:] == [("MAI-12", "retry_failed"), ("MAI-13", "after_stop")]
    assert "12" not in report["verified"] and "12" not in report["not_exercised"]


def test_recovery_stops_on_mismatch_or_a_second_conflict_after_success():
    trace = conflict_trace()
    trace["events"][6][2] = "mismatch"
    assert errors(trace)[1:] == [("MAI-12", "mismatch"), ("MAI-13", "after_stop")]
    assert "12" not in review_evidence([trace])["verified"]
    trace = conflict_trace()
    trace["events"][8][2] = "inventory_conflict"
    report = review_evidence([trace])
    assert errors(trace)[-2:] == [("MAI-12", "repeated_conflict"), ("MAI-13", "after_stop")]
    assert "12" not in report["verified"] and "12" not in report["not_exercised"]


def test_recovery_without_conflict_is_not_exercised():
    report = review_evidence([batch()])
    assert report["not_exercised"]["12"] == "no_recovery_observed"
    assert "12" not in report["verified"]


def test_wrong_retry_action_cannot_be_followed_by_another_attempt():
    trace = conflict_trace()
    trace["events"].insert(7, ["07", "readiness", "ok"])
    assert errors(trace) == [
        ("MAI-07", "inventory_conflict"), ("MAI-07", "wrong_action"),
        ("MAI-12", "invalid_recovery"), ("MAI-13", "after_stop"),
    ]
    assert "12" not in review_evidence([trace])["verified"]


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
