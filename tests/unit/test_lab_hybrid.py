"""The same single synthetic turn feeds the automatic, private and comparative views."""

import asyncio
import copy
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from aag.adapters.lab import process
from aag.adapters.lab.judge import LocalJudge
from aag.adapters.lab.storage import read_labels, read_report
from aag.application.service import laboratory
from aag.domain import lab
from aag.interfaces import lab_worker
from aag.interfaces.cli import main

OPTS = dict(action="run", suite="sdk", case="H03", provider="simulator", model="auto")
GRANT = dict(
    judge="shadow",
    judge_model="fixture-1",
    judge_url="http://127.0.0.1:8111/v1/chat/completions",
    judge_max_calls=1,
    judge_timeout=5,
    judge_max_output_tokens=512,
    authorize_judge="synthetic-local",
)
CORRECT = dict(status="completed", decision="correct", reason="matches", duration_ms=120001)
DOUBT = "Não há demandas. Talvez haja uma demanda."
WRONG = "Há uma demanda."
SECRET = " sigilo-final."
FACTS = dict(op="list", scope="A", outcome="empty", more=False, count=0, references=[])


def setup(tmp_path, monkeypatch, answer, *, missing=False):
    service = laboratory(tmp_path.resolve())
    history = []
    turns = []

    async def turn(question):
        turns.append(question)
        return dict(answer=answer + SECRET, model="fixture", tokens=12)

    def simulate(store, campaign, job, seconds):
        events = [
            lab.event("intent", "read", session="s1"),
            lab.event("attempt", "list", "attempted", "A", "s1"),
            lab.event("received", "list", "ok", "A", "s1"),
            lab.event("result", "list", "empty", "A", "s1"),
        ]
        bridge = NS(events=events, violation=None, complete=True, facts=FACTS)
        item = asyncio.run(lab_worker._turn(NS(turn=turn), bridge, service.cases["H03"], "fixture"))
        result = dict(results={"H03": dict(item, position=1)}, catalog="a" * 64)
        if "review" in job and not missing:
            result["_private"] = {
                "H03": dict(
                    campaign=campaign,
                    trial=job["review"]["H03"],
                    facts=FACTS,
                    answer=answer + SECRET,
                    truncated=False,
                )
            }
        return result

    def opinion(case, question, text, facts, rubric, **kwargs):
        current = service.store.load(service.store.latest())
        history.append((current, case, question, text, facts, rubric))
        return CORRECT

    def respond(port, payload, seconds, cancelled):
        data = json.loads(json.loads(payload)["messages"][1]["content"])
        result = dict(
            version=1,
            decision="correct",
            reason="matches",
            dimensions=dict.fromkeys(data["rubric"], "correct"),
        )
        msg = dict(role="assistant", content=json.dumps(result))
        return json.dumps(
            dict(
                model="fixture-1",
                choices=[dict(finish_reason="stop", message=msg)],
                usage=dict(total_tokens=9),
            )
        ).encode()

    transport = Mock(side_effect=respond)
    service.reviewer = opinion
    service.judge_factory = lambda args, stop: (
        LocalJudge(args, stop, transport) if args.get("judge") == "shadow" else None
    )
    monkeypatch.setattr(process, "run", simulate)
    return service, turns, history, transport


@pytest.mark.parametrize(
    "answer,verdict", [(DOUBT, "NOT_VERIFIED"), (WRONG, "FAIL"), ("Não há demandas.", "PASS")]
)
def test_t13_t14_t20_t25_t26_t37_t38_single_turn(tmp_path, monkeypatch, answer, verdict, capsys):
    op, turns, history, transport = setup(tmp_path, monkeypatch, answer)
    summary = op.command(dict(OPTS, **GRANT, human_review="all"))
    report = op.store.load(summary["id"])
    op.validate_reference(report)
    (row,) = report["results"]
    assert len(turns) == 1 and report["spent"]["turns"] == 1 and report["spent"]["tokens"] == 12
    assert report["spent"]["seconds"] < 120
    checkpoint, case, question, text, facts, criteria = history[0]
    assert (case, question, text, facts) == ("H03", turns[0], answer + SECRET, FACTS)
    assert "demands" in criteria
    assert "human_review" not in checkpoint["results"][0]
    assert checkpoint["results"][0]["verdict"] == row["verdict"] == verdict
    assert row["human_review"]["decision"] == "correct"
    assert row["dimensions"]["factual_review"] == "PASS"
    assert transport.call_count == int(answer == DOUBT)
    if answer == DOUBT:
        assert row["shadow"]["decision"] == "correct" and row["shadow"]["tokens"] == 9
        assert row["shadow"]["cost_micros"] is None
    public = [checkpoint, report, summary]
    for action in ("insights", "diagnose"):
        view = op.command(dict(action=action, id=report["id"]))
        assert view["evaluations"] == summary["evaluations"]
        public.append(view)
    assert SECRET not in json.dumps(public) and turns[0] not in json.dumps(
        public, ensure_ascii=False
    )
    assert not any(
        SECRET.encode() in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()
    )
    assert capsys.readouterr() == ("", "")


def test_t24_unavailable_and_t48_offline_reversal(tmp_path, monkeypatch):
    op, turns, history, transport = setup(tmp_path, monkeypatch, DOUBT, missing=True)
    first = op.command(dict(OPTS, **GRANT, human_review="ambiguous"))
    identifier = first["id"]
    before = op.store.load(identifier)["results"][0]
    assert before["human_review"]["status"] == before["shadow"]["status"] == "unavailable"
    assert before["verdict"] == "NOT_VERIFIED"
    assert not history and not transport.called
    op.command(dict(action="retry", id=identifier))
    report = op.store.load(identifier)
    old, new = report["results"]
    assert len(turns) == 2 and old == before
    assert new["trial"] == 2 and "shadow" not in new and "human_review" not in new
    assert not op.compare(report, dict(baseline="first", variable="repeat"))[
        "evaluators_compatible"
    ]
    op.command(dict(action="clean", id=identifier))
    assert op.store.load(identifier)["results"] == report["results"]


def test_t28_t29_bound_immutable_receipt(tmp_path, monkeypatch):
    op, *_ = setup(tmp_path, monkeypatch, WRONG)
    identifier = op.command(dict(OPTS, human_review="all"))["id"]
    report = op.store.load(identifier)
    for field, value in [
        ("trial", 2),
        ("case", "H02-AUTO"),
        ("campaign", "b" * 24),
        ("reason", "incomplete"),
        ("provider", "codex"),
        ("duration_ms", 15),
    ]:
        other = copy.deepcopy(report)
        other["results"][0]["human_review"][field] = value
        with pytest.raises(ValueError, match="invalid_history"):
            op.save(other)
    del report["results"][0]["human_review"]
    with pytest.raises(ValueError, match="invalid_history"):
        op.save(report)


def test_t45_legacy_without_additions(tmp_path, monkeypatch):
    op, *_ = setup(tmp_path, monkeypatch, WRONG)
    current = op.store.load(op.command(OPTS)["id"])
    legacy = copy.deepcopy(current)
    old = legacy["results"][0]
    del old["evaluation"], old["dimensions"]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(legacy))
    assert read_report(path) == legacy
    op.validate_reference(legacy)
    assert "evaluation_policy" in lab.compare(legacy, current, "version")["differences"]
    assert old["verdict"] == "FAIL" and len(legacy["metrics"]) == 15


def test_t19_review_cancel_does_not_erase_automatic_result(tmp_path, monkeypatch):
    op, turns, _, transport = setup(tmp_path, monkeypatch, DOUBT)
    op.reviewer = Mock(side_effect=KeyboardInterrupt)
    summary = op.command(dict(OPTS, **GRANT, human_review="ambiguous"))
    (row,) = op.store.load(summary["id"])["results"]
    assert summary["state"] == "interrupted" and len(turns) == 1
    assert row["human_review"]["status"] == "cancelled" and row["verdict"] == "NOT_VERIFIED"
    transport.assert_not_called()


def test_label_import_is_closed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CI", "true")
    assert main(["lab", "calibrate", "--label"]) == 0
    labels = json.loads(capsys.readouterr().out)
    assert labels["origin"] == "human" and all(r["decision"] is None for r in labels["labels"])
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(labels))
    assert main(["lab", "calibrate", "--reference", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["human_reference"] == "NOT_VERIFIED"
    path.write_text('{"labels":[],"labels":[]}')
    with pytest.raises(ValueError):
        read_labels(path)


def test_no_opinion_on_missing_final_or_absent_trace(tmp_path, monkeypatch):
    op, *_ = setup(tmp_path, monkeypatch, DOUBT)
    identifier = op.command(dict(OPTS, human_review="all"))["id"]
    for changes in (
        dict(
            composition_diagnostic=dict(
                strategy="final_answer_missing", text_items=0, intermediate_items=0, final_items=0
            )
        ),
        dict(events=[]),
    ):
        report = op.store.load(identifier)
        report["results"][0].update(changes)
        with pytest.raises(ValueError, match="invalid_history"):
            op.save(report)
