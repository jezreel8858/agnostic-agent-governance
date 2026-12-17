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
