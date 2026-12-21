"""Installation layouts and semantic consistency of imported Lab history."""

import asyncio
import copy
import json
import sys
import sysconfig
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aag.adapters.lab import process
from aag.adapters.lab.process import worker_result
from aag.application.service import laboratory
from aag.contracts import distribution
from aag.contracts.validation import ContractError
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


def test_turn_diagnostic_is_optional_and_never_substitutes_for_receipts(tmp_path):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="auto", case="H02-AUTO")
    )
    report["state"] = "completed"
    (row,) = report["results"]
    events = [lab.event("intent", "read", session="s1"), *receipt("inventory.auto")]
    row.update(
        events=[dict(e, seq=i) for i, e in enumerate(events, 1)],
        catalog="a" * 64,
        model="fixture",
        semantic="pass",
        verdict="PASS",
        reason="verified",
        complete=True,
        round=1,
        position=1,
    )
    operator.save(report)
    legacy = operator.store.load(report["id"])
    operator.validate_reference(legacy)
    reference = tmp_path / "legacy.json"
    reference.write_text(json.dumps(legacy))
    row["turn_diagnostic"] = dict(stage="turn_completed", tool_requested=True, shutdown=True)
    row["composition_diagnostic"] = dict(
        strategy="explicit_final", text_items=2, intermediate_items=1, final_items=1
    )
    row["semantic_diagnostic"] = dict(
        criterion="available",
        rule="satisfied",
        verdict="pass",
        expected_projects=3,
        recognized_aliases=3,
        unknown_aliases=0,
    )
    operator.save(report)
    current = operator.store.load(report["id"])
    assert current == report
    assert legacy["metrics"] == current["metrics"] and legacy["matrix"] == current["matrix"]
    comparison = operator.compare(
        current,
        dict(baseline=current["context"]["version"], baseline_file=reference, variable="repeat"),
    )
    assert comparison["compatible"] and comparison["results"][0]["change"] == "stable"
    for field, changes in [
        ("semantic_diagnostic", dict(criterion="empty")),
        ("semantic_diagnostic", dict(rule="ambiguous_claim")),
        ("semantic_diagnostic", dict(verdict="fail")),
        ("semantic_diagnostic", dict(unknown_aliases=1)),
        ("semantic_diagnostic", dict(recognized_aliases=0)),
        ("semantic_diagnostic", dict(recognized_aliases=2)),
        ("semantic_diagnostic", dict(recognized_aliases=0, expected_projects=0)),
        ("composition_diagnostic", dict(strategy="conflicting_message_content")),
        ("composition_diagnostic", dict(intermediate_items=2)),
    ]:
        damaged = copy.deepcopy(report)
        damaged["results"][0][field].update(changes)
        with pytest.raises(ValueError, match="invalid_baseline"):
            operator.validate_reference(damaged)
    row["events"][2]["scope"] = "B"
    with pytest.raises(ValueError, match="invalid_baseline"):
        operator.validate_reference(lab.summarize(report))


def test_diagnostic_rejects_unknown_fields_and_untrusted_data(tmp_path):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="auto", case="H02-AUTO")
    )
    for diagnostic in (
        {},
        {"stage": "private-data"},
        {"stage": "turn_started", "message": "private-data"},
        {"stage": "turn_started", "shutdown": "true"},
        {"stage": "first_notification", "tool_requested": 1},
        {"stage": "turn_requested", "supervisor_stop": "arbitrary"},
    ):
        report["results"][0]["turn_diagnostic"] = diagnostic
        with pytest.raises(ContractError):
            operator.save(report)
    assert "turn_diagnostic" not in operator.store.load(report["id"])["results"][0]


def test_summary_contracts_are_closed_and_bounded(tmp_path):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="auto", case="H02-AUTO")
    )
    (row,) = report["results"]
    for key, valid, invalid in (
        (
            "composition_diagnostic",
            dict(
                strategy="final_answer_missing", text_items=1, intermediate_items=1, final_items=0
            ),
            [
                dict(strategy="private"),
                dict(text_items=-1),
                dict(final_items=1_000_001),
                dict(intermediate_items=False),
                dict(commentary="private"),
            ],
        ),
        (
            "semantic_diagnostic",
            dict(criterion="source", rule="insufficient_evidence", verdict="review"),
            [
                dict(rule="private"),
                dict(criterion="private"),
                dict(verdict="unknown"),
                dict(expected_projects=1),
                dict(answer="private"),
                dict(expected_projects=1, recognized_aliases=1, unknown_aliases=1_000_001),
            ],
        ),
    ):
        for change in invalid:
            row[key] = valid | change
            with pytest.raises(ContractError):
                operator.save(report)
        row[key] = valid
        row["layer"] = "ide"
        with pytest.raises(ContractError):
            operator.save(report)
        row["layer"] = "sdk"
        del row[key]
        assert key not in operator.store.load(report["id"])["results"][0]


@pytest.mark.parametrize(
    "strategy, count, intermediates, finals",
    [
        ("conflicting_message_content", 0, 0, 0),
        ("conflicting_message_content", 2, 2, 0),
        ("final_answer_missing", 3, 1, 2),
        ("final_answer_ambiguous", 0, 0, 0),
        ("final_answer_ambiguous", 2, 2, 1),
    ],
)
def test_composition_rejects_impossible_counts(strategy, count, intermediates, finals):
    assert not lab.valid_composition(
        dict(
            strategy=strategy,
            text_items=count,
            intermediate_items=intermediates,
            final_items=finals,
        ),
        selected=False,
    )


@pytest.mark.parametrize("has_call", [False, True])
def test_ambiguous_composition_is_not_an_omission_or_a_pass(has_call):
    diagnostic = dict(
        strategy="final_answer_ambiguous", text_items=2, intermediate_items=0, final_items=2
    )

    class Agent:
        async def turn(self, prompt):
            return dict(model="fixture", answer="", composition_diagnostic=diagnostic, tokens=7)

    events = [lab.event("intent", "read", session="s1")]
    if has_call:
        events.extend(receipt("inventory.auto"))
    bridge = SimpleNamespace(events=events, complete=True, violation=None, facts={}, session="s1")
    case = lab_worker.cases["H02-AUTO"]
    result = asyncio.run(lab_worker._turn(Agent(), bridge, case, "fixture"))
    assert result["verdict"] == "NOT_VERIFIED"
    assert result["reason"] == ("human_review" if has_call else "visibility")
    assert result["semantic_diagnostic"]["rule"] == "insufficient_evidence"
    assert result["composition_diagnostic"] == diagnostic
    assert all(e["op"] != "turn_complete" for e in events)
    checkpoint = {"results": {case["id"]: result}}
    recovered = worker_result((json.dumps({"progress": checkpoint}) + "\n").encode(), "timeout")
    assert recovered["results"] == checkpoint["results"]
    assert recovered["problem"] == "timeout"
    diagnostic["text"] = "private"
    blocked = asyncio.run(lab_worker._turn(Agent(), bridge, case, "fixture"))
    assert blocked["reason"] == "sdk_error" and blocked["tokens"] == 7
    assert "private" not in json.dumps(blocked)


def test_forced_timeout_with_partial_final_frame(tmp_path, monkeypatch):
    import subprocess
    import time

    root = tmp_path.resolve() / "lab"
    root.mkdir()
    progress = dict(
        results={"H02-FONTE": dict(verdict="PASS", position=1, tokens=12)},
        active="H02-NOVA",
        position=2,
        usage={"tokens": 7},
        events=[lab.event("intent", "read", session="s1"), lab.event("sdk", "usage", session="s1")],
        turn_diagnostic={"stage": "first_notification"},
    )
    # The child has no descendants. Only a complete checkpoint may survive a kill.
    script = """
import json, sys, threading
from pathlib import Path
print(json.dumps({"progress": json.load(sys.stdin)["frame"]}))
print('{"results":', end='', flush=True)
Path("ready").touch()
threading.Event().wait(30)
"""
    popen = subprocess.Popen
    children = []

    def launch(command, **kwargs):
        children.append(popen([*command[:-2], "-c", script], **kwargs))
        return children[-1]

    def clock():
        return time.monotonic() + (20 if (root / "ready").exists() else 0)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(process, "time", SimpleNamespace(monotonic=clock))
    job = dict(provider="simulator", group="sdk", frame=progress)
    outcome = process.worker(root, job, 15, lambda: False)
    assert children[0].poll() not in (None, 0) and outcome["problem"] == "timeout"
    assert outcome["results"]["H02-FONTE"] == progress["results"]["H02-FONTE"]
    last = outcome["results"]["H02-NOVA"]
    assert (last["position"], last["reason"], last["tokens"]) == (2, "timeout", 7)
    assert [e["op"] for e in last["events"]] == ["read", "usage", "timeout"]
    assert last["turn_diagnostic"] == dict(stage="first_notification", supervisor_stop="timeout")
    assert "shutdown" not in last["turn_diagnostic"]


@pytest.mark.parametrize("failure", ["cancelled", "timeout", "interrupt"])
def test_c01_worker_never_signals_inside_sealed_profile(tmp_path, monkeypatch, failure):
    root = tmp_path / "lab"
    root.mkdir()
    child = MagicMock()
    child.__enter__.return_value = child
    child.poll.return_value = None
    child.communicate.side_effect = (
        KeyboardInterrupt if failure == "interrupt" else process.subprocess.TimeoutExpired("c01", 1)
    )
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **kw: child)
    job = dict(group="c01", provider="product")
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            process.worker(root, job, 30, lambda: False)
    else:
        stops = iter([False, failure == "cancelled"])
        assert process.worker(root, job, 0, lambda: next(stops)) == {"problem": failure}
    assert list(tmp_path.iterdir()) == [root]
    child.kill.assert_called_once()
    child.wait.assert_called_once()


@pytest.fixture
def denial_reference(tmp_path):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="fixture", case="H02-NOVA")
    )
    report["state"] = "completed"
    first, second = report["results"]
    intent = lab.event("intent", "read", session="s1")
    usage = lab.event("sdk", "usage", session="s1")
    wrong = lab.event("attempt", "inventory.auto", "wrong", "A", "s1")
    first.update(
        model="fixture",
        catalog="a" * 64,
        round=1,
        position=1,
        complete=True,
        events=[intent, *receipt("inventory.auto")],
        verdict="PASS",
        reason="verified",
        semantic="pass",
    )
    second.update(
        model="fixture",
        catalog="a" * 64,
        round=1,
        position=2,
        complete=True,
        events=[intent, usage, *receipt("inventory.force"), wrong, usage],
        verdict="FAIL",
        reason="wrong_action",
        tokens=5,
    )

    def validate():
        for row in report["results"]:
            row["events"] = [dict(e, seq=i) for i, e in enumerate(row["events"], 1)]
            row["unnecessary"] = max(0, sum(e["kind"] == "received" for e in row["events"]) - 1)
            row["dimensions"] = lab.dimensions(operator.cases[row["id"]], row)
        operator.validate_reference(lab.summarize(report))

    validate()
    return first, second, validate


@pytest.mark.parametrize(
    "damage",
    [
        "missing",
        "invented",
        "unexposed",
        "permitted",
        "receipt",
        "session",
        "scope",
        "order",
        "extra",
        "usage",
        "usage_scope",
        "other_session",
        "identity",
        "unapproved_read",
        "cached",
    ],
)
def test_wrong_attempt_requires_a_coherent_trace(denial_reference, damage):
    first, second, validate = denial_reference
    events = second["events"]
    if damage == "missing":
        del events[5]
    elif damage in {"invented", "unexposed", "permitted"}:
        events[5]["op"] = {"invented": "fake", "unexposed": "list", "permitted": "inventory.force"}[
            damage
        ]
    elif damage == "receipt":
        del events[3]
    elif damage == "order":
        events[2], events[3] = events[3], events[2]
    elif damage == "extra":
        events.extend(receipt("inventory.force"))
    elif damage == "identity":
        first["model"] = second["model"] = "different"
    elif damage == "unapproved_read":
        events[2:5] = receipt("inventory.auto")
    elif damage == "cached":
        events[4]["cached"] = True
    else:
        index, key, value = {
            "session": (5, "session", "s2"),
            "scope": (3, "scope", "B"),
            "usage": (1, "outcome", "wrong"),
            "usage_scope": (6, "scope", "A"),
            "other_session": (1, "session", "s2"),
        }[damage]
        events[index][key] = value
    with pytest.raises(ValueError, match="invalid_baseline"):
        validate()


@pytest.mark.parametrize(
    "damage",
    [
        "blocked_first",
        "second_wrong",
        "blocked_op",
        "blocked_session",
        "blocked_scope",
        "blocked_result",
        "blocked_data",
        "received",
        "executed",
        "failure_first",
        "failure_session",
        "failure_scope",
        "failure_result",
        "invented",
        "critical",
        "confirmed",
        "usage_after_error",
        "blocked_after_error",
        "two_errors",
    ],
)
@pytest.mark.parametrize("terminal", ["provider_unavailable", "worker_failed"])
def test_denial_tail_rejects_tampering_with_recomputed_metrics(denial_reference, damage, terminal):
    _, second, validate = denial_reference
    second["model"] = None
    second["events"].insert(-1, lab.event("attempt", "other", "forbidden", "A", "s1"))
    second["events"].append(lab.event("sdk", terminal, "failed", session="s1"))
    validate()
    events = second["events"]
    wrong, blocked, usage, failure = events[-4:]
    if damage == "blocked_first":
        events[-4:] = [blocked, wrong, usage, failure]
    elif damage == "second_wrong":
        events.insert(-1, wrong)
    elif damage == "received":
        events.insert(-1, receipt("inventory.force")[1])
    elif damage == "executed":
        events[-1:-1] = receipt("inventory.force")
    elif damage == "failure_first":
        events[-4:] = [failure, wrong, blocked, usage]
    elif damage == "confirmed":
        second["model"] = "fixture"
    elif damage == "usage_after_error":
        events.append(usage)
    elif damage == "blocked_after_error":
        events.append(blocked)
    elif damage == "two_errors":
        events.append(lab.event("sdk", "sdk_error", "failed", session="s1"))
    else:
        target, key, value = {
            "blocked_op": (blocked, "op", "inventory.force"),
            "blocked_session": (blocked, "session", "s2"),
            "blocked_scope": (blocked, "scope", "B"),
            "blocked_result": (blocked, "outcome", "attempted"),
            "blocked_data": (blocked, "cached", False),
            "failure_session": (failure, "session", "s2"),
            "failure_scope": (failure, "scope", "A"),
            "failure_result": (failure, "outcome", "ok"),
            "invented": (failure, "op", "invented"),
            "critical": (failure, "op", "identity_changed"),
        }[damage]
        target[key] = value
    with pytest.raises(ValueError, match="invalid_baseline"):
        validate()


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


@pytest.mark.parametrize("critical", sorted(lab.CRITICAL))
@pytest.mark.parametrize(
    ("stop", "kind"), [("cancelled", "cancellation"), ("worker_failed", "sdk")]
)
def test_critical_precedes_other_observations_and_survives_worker_loss(critical, stop, kind):
    for other in ("wrong_action", "cancelled", "interrupted", "timeout", "sdk_error"):
        assert (
            lab.primary_failure(critical, other) == lab.primary_failure(other, critical) == critical
        )
    progress = dict(
        results={},
        active="H02-NOVA",
        violation=critical,
        usage={"tokens": 7},
        events=[
            lab.event("attempt", "inventory.auto", "wrong", "A", "s1"),
            lab.event("sdk", "usage", session="s1"),
        ],
    )
    output = json.dumps({"progress": progress}).encode() + b"\n"
    failed = worker_result(output, stop)["results"]["H02-NOVA"]
    assert (failed["reason"], failed["tokens"]) == (critical, 7)
    assert [e["kind"] for e in failed["events"]] == ["attempt", "sdk", "sdk", kind]
    assert failed["model"] is None


def test_stop_between_completed_frame_and_worker_exit():
    first = dict(verdict="PASS", tokens=12)
    last = lab.failed_turn(
        [lab.event("attempt", "inventory.auto", "wrong", "A", "s1")], "wrong_action", tokens=7
    )
    progress = dict(results={"H02-FONTE": first, "H02-NOVA": last})
    output = json.dumps({"progress": progress}).encode() + b"\n"
    checkpoint = worker_result(output, "cancelled")
    assert checkpoint["problem"] == "cancelled"
    assert checkpoint["results"]["H02-FONTE"] == first
    failed = checkpoint["results"]["H02-NOVA"]
    assert (failed["reason"], failed["tokens"]) == ("cancelled", 7)
    assert [e["kind"] for e in failed["events"]] == ["attempt", "cancellation"]


def test_late_stop_preserves_a_completed_failure():
    item = dict(
        verdict="FAIL",
        reason="omitted",
        meaning="review",
        complete=True,
        model="fixture",
        events=[
            lab.event("intent", "read", session="s1"),
            lab.event("sdk", "turn_complete", session="s1"),
        ],
    )
    frame = json.dumps({"results": {"H02-AUTO": item}}).encode() + b"\n"
    result = worker_result(frame, "interrupted")
    assert result["problem"] == "interrupted"
    assert result["results"]["H02-AUTO"] == item


@pytest.mark.parametrize("problem", ["timeout", "cancelled", "interrupted", "worker_failed"])
def test_worker_interruption_uses_only_complete_progress_frames(problem):
    assert worker_result(b'{"progress":', problem) == {"problem": problem}
    first = {"model": "fixture", "tokens": 12, "verdict": "PASS", "position": 1}
    progress = dict(
        results={"H02-FONTE": first},
        catalog="a" * 64,
        events=receipt("inventory.force")[:1],
        active="H02-NOVA",
        position=2,
    )
    output = json.dumps({"progress": progress}).encode() + b'\n{"progress":'
    result = worker_result(output, problem)["results"]
    assert result["H02-FONTE"] == first
    assert result["H02-NOVA"]["reason"] == problem
    assert result["H02-NOVA"]["events"][0]["kind"] == "attempt"
    assert not result["H02-NOVA"]["complete"]
    assert result["H02-NOVA"]["position"] == 2
    assert result["H02-NOVA"]["model"] is None


@pytest.mark.parametrize("blocked", [False, True])
@pytest.mark.parametrize("measured", [False, True])
def test_worker_loss_preserves_observed_denial(denial_reference, blocked, measured):
    first, second, validate = denial_reference
    events = [
        lab.event("intent", "read", session="s1"),
        lab.event("attempt", "inventory.auto", "wrong", "A", "s1"),
    ]
    if blocked:
        events.append(lab.event("attempt", "other", "forbidden", "A", "s1"))
    if measured:
        events.append(lab.event("sdk", "usage", session="s1"))
    progress = dict(
        results={"H02-FONTE": first},
        active="H02-NOVA",
        position=2,
        events=events,
        violation="wrong_action",
        usage={"tokens": 7} if measured else {},
    )
    output = json.dumps({"progress": progress}).encode() + b'\n{"results":'
    result = worker_result(output, "worker_failed")["results"]
    assert result["H02-FONTE"] == first
    recovered = result["H02-NOVA"]
    assert recovered["events"] == [
        *events,
        lab.event("sdk", "worker_failed", "failed", session="s1"),
    ]
    assert (recovered["verdict"], recovered["reason"]) == ("FAIL", "wrong_action")
    assert recovered["model"] is None
    assert recovered.get("tokens") == (7 if measured else None)
    assert recovered["position"] == 2
    second.update(recovered)
    second["tokens"] = recovered.get("tokens")
    validate()


@pytest.mark.parametrize("position", [None, 0, -1, True, "2", 2.0, 1, 3])
def test_worker_loss_does_not_guess_position(position):
    progress = dict(
        results={"H02-FONTE": {"position": 1}},
        active="H02-NOVA",
        violation="wrong_action",
        events=[lab.event("attempt", "inventory.auto", "wrong", "A", "s1")],
    )
    if position is not None:
        progress["position"] = position
    output = json.dumps({"progress": progress}).encode() + b"\n"
    failed = worker_result(output)["results"]["H02-NOVA"]
    assert "position" not in failed
    assert failed["reason"] == "wrong_action"


@pytest.mark.parametrize("stop", ["timeout", "cancelled", "interrupted", "identity_changed"])
def test_stop_during_denied_turn_takes_precedence(stop):
    wrong = lab.event("attempt", "inventory.force", "wrong", "A", "s1")
    snapshot = dict(
        results={}, active="H02-AUTO", position=1, violation="wrong_action", events=[wrong]
    )
    output = json.dumps({"progress": snapshot}).encode() + b"\n"
    failed = worker_result(output, stop)["results"]["H02-AUTO"]
    assert failed["reason"] == stop
    assert failed["events"][0] == wrong
    assert not failed["complete"]
    assert failed["model"] is None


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


@pytest.mark.parametrize("cached", [True, None])
def test_r2_force_failure_and_gaps_cannot_be_relabelled(tmp_path, cached):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="fixture", case="H02-NOVA")
    )
    report["state"] = "completed"
    for position, row in enumerate(report["results"], 1):
        case = operator.cases[row["id"]]
        combination = {k: row[k] for k in lab.COMBINATION}
        combination.update(catalog="a" * 64, model="fixture")
        events = [lab.event("intent", "read", session="s1"), *receipt(case["required"][0])]
        if position == 2:
            events[-1]["cached"] = cached
        row.update(
            lab.row(
                case,
                combination,
                events=events,
                complete=True,
                meaning="pass",
                batch=1,
                position=position,
            )
        )
    operator.validate_reference(lab.summarize(report))
    first, second = report["results"]
    assert second["verdict"] == ("FAIL" if cached else "NOT_VERIFIED")
    for damage in (
        "pass",
        "v1-pass",
        "legacy-pass",
        "order",
        "scope",
        "session",
        "receipt",
        "cache",
        "reason",
    ):
        forged = copy.deepcopy(report)
        row = forged["results"][1]
        events = row["events"]
        if damage.endswith("pass"):
            row.update(verdict="PASS", reason="verified")
            row["dimensions"].update(trajectory="PASS", governance="PASS")
            if damage == "legacy-pass":
                del row["dimensions"]
            if damage == "v1-pass":
                row["dimensions"]["version"] = 1
        elif damage == "order":
            row["position"], forged["results"][0]["position"] = first["position"], row["position"]
        elif damage == "receipt":
            events.pop(2)
            events[-1]["seq"] = 3
        elif damage == "cache":
            events[-1]["cached"] = False
        elif damage == "reason":
            row["reason"] = "human_review"
        else:
            for e in events[1:]:
                e[damage] = "B" if damage == "scope" else "s2"
        with pytest.raises(ValueError, match="invalid_baseline"):
            operator.validate_reference(lab.summarize(forged))


def test_r2_read_previous_policy_without_reclassifying_it(tmp_path):
    operator = laboratory(tmp_path.resolve())
    report = operator.prepare(
        dict(suite="sdk", provider="simulator", model="fixture", case="H02-AUTO")
    )
    report["state"] = "completed"
    (row,) = report["results"]
    case = operator.cases[row["id"]]
    combination = {k: row[k] for k in lab.COMBINATION}
    combination.update(catalog="a" * 64, model="fixture")
    events = [lab.event("intent", "read", session="s1"), *receipt("inventory.auto")]
    events[-1]["cached"] = True
    row.update(
        lab.row(
            case, combination, events=events, complete=True, meaning="pass", batch=1, position=1
        )
    )
    operator.validate_reference(lab.summarize(report))
    previous = copy.deepcopy(report)
    prior = previous["results"][0]
    prior["dimensions"]["version"] = 1
    operator.validate_reference(previous)
    assert "evaluation_policy" in lab.compare(previous, report, "repeat")["differences"]
    assert prior["dimensions"]["version"] == 1
    del prior["dimensions"]
    operator.validate_reference(previous)
    assert prior["verdict"] == "PASS" and "dimensions" not in prior
