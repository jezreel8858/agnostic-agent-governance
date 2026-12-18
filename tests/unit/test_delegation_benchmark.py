import pytest

from benchmarks.delegation import ARMS, CASES, evaluate, offline, score, template


def test_operator_measurements_require_matching_trials_and_provider_sources():
    row = template("review", "native_subagent", 1)
    assert "answers" not in row["participant"]
    row["observation"].update(host="test", version="1", model="fixture", configuration="readonly",
                              answers=["math.py:2", "math.py:1"])
    with pytest.raises(ValueError):
        evaluate([row])
    row["observation"]["invocation_evidence"] = "event"
    assert score("review", row["observation"]["answers"]) == {
        "exact": False, "hits": 1, "missed": 1, "false_positives": 1}
    assert evaluate([row])[0]["metrics"]["tokens"] is None
    with pytest.raises(ValueError):
        evaluate([row, row])
    row["observation"]["tokens"] = 100
    with pytest.raises(ValueError):
        evaluate([row])
    row["participant"]["permissions"].append("execute")
    row["observation"]["provider_receipt"] = "reported"
    with pytest.raises(ValueError):
        evaluate([row])


def test_total_includes_each_handoff_and_consolidation():
    report = offline()
    for case in CASES:
        rows = [row for row in report["cases"] if row["case"] == case]
        assert len({row["revision"] for row in rows}) == 1
        assert {row["arm"] for row in rows} == set(ARMS)
        for row in rows:
            assert row["aggregate_bytes"] == row["principal_bytes"] + row["handoff_bytes"]
            assert bool(row["consolidation_bytes"]) == (row["arm"] != "principal")
            assert row["model_measurements"] is None
