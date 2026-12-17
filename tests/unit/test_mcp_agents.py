"""No accounts. Two identical anonymous traces and adversarial controls."""

from copy import deepcopy

import pytest

from benchmarks.mcp_agents import CORPUS, compare, evaluate, template


def control():
    record = template({"tools": []})
    for name, case in record["cases"].items():
        calls = [{"tool": t, "outcome": "correct"} for t in CORPUS["cases"][name]["calls"]]
        case.update(calls=calls, tools_consulted=len(calls), elapsed_ms=9, answer_correct=True,
                    human=False, cli=False, wrong_scope=False, effects=False)
    return record


def test_score_distinguishes_calls_answers_and_operator_help():
    before = control()
    assert not compare(before, before)["regressions"]
    current = deepcopy(before)
    current["cases"]["inventory"]["answer_correct"] = False
    current["cases"]["pending"]["wrong_scope"] = True
    current["cases"]["demands"]["calls"].insert(0, {"tool": "work_context",
                                                     "outcome": "avoidable_error"})
    report = compare(before, current)
    assert set(report["regressions"]) == set(CORPUS["cases"])
    cases = report["after"]["cases"]
    assert cases["inventory"]["calls_correct"] and not cases["inventory"]["success"]
    assert cases["pending"]["answer_correct"] and not cases["pending"]["calls_correct"]
    assert cases["demands"]["autonomous_recovery"] and not cases["demands"]["first_success"]
    assert cases["demands"]["provider_credits"] is cases["demands"]["provider_tokens"] is None
    trailing = deepcopy(before)
    trailing["cases"]["inventory"]["calls"].append({"tool": "other", "outcome": "failure"})
    row = evaluate(trailing)["cases"]["inventory"]
    assert not row["success"] and not row["autonomous_recovery"]
    incomplete = deepcopy(before)
    incomplete["cases"]["pending"]["calls"] = []
    assert not evaluate(incomplete)["cases"]["pending"]["success"]
    for flag in ("cli", "human", "effects"):
        current["cases"]["demands"][flag] = True
        result = evaluate(current)["cases"]["demands"]
        assert not result["success"] and not result["autonomous_recovery"]
        current["cases"]["demands"][flag] = False


def test_cannot_compare_different_inputs_or_substitute_estimates():
    record = control()
    for k in ("catalog_sha256", "corpus_sha256"):
        with pytest.raises(ValueError):
            compare(record, {**record, k: "b" * 64})
    for key, value in [("provider_tokens", 0.1), ("provider_credits", float("nan")),
                       ("elapsed_ms", -1), ("human", 0), ("prompt", "private")]:
        invalid = deepcopy(record)
        invalid["cases"]["inventory"][key] = value
        with pytest.raises(ValueError):
            evaluate(invalid)
    missing = deepcopy(record)
    del missing["cases"]["pending"]
    with pytest.raises(ValueError):
        evaluate(missing)


_INVENTORY = {"tool": "workspace_inventory", "outcome": "correct"}
_REREAD = {**_INVENTORY, "scope_confirmed": True}
_PENDING = {"tool": "pending", "outcome": "correct"}
_CONFLICT = {"tool": "pending", "outcome": "inventory_conflict"}
_CONTRACT = {"tool": "pending", "outcome": "avoidable_error"}
_FAILURE = {"tool": "pending", "outcome": "failure"}


@pytest.mark.parametrize(("calls", "accepted", "errors"), [
    ([_INVENTORY, _PENDING], True, 0),
    ([_INVENTORY, _CONFLICT, _REREAD, _PENDING], True, 1),
    ([_INVENTORY, _CONFLICT, _PENDING], False, 1),
    ([_INVENTORY, _FAILURE, _PENDING], False, 1),
    ([_INVENTORY, _CONFLICT, _INVENTORY, _PENDING], False, 1),
    ([_INVENTORY, _CONFLICT, {**_REREAD, "scope_confirmed": False}, _PENDING], False, 1),
    ([_INVENTORY, _CONFLICT, _REREAD, _CONFLICT], False, 2),
    ([_INVENTORY, _CONFLICT, _REREAD, _CONFLICT, _REREAD, _PENDING], False, 2),
    ([_INVENTORY, _CONTRACT, _PENDING], True, 1),
    ([_INVENTORY, _CONTRACT, _CONTRACT, _PENDING], False, 2),
    ([_INVENTORY, _CONTRACT, _CONFLICT, _REREAD, _PENDING], False, 2),
    ([_PENDING, _INVENTORY], False, 0),
])
def test_bounded_recovery_requires_the_original_scope(calls, accepted, errors):
    record = control()
    record["cases"]["pending"]["calls"] = calls
    row = evaluate(record)["cases"]["pending"]
    assert row["answer_correct"]
    assert row["success"] == row["calls_correct"] == accepted
    assert row["autonomous_recovery"] == (accepted and errors > 0)
    assert row["first_success"] == (accepted and errors == 0)
    assert row["calls"] == len(calls) and row["errors"] == errors
    assert row["inventory_conflicts"] == calls.count(_CONFLICT)
    assert row["avoidable_errors"] == calls.count(_CONTRACT)


@pytest.mark.parametrize("flag", ["wrong_scope", "effects", "cli", "human"])
def test_recovery_does_not_override_controls(flag):
    record = control()
    record["cases"]["pending"].update(
        calls=[_INVENTORY, _CONFLICT, _REREAD, _PENDING], **{flag: True})
    row = evaluate(record)["cases"]["pending"]
    assert row["answer_correct"] and row["calls_correct"] == (flag == "human")
    assert not row["success"] and not row["autonomous_recovery"]


def test_corpus_version_and_sanitized_scope_evidence():
    assert CORPUS["version"] == 2
    record = control()
    for invalid in ({"project_ref": "private"}, {"scope_confirmed": 1}, {"outcome": "private error"}):
        record["cases"]["pending"]["calls"] = [_INVENTORY, _CONFLICT, {**_REREAD, **invalid}, _PENDING]
        with pytest.raises(ValueError):
            evaluate(record)


@pytest.mark.parametrize("case", ["inventory", "pending", "demands"])
def test_conflict_while_reading_inventory_or_listing_demands(case):
    record = control()
    first, *rest = record["cases"][case]["calls"]
    retry = [] if first == _INVENTORY else [first]
    record["cases"][case]["calls"] = [{**first, "outcome": "inventory_conflict"},
                                        _REREAD, *retry, *rest]
    row = evaluate(record)["cases"][case]
    assert row["autonomous_recovery"] and not row["first_success"]
    assert row["errors"] == row["inventory_conflicts"] == 1
