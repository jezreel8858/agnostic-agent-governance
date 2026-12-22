"""Directed calibration. No actual labels, terminal, credentials or outside service."""

import json
from copy import deepcopy

import pytest

from aag.application.lab_calibration import calibrate
from aag.domain.lab_calibration import STRATA, metrics, select
from aag.domain.lab_review import REASONS, rubric
from aag.packs.lab_calibration import samples


@pytest.fixture(scope="module")
def data():
    return samples()


def _vote(decision="correct"):
    return dict(
        status="inconclusive" if decision == "inconclusive" else "completed",
        decision=decision,
        reason=REASONS[decision][0],
        duration_ms=7,
    )


def _label(data, decision="correct"):
    return calibrate(data, human=lambda *args: _vote(decision))


def _judge(decision="correct", cost=23, tokens=8):
    return dict(
        **_vote(decision),
        model="test-1",
        evaluator="local-chat-v1",
        policy=1,
        calls=1,
        tokens=tokens,
        cost_micros=cost,
        configuration="0" * 64,
    )


def test_blind_split_by_family_before_tuning(data):
    groups = {part: select(data, part)[0] for part in ("regression", "development", "reserved")}
    assert len(data) == 50
    assert len(groups["regression"]) == 15
    assert {r["family"] for r in groups["regression"]} == {
        "inventory-article",
        "pending-aside",
        "cache-omission",
    }
    assert {r["id"] for r in groups["regression"] if r["family"] == "cache-omission"} == {
        "V07",
        "V08",
        "V09",
    }
    assert {r["family"] for r in groups["reserved"] if r["case"] == "H02-NOVA"} == {
        "snapshot-delta"
    }
    assert {r["stratum"] for r in groups["reserved"]} == STRATA
    assert {r["case"] for r in groups["reserved"]} == {
        "H02-AUTO",
        "H02-FONTE",
        "H02-NOVA",
        "H03",
        "MCP-PENDING",
        "MCP-INVENTORY",
        "MCP-DEMANDS",
    }
    for change in (
        dict(split="reserved"),
        dict(id=data[-1]["id"]),
        dict(answer=data[-1]["answer"]),
    ):
        with pytest.raises(ValueError):
            select([{**data[0], **change}, *data[1:]], "reserved")


def test_synthetic_baseline_is_not_a_human_reference(data):
    report = calibrate(data, split="regression", repeats=2)
    assert report["origin"] == "synthetic"
    assert report["human_reference"] == "NOT_VERIFIED"
    assert report["human"] is report["shadow"] is None
    assert report["rules"]["observed"] == 15
    assert report["rules"]["stability"]["denominator"] == 15
    assert report["rules"]["stability"]["value"] == 1
    assert report["rules"]["independent_approval_precision"]["value"] is None
    assert report["rules"]["human_agreement"]["value"] is None
    assert report["rules"]["synthetic_approval_precision"]["denominator"] == 9
    assert report["adoption"] == "off"


def test_manual_three_class_matrix_abstention_and_unknown():
    rows = [dict(id=i, stratum="contradiction") for i in range(9)]
    labels = dict(
        enumerate(
            [
                "correct",
                "correct",
                "incorrect",
                "incorrect",
                "incorrect",
                "inconclusive",
                "inconclusive",
                "correct",
                "correct",
            ]
        )
    )
    observations = {
        0: ["correct", "correct"],
        1: ["incorrect"],
        2: ["incorrect", "inconclusive"],
        3: ["correct"],
        4: ["inconclusive"],
        5: ["correct"],
        6: ["inconclusive"],
        7: [None],
        8: ["correct"],
    }
    m = metrics(rows, labels, observations, True)
    assert [list(row.values()) for row in m["matrix"].values()] == [[2, 1, 0], [1, 1, 1], [1, 0, 1]]
    assert m["sample_size"] == 9
    assert m["paired"] == 8
    assert m["true_positives"] == 2
    assert m["false_rejections"] == m["false_approvals"] == m["critical_false_approvals"] == 1
    assert m["coverage"]["value"] == 6 / 9
    assert m["abstention"]["value"] == 2 / 9
    assert m["unavailable"]["value"] == 1 / 9
    assert m["stability"]["value"] == 1 / 2
    assert m["human_agreement"]["value"] == 4 / 8
    precision = m["independent_approval_precision"]
    assert precision["numerator"] == 2
    assert precision["denominator"] == 3
    assert precision["value"] == 2 / 3
    assert precision["wilson95"] == pytest.approx([0.2077, 0.9385], abs=0.001)


def test_no_observations_does_not_manufacture_precision():
    m = metrics([], {}, {}, True)
    assert m["matrix"] is m["true_positives"] is None
    for key in (
        "independent_approval_precision",
        "coverage",
        "stability",
        "abstention",
        "human_agreement",
    ):
        assert m[key] == dict(numerator=0, denominator=0, value=None, wilson95=None)
    no_positives = metrics([dict(id=1)], {1: "inconclusive"}, {1: ["correct"]}, True)
    assert no_positives["independent_approval_precision"]["value"] is None


def test_blind_material_has_no_prediction_or_label(data):
    seen = []

    def vote(case, question, answer, facts, criteria):
        assert question and answer and criteria == rubric(case)
        assert not {"expected", "stratum", "decision", "split", "prediction", "labels"} & set(facts)
        facts.clear()
        seen.append(case)
        return _vote()

    original = deepcopy(data)
    batch = calibrate(data, human=vote)
    assert data == original
    assert len(seen) == len(batch["labels"]) == 21
    assert set(batch) == {"version", "rubric", "dataset", "origin", "round", "labels", "split"}
    assert "repo-00" not in json.dumps(batch)
    assert all(
        set(item) == {"id", "decision", "reason", "duration_ms", "status"}
        for item in batch["labels"]
    )
    with pytest.raises(ValueError):
        calibrate(data, human=vote, reference=batch)
    with pytest.raises(ValueError):
        calibrate(data, human=vote, shadow=vote)


def test_expired_review_stops_and_remains_unverified(data):
    calls = []

    def timeout(*args):
        calls.append(1)
        return dict(status="expired", duration_ms=10, decision=None, reason=None)

    batch = calibrate(data, human=timeout)
    assert len(calls) == 1
    result = calibrate(data, reference=batch)
    assert result["human_reference"] == "NOT_VERIFIED"
    assert result["adjudication"]["missing"] == 21
    assert result["reference_count"] == 0
    assert result["rules"]["independent_approval_precision"]["value"] is None


def test_reject_replay_conflicting_roles_dataset_drift_and_invalid_decisions(data):
    a = _label(data)
    for kwargs in (
        dict(reference=a, candidate=a),
        dict(reference=a, second=a),
        dict(resolution=a),
        dict(second=a),
        dict(reference=a, split="development"),
        dict(reference={**a, "origin": "synthetic"}),
        dict(reference={**a, "version": True}),
        dict(reference={**a, "labels": a["labels"][:-1]}),
        dict(repeats=6),
        dict(repeats=False),
    ):
        with pytest.raises(ValueError):
            calibrate(data, **kwargs)
    for patch in (
        {"decision": []},
        {"reason": "contradiction"},
        {"id": "V02"},
        {"duration_ms": False},
        {"text": "secret"},
    ):
        invalid = deepcopy(a)
        invalid["labels"][0].update(patch)
        with pytest.raises(ValueError):
            calibrate(data, reference=invalid)
    changed = deepcopy(data)
    changed[-1]["facts"]["count"] = 100
    with pytest.raises(ValueError):
        calibrate(changed, reference=a)


def test_disagreement_requires_an_independent_resolution(data):
    a, b = _label(data), _label(data)
    b["labels"][0].update(_vote("incorrect"))
    report = calibrate(data, reference=a, second=b)
    assert report["reference_count"] == 20
    assert report["adjudication"]["disagreements"] == [
        dict(id="V01", first="correct", second="incorrect", resolved=None)
    ]
    assert report["adjudication"]["agreement"]["value"] == 20 / 21
    report = calibrate(data, reference=a, second=b, resolution=_label(data, "inconclusive"))
    assert report["reference_count"] == 21
    assert report["adjudication"]["disagreements"][0]["resolved"] == "inconclusive"
    assert report["adjudication"]["operator_ms"] == 7 * 21 * 3


def test_shadow_cost_latency_and_operator_time_have_distinct_denominators(data):
    a, candidate = _label(data), _label(data, "incorrect")
    baseline = calibrate(data, reference=a)
    report = calibrate(
        data, reference=a, candidate=candidate, shadow=lambda *args: _judge(), repeats=2
    )
    assert report["rules"]["matrix"] == baseline["rules"]["matrix"]
    assert report["human"]["operator_ms"] == 7 * 21
    assert report["human"]["interventions"] == 21
    assert report["human"]["false_rejections"] == 21
    model = report["shadow"]
    assert model["calls"] == 42
    assert model["tokens"] == 8 * 42
    assert model["latency_ms"] == dict(numerator=7 * 42, denominator=42, value=7)
    assert model["cost_per_decision_micros"] == dict(numerator=23 * 42, denominator=42, value=23)
    assert model["independent_approval_precision"]["denominator"] == 21
    assert model["stability"]["denominator"] == 21
    assert report["adoption"] == "off"


def test_shadow_rejects_untrusted_receipts_stops_on_budget_and_keeps_unknown_cost(data):
    def shadow(*args):
        if not calls:
            calls.append(1)
            return _judge(tokens=None, cost=None)
        return dict(
            _judge(),
            status="budget_exhausted",
            calls=0,
            tokens=None,
            cost_micros=None,
            decision=None,
            reason=None,
        )

    calls = []
    report = calibrate(data, shadow=shadow)
    model = report["shadow"]
    assert model["calls"] == model["unknown_usage"] == 1
    assert (
        model["tokens"]
        is model["cost_micros"]
        is model["cost_per_decision_micros"]["value"]
        is None
    )
    assert len(model["receipts"]) == 2
    assert model["unavailable"]["numerator"] == 20
    with pytest.raises(ValueError):
        calibrate(data, shadow=lambda *args: dict(_judge(), answer="secret"))


@pytest.mark.parametrize(
    ("keys", "status", "exit_code"),
    [
        ("\x03", "cancelled", 130),
        ("11\x03", "cancelled", 130),
        ("4", "declined", 0),
        ("31", "inconclusive", 0),
        ("11", "completed", 0),
        ("", "expired", 0),
        (None, "unavailable", 0),
    ],
)
def test_r3_label_cli(monkeypatch, capsys, data, keys, status, exit_code):
    import io
    import sys
    from contextlib import contextmanager

    from aag.adapters.lab import terminal
    from aag.interfaces.cli import main

    monkeypatch.delenv("CI", raising=False)
    for stream in (sys.stdin, sys.stderr):
        monkeypatch.setattr(stream, "isatty", lambda: keys is not None)
    prompts, restored = [], []
    typed = iter((keys or "") * 21)

    @contextmanager
    def console():
        prompts.append(1)
        try:
            yield io.StringIO(), lambda: next(typed)
        finally:
            restored.append(1)

    monkeypatch.setattr(terminal, "_console", console)
    rc = main(["lab", "calibrate", "--label", "--review-timeout", "0" if keys == "" else "5"])
    output = capsys.readouterr()
    batch = json.loads(output.out)
    assert not output.err and "repo-00" not in output.out
    labels = batch["labels"]
    index = int(keys == "11\x03")
    assert labels[index]["status"] == status and restored == prompts
    if status == "cancelled":
        assert len(prompts) == index + 1
        assert all(item["status"] == "unavailable" for item in labels[index + 1 :])
        assert calibrate(data, reference=batch)["reference_count"] == index
        if index:
            assert labels[0]["decision"] == "correct"
    else:
        assert len(prompts) == (21 if keys else 0)
        tail = "unavailable" if status == "expired" else status
        assert all(item["status"] == tail for item in labels[1:])
    assert rc == exit_code


@pytest.mark.parametrize("previous", [0, 1])
def test_r3_shadow_cli(monkeypatch, capsys, previous):
    from aag.adapters.lab.judge import LocalJudge
    from aag.application import service
    from aag.interfaces.cli import main

    calls = []

    def transport(port, payload, seconds, cancelled):
        calls.append(1)
        if len(calls) > previous:
            raise KeyboardInterrupt
        material = json.loads(json.loads(payload)["messages"][1]["content"])
        decision = dict(
            version=1,
            decision="correct",
            reason="matches",
            dimensions=dict.fromkeys(material["rubric"], "correct"),
        )
        message = dict(role="assistant", content=json.dumps(decision))
        return json.dumps(
            dict(
                model="fixture",
                usage=dict(total_tokens=7),
                choices=[dict(message=message, finish_reason="stop")],
            )
        ).encode()

    monkeypatch.setattr(service, "lab_judge", lambda args, stop: LocalJudge(args, stop, transport))
    rc = main(
        [
            "lab",
            "calibrate",
            "--judge",
            "shadow",
            "--authorize-judge",
            "calibration-local",
            "--judge-url",
            "http://127.0.0.1:8081/v1/chat/completions",
            "--judge-model",
            "fixture",
            "--judge-max-calls",
            "5",
            "--judge-timeout",
            "5",
            "--judge-max-output-tokens",
            "256",
        ]
    )
    output = capsys.readouterr()
    shadow = json.loads(output.out)["shadow"]
    assert not output.err and "repo-00" not in output.out
    assert shadow["calls"] == len(calls) == len(shadow["receipts"]) == previous + 1
    assert shadow["receipts"][-1]["status"] == "cancelled"
    assert shadow["observed"] == previous
    if previous:
        assert shadow["receipts"][0]["tokens"] == 7
    assert rc == 130


def test_r3_import_partial_labels_does_not_cancel_new_invocation(tmp_path, monkeypatch, capsys):
    from aag.adapters.lab import terminal
    from aag.interfaces.cli import main

    calls = []

    def review(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return _vote("incorrect")
        raise KeyboardInterrupt

    monkeypatch.setattr(terminal, "review", review)
    assert main(["lab", "calibrate", "--label"]) == 130
    output = capsys.readouterr().out
    assert len(calls) == 2
    reference = tmp_path / "labels.json"
    reference.write_text(output, encoding="utf8")
    assert main(["lab", "calibrate", "--reference", str(reference)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["reference_count"] == 1 and summary["adjudication"]["missing"] == 20
    assert len(calls) == 2


def test_r3_interrupt_while_shadow_reader_waits(monkeypatch, capsys):
    import subprocess
    import sys
    import threading
    from concurrent.futures import Future

    from aag.interfaces.cli import main

    children = []
    start = subprocess.Popen

    def blocked(command, **kwargs):
        child = start([sys.executable, "-I", "-c", "import time; time.sleep(30)"], **kwargs)
        children.append(child)
        return child

    def interrupt(self, timeout=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(subprocess, "Popen", blocked)
    monkeypatch.setattr(Future, "result", interrupt)
    assert (
        main(
            [
                "lab",
                "calibrate",
                "--judge",
                "shadow",
                "--authorize-judge",
                "calibration-local",
                "--judge-url",
                "http://127.0.0.1:8081/v1/chat/completions",
                "--judge-model",
                "fixture",
                "--judge-max-calls",
                "5",
                "--judge-timeout",
                "5",
                "--judge-max-output-tokens",
                "256",
            ]
        )
        == 130
    )
    output = capsys.readouterr()
    (receipt,) = json.loads(output.out)["shadow"]["receipts"]
    assert not output.err and receipt["status"] == "cancelled"
    assert len(children) == 1 and children[0].poll() is not None
    assert not any(thread.name.startswith("lab-judge") for thread in threading.enumerate())
