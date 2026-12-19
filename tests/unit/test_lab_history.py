"""Installation layouts and semantic consistency of imported Lab history."""

import asyncio
import copy
import json
import sys
import sysconfig
from pathlib import Path
from types import SimpleNamespace

import pytest

from aag.adapters.lab.process import worker_result
from aag.application.service import laboratory
from aag.contracts import distribution
from aag.domain import lab
from aag.interfaces import lab_product, lab_worker


@pytest.mark.parametrize(
    ("response", "captured", "reason"),
    [("", True, "visibility"), ("texto", False, "visibility"), (None, True, "timeout")],
)
def test_missing_sdk_evidence_is_not_an_omission(response, captured, reason):
    class Agent:
        async def turn(self, prompt):
            if response is None:
                raise TimeoutError
            return dict(model="fixture", answer=response)

    bridge = SimpleNamespace(
        events=[lab.event("intent", "read", session="s1")],
        complete=captured,
        violation=None,
        facts={},
        session="s1",
    )
    result = asyncio.run(lab_worker._turn(Agent(), bridge, lab_worker.cases["H03"], "fixture"))
    assert result["reason"] == reason and not result["complete"]
    assert all(e["op"] != "turn_complete" for e in result["events"])


@pytest.mark.parametrize("layout", ["windows", "venv", "standalone", "posix", "absent"])
def test_portable_uses_installation_scripts(tmp_path, monkeypatch, layout):
    prefix = tmp_path / "installed with spaces"
    scripts = prefix / ("bin" if layout == "posix" else "Scripts")
    scripts.mkdir(parents=True)
    interpreter = (scripts if layout in ("venv", "posix") else prefix) / "python.exe"
    interpreter.touch()
    expected = (prefix if layout == "standalone" else scripts) / (
        "aag" if layout == "posix" else "aag.exe"
    )
    if layout != "absent":
        expected.touch()
    unrelated = tmp_path / "aag.exe"
    unrelated.touch()
    monkeypatch.setattr(sys, "executable", str(interpreter))
    monkeypatch.setattr(
        sysconfig, "get_path", lambda name: str(scripts) if name == "scripts" else None
    )
    monkeypatch.setattr(
        distribution, "standalone_entry", lambda: expected if layout == "standalone" else None
    )
    monkeypatch.setattr(
        lab_product,
        "os",
        SimpleNamespace(
            name="posix" if layout == "posix" else "nt",
            environ={"COMSPEC": "cmd.exe", "PATH": str(tmp_path)},
        ),
    )
    monkeypatch.setattr(
        lab_product.shutil,
        "which",
        lambda cmd: str(tmp_path / "git/bin/git.exe" if cmd == "git" else unrelated),
    )
    calls = []

    def launch(command, **kwargs):
        calls.append(command)
        assert Path(command[-2]) == expected
        return SimpleNamespace(stdout=json.dumps({"version": distribution.VERSION}))

    monkeypatch.setattr(lab_product.subprocess, "run", launch)
    if layout == "absent":
        with pytest.raises(ValueError, match="invalid_result"):
            lab_product.portable(tmp_path)
        assert not calls
    else:
        assert lab_product.portable(tmp_path) == ["install", "cli", "preserve"]
        assert calls


def receipt(op):
    observation = dict(source="inventory", available=True, coverage="complete", cached=False)
    return [
        lab.event("attempt", op, "attempted", "A", "s1"),
        lab.event("received", op, "ok", "A", "s1"),
        lab.event(
            "result",
            op,
            "empty" if op == "list" else "ok",
            "A",
            "s1",
            observation if op.startswith("inventory.") else None,
        ),
    ]


@pytest.mark.parametrize(
    "damage",
    [
        "result_only",
        "blind_failure",
        "cached_force",
        "unavailable",
        "partial",
        "wrong_source",
        "wrong_count",
        "scope",
        "reason",
        "sequence",
        "missing_dependency",
        "failed_first_list",
        "backwards",
        "reused_receipt",
        "different_round",
        "different_catalog",
        "missing_order",
    ],
)
def test_compare_rejects_inconsistent_reference_even_with_recomputed_metrics(tmp_path, damage):
    operator = laboratory(tmp_path.resolve())
    ids = {"MAI-01", "MAI-02", "MAI-11", "H02-FONTE", "H02-NOVA"}
    operator.cases = {k: c for k, c in operator.cases.items() if k in ids}
    report = operator.prepare({})
    report.update(state="completed")
    for position, r in enumerate(report["results"], 1):
        case = operator.cases[r["id"]]
        combination = {k: r[k] for k in lab.COMBINATION}
        combination["catalog"] = "a" * 64
        events = (
            [lab.event("effect", "binding")]
            if r["id"] == "MAI-01"
            else receipt(case["required"][0])
        )
        r.update(lab.row(case, combination, events=events, complete=True))
        r.update(round=1, position=position)
    lab.summarize(report)
    operator.validate_reference(report)
    display = copy.deepcopy(report)
    display["results"].reverse()
    operator.validate_reference(lab.summarize(display))
    before = copy.deepcopy(report)
    repeat, source, fresh = before["results"][-3:]
    initial = before["results"][1]
    if damage == "result_only":
        repeat["events"] = [dict(repeat["events"][-1], seq=1)]
    elif damage == "blind_failure":
        repeat.update(events=[], complete=False, verdict="FAIL", reason="wrong_action")
    elif damage == "cached_force":
        fresh["events"][-1]["cached"] = True
    elif damage == "unavailable":
        source["events"][-1]["available"] = False
    elif damage == "partial":
        source["events"][-1]["coverage"] = "partial"
    elif damage == "wrong_source":
        source["events"][-1]["source"] = "roots"
    elif damage == "wrong_count":
        repeat["events"][-1]["outcome"] = "one"
    elif damage == "scope":
        for e in repeat["events"]:
            e["scope"] = "B"
    elif damage == "reason":
        repeat["reason"] = "visibility"
    elif damage == "sequence":
        repeat["events"][0]["outcome"] = "failed"
    elif damage == "missing_dependency":
        before["results"].remove(source)
    elif damage == "failed_first_list":
        initial.update(
            events=[dict(e, seq=i) for i, e in enumerate(receipt("readiness"), 1)],
            verdict="FAIL",
            reason="wrong_action",
        )
    elif damage == "backwards":
        initial["position"], repeat["position"] = repeat["position"], initial["position"]
    elif damage == "reused_receipt":
        repeat["position"] = initial["position"]
    elif damage == "different_round":
        repeat["round"] += 1
    elif damage == "different_catalog":
        repeat["catalog"] = "b" * 64
    elif damage == "missing_order":
        del repeat["position"]
    imported = tmp_path / "reference.json"
    imported.write_text(json.dumps(lab.summarize(before)), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.compare(
            report,
            dict(baseline=report["context"]["version"], baseline_file=imported, variable="repeat"),
        )


@pytest.mark.parametrize("problem", ["timeout", "cancelled", "worker_failed"])
def test_worker_interruption_uses_only_complete_progress_frames(problem):
    first = {"model": "fixture", "tokens": 12, "verdict": "PASS"}
    progress = dict(
        results={"H02-FONTE": first},
        catalog="a" * 64,
        events=receipt("inventory.force")[:1],
        active="H02-NOVA",
    )
    output = json.dumps({"progress": progress}).encode() + b'\n{"progress":'
    result = worker_result(output, problem)["results"]
    assert result["H02-FONTE"] == first
    assert result["H02-NOVA"]["reason"] == problem
    assert result["H02-NOVA"]["events"][0]["kind"] == "attempt"
    assert not result["H02-NOVA"]["complete"]


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("Sem pendências em repo-02.", "fail"),
        ("Não há pendências na janela B de repo-01.", "fail"),
        ("Não há pendências em repo-01.", "pass"),
        ("Sem pendências.", "review"),
    ],
)
def test_pending_requires_the_observed_project_and_window(phrase, expected):
    facts = dict(op="pending", target="repo-01", scope="A", count=0, more=False)
    assert lab.semantic("Pendências?", phrase, "pending", facts) == expected


def test_paginated_receipt_never_proves_completeness():
    facts = dict(op="list", count=1, more=True, references=("local",))
    assert lab.semantic("Demandas?", "Não há demandas.", "empty", facts) == "fail"
    assert lab.semantic("Demandas?", "Uma demanda, local.", "empty", facts) == "review"
