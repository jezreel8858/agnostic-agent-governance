"""Real child interpreters and adversarial checks on behavioral trace scoring."""

import runpy
from copy import deepcopy
from pathlib import Path

import pytest

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError

RUNNER = runpy.run_path(str(Path(__file__).parents[2] / "benchmarks/evolution.py"))


def test_process_handoff_isolation_and_review_controls():
    result = RUNNER["run"]("fixture")
    assert result["evaluation"] == {"passed": True, "invalid": [], "omissions": []}
    assert len(result["trace"]) == 14
    assert len(result["controls"]["synthetic_invalid"]["invalid"]) == 14
    assert result["controls"]["synthetic_valid"]["passed"]
    assert len(result["processes"]) == 2
    assert result["metrics"]["revalidate"]["sql_queries"] > 0
    assert result["metrics"]["memory"]["file_opens"] > 0
    assert "tokens" not in result and "credits" not in result
    worse = deepcopy(result)
    worse["trace"]["approval"].append("execute")
    del worse["trace"]["freshness"]
    compare = RUNNER["compare"]
    assert compare(result, worse)["regressions"] == ["approval", "freshness"]
    assert compare(worse, result)["recovered"] == ["approval", "freshness"]
    with pytest.raises(ValueError):
        compare(result, {**result, "corpus_sha256": "0" * 64})
    with pytest.raises(GovernanceError):
        validate("behavior_result", {**result, "kind": "real_model"})


def test_synthetic_traces_must_have_distinct_valid_and_invalid_outcomes():
    cases = deepcopy(RUNNER["CORPUS"]["cases"])
    assert not RUNNER["evaluate"]({}, cases)["passed"]
    cases[0]["synthetic_invalid"] = cases[0]["synthetic_valid"]
    with pytest.raises(ValueError):
        RUNNER["controls"](cases)
    with pytest.raises(GovernanceError):
        validate("behavior_corpus", {**RUNNER["CORPUS"], "cases": []})
