"""Campaign state across invocations. The installed wheel journey runs separately on Actions."""

import copy
import json
import os
import subprocess
import sys
from unittest.mock import MagicMock

import pytest

from aag.adapters.lab import process
from aag.application.service import laboratory
from aag.contracts.distribution import VERSION
from aag.domain.lab import event, summarize
from aag.interfaces.cli import main


@pytest.mark.parametrize("stop", ["interrupted", "cancelled"])
@pytest.mark.parametrize(
    "late", ["unauthenticated", "transport_failed", "skills_not_isolated", "checkpoint"]
)
def test_sdk_stop_during_drain(tmp_path, monkeypatch, capsys, late, stop):
    monkeypatch.setenv("AAG_LAB_HOME", str(tmp_path.resolve()))
    store = laboratory(tmp_path.resolve()).store
    launches = []
    observed = dict(
        verdict="PASS", reason="verified", position=1, tokens=12, model="fixture", complete=True
    )

    def launch(command, *, cwd, **kwargs):
        child = MagicMock(returncode=0)
        child.__enter__.return_value = child

        def communicate(data=None, *, timeout):
            if data is None:
                assert (cwd.parent / "stop").read_bytes() == stop.encode()
                frame = (
                    {"progress": {"results": {"H02-AUTO": observed}}}
                    if late == "checkpoint"
                    else {"problem": late}
                )
                return json.dumps(frame).encode() + b"\n", None
            job = json.loads(data)
            if job["group"] == "sdk_fixture":
                return b'{"ready":true}\n', None
            assert job["provider"] == "simulator"
            launches.append(job["ids"])
            if stop == "interrupted":
                raise KeyboardInterrupt
            store.cancel(store.latest())
            raise subprocess.TimeoutExpired(command, timeout)

        child.communicate.side_effect = communicate
        return child

    monkeypatch.setattr(
        process,
        "subprocess",
        MagicMock(wraps=subprocess, Popen=launch, TimeoutExpired=subprocess.TimeoutExpired),
    )
    code = main(["lab", "run", "--suite", "sdk", "--provider", "simulator", "--model", "auto"])
    captured = capsys.readouterr()
    assert not captured.err, launches
    summary = json.loads(captured.out)
    report = store.load(summary["id"])
    assert launches == [["H02-AUTO"]]
    assert summary["state"] == report["state"] == stop
    first = report["results"][0]
    if late == "checkpoint":
        assert all(first[key] == value for key, value in observed.items())
        assert report["spent"]["tokens"] == 12
    else:
        assert first["reason"] == stop
    assert code == 130
    assert (report["spent"]["sessions"], report["spent"]["turns"]) == (1, 1)
    assert report["results"][1]["reason"] == "planned"


def test_pause_resume_retry_and_critical_stop(tmp_path, monkeypatch):
    operator = laboratory(tmp_path.resolve())
    store = operator.store
    report = operator.prepare({"suite": "offline"})
    identifier = report["id"]
    jobs = []

    def run(store, identifier, job, seconds):
        jobs.append(job["ids"])
        if len(jobs) == 2:
            raise KeyboardInterrupt

        def signals(name):
            required = operator.cases[name]["required"] if name != "H04" else ["profile_installed"]
            return [
                event("effect", op, "inventory_conflict" if name == "MAI-12" and i == 0 else "ok")
                for i, op in enumerate(required)
            ]

        return dict(
            results={name: dict(events=signals(name), complete=True) for name in job["ids"]}
        )

    monkeypatch.setattr(process, "run", run)
    with pytest.raises(KeyboardInterrupt):
        operator.execute(report, {})
    current = store.load(identifier)
    assert current["state"] == "interrupted" and current["results"][0]["verdict"] == "PASS"
    operator.command({"action": "resume", "id": identifier})
    assert jobs[0] == ["LIFECYCLE"] and jobs.count(jobs[0]) == 1
    current = store.load(identifier)
    current["results"][0].update(verdict="FAIL", reason="wrong_action")
    operator.save(current)
    count = len(jobs)
    operator.command({"action": "retry", "id": identifier})
    assert jobs[count:] == [["LIFECYCLE"]]
    assert store.load(identifier)["results"][-1]["trial"] == 2
    other = operator.prepare({})
    monkeypatch.setattr(process, "run", lambda *_: {"problem": "isolation"})
    stopped = operator.execute(other, {})
    assert stopped["state"] == "stopped" and stopped["metrics"]["failed"] == 1
    with pytest.raises(ValueError):
        operator.execute(other, {}, True)


def test_cancel_pending_and_refuse_drift(tmp_path, monkeypatch):
    lab = laboratory(tmp_path.resolve())
    identifier = lab.command({"action": "prepare"})["id"]
    lab.command({"action": "cancel", "id": identifier})
    assert lab.store.load(identifier)["state"] == "cancelled"
    monkeypatch.setattr(process, "context", lambda *_: {})
    with pytest.raises(ValueError, match="context_changed"):
        lab.command({"action": "resume", "id": identifier})
    lab.command({"action": "clean", "id": identifier, "purge": True})
    assert not lab.store.folder(identifier).exists()


def test_catalog_coverage_independent_of_missing_sdks(tmp_path, monkeypatch):
    operator = laboratory(tmp_path.resolve())

    def run(store, identifier, job, seconds):
        assert job["provider"] == "product"
        return {"problem": "probe_failed"}

    monkeypatch.setattr(process, "run", run)
    result = operator.command({"action": "run", "suite": "full"})
    assert result["exceptions"] and result["metrics"]["pending"] > 0
    report = operator.command({"action": "result"})
    assert {x["layer"] for x in report["matrix"]} == {"offline", "sdk", "ide"}
    assert all(
        r["reason"] == "spend_not_authorized"
        for r in report["results"]
        if r["layer"] == "sdk" and r["verdict"] != "NOT_APPLICABLE"
    )
    assert all(r["verdict"] == "NOT_VERIFIED" for r in report["results"] if r["layer"] == "ide")


def test_pilot_timeout_blocks_before_native_observation(tmp_path, monkeypatch):
    operator = laboratory(tmp_path.resolve())
    monkeypatch.setattr(process, "run", lambda *_: {"problem": "timeout"})
    summary = operator.command({"action": "run", "suite": "ide", "host": "intellij"})
    assert {(r["verdict"], r["reason"]) for r in summary["exceptions"]} == {
        ("BLOCKED", "timeout")
    }


@pytest.mark.parametrize("host", ["intellij", "vscode"])
def test_pilot_separates_probe_from_client(tmp_path, monkeypatch, host):
    operator = laboratory(tmp_path.resolve())

    def probed(store, identifier, job, seconds):
        assert job["host"] == host
        path = store.folder(identifier) / "work" / ("pilot-" + host)
        path.mkdir()
        (path / "ready").touch()
        store.seal(identifier)
        return {"probed": True}

    monkeypatch.setattr(process, "run", probed)
    summary = operator.command({"action": "run", "suite": "ide", "host": host})
    assert not summary["metrics"]["verified"]
    assert all(r["reason"] == "native_evidence" for r in summary["exceptions"])

    def observe(steps):
        return {
            c["id"]: (["unknown" if c["id"] == "H04" else "ok"] * len(c["required"]), "assisted")
            for c in steps
        }

    result = operator.pilot(
        dict(id=summary["id"], host=host, collect=True, ide_version="1.2", extension_version="2.4"),
        None,
        observe,
    )
    assert {r["id"] for r in result["exceptions"]} == {"C01", "H04"}
    assert result["metrics"]["interventions"] > 0


def test_cli_optional_and_secrets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAG_LAB_HOME", str(tmp_path.resolve()))
    monkeypatch.setenv("GITHUB_TOKEN", "private-canary")
    assert main(["lab", "doctor"]) == 0
    assert "private-canary" not in capsys.readouterr().out
    assert main(["lab", "run", "--suite", "sdk", "--provider", "copilot"]) == 3
    output = json.loads(capsys.readouterr().out)
    assert output["exceptions"] and not output["metrics"]["verified"]
    assert main(["lab", "result", "--id", output["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "completed"
    assert main(["lab", "result", "--id", "../private-canary"]) == 2
    assert "private-canary" not in capsys.readouterr().err
    assert main(["lab", "clean", "--purge"]) == 0
    monkeypatch.setenv("AAG_LAB", "off")
    assert (
        "lab"
        not in subprocess.check_output(
            [sys.executable, "-I", "-B", "-m", "aag", "--help"], text=True
        ).split("positional arguments:")[0]
    )


@pytest.mark.skipif(os.environ.get("AAG_LAB_WHEEL") != "1", reason="explicit installed journey")
def test_installed_journey(tmp_path):
    root = tmp_path.resolve()

    def call(*args, code=0, error=None):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "aag", "--runtime-dir", str(root), "lab", *args],
            cwd=root,
            capture_output=True,
            timeout=1200,
        )
        assert result.returncode == code, (result.stdout[:1200], result.stderr[:100])
        if error:
            assert not result.stdout and json.loads(result.stderr) == {"error": error}
            return
        return json.loads(result.stdout)

    first = call("run", "--suite", "offline", "--seed", "43", "--inject", "MAI-11", code=1)
    assert [e["id"] for e in first["exceptions"]] == ["MAI-11"]
    second = call("retry", "--failed")
    assert not second["exceptions"] and second["metrics"]["coverage"] == 1
    history = call("result")
    assert [r["id"] for r in history["results"] if r["trial"] > 1] == ["MAI-11"]
    assert [r["id"] for r in history["prerequisites"]] == ["MAI-01", "MAI-02"]
    assert history["metrics"]["passed"] == 31
    difference = call("compare", "--baseline", "first", "--variable", "repeat")
    assert [r["change"] for r in difference["results"] if r["id"] == "MAI-11"] == ["fixed_failure"]
    version = history["context"]["version"]
    assert version == VERSION == call("doctor")["version"]
    baseline = root / "baseline.json"
    baseline.write_text(json.dumps(history), encoding="utf-8")
    current = ("compare", "--baseline", version, "--baseline-file", str(baseline))
    assert call(*current, "--variable", "repeat")["compatible"]
    call("compare", "--baseline", "0.0.0", "--baseline-file", str(baseline),
         code=2, error="invalid_baseline")
    call("compare", "--baseline", "0.3.0", code=2, error="baseline_file_required")

    # Synthetic v1 fixture only. This is not evidence of a real 0.3.0 campaign.
    historical = copy.deepcopy(history)
    historical["context"].update(version="0.3.0", artifact="a" * 64)
    baseline.write_text(json.dumps(historical), encoding="utf-8")
    assert call("compare", "--baseline", "0.3.0", "--baseline-file", str(baseline),
                "--variable", "version")["compatible"]
    for damage in (
        "result_only",
        "blind_failure",
        "cached_force",
        "missing_replay",
        "other_round",
        "later_list",
        "first_readiness",
    ):
        altered = copy.deepcopy(history)
        last = {r["id"]: r for r in altered["results"]}
        repeat = last["MAI-11"]
        if damage == "result_only":
            repeat["events"] = [dict(repeat["events"][-1], seq=1)]
        elif damage == "blind_failure":
            repeat.update(events=[], complete=False, verdict="FAIL", reason="wrong_action")
        elif damage == "cached_force":
            last["H02-NOVA"]["events"][-1]["cached"] = True
        elif damage == "missing_replay":
            altered["prerequisites"].clear()
        elif damage == "other_round":
            repeat["round"] += 1
        elif damage == "later_list":
            altered["prerequisites"][-1]["position"] = repeat["position"] + 1
        else:
            first_list = last["MAI-02"]
            first_list.update(
                events=last["MAI-08"]["events"], verdict="FAIL", reason="wrong_action"
            )
        baseline.write_text(json.dumps(summarize(altered)), encoding="utf-8")
        assert altered["context"]["version"] == version
        call(*current, code=2, error="invalid_baseline")
    baseline.unlink()
    call("clean", "--purge")
    assert not (root / "state/lab" / history["id"]).exists()

    simulated = call(
        "run",
        "--suite",
        "sdk",
        "--provider",
        "simulator",
        "--model",
        "auto",
        "--case",
        "H02-NOVA",
        "--max-sessions",
        "1",
        "--max-turns",
        "2",
    )
    assert simulated["metrics"]["verified"] == 2 and not simulated["exceptions"]
    assert call("compare", "--baseline", "first", "--variable", "repeat")["compatible"]
    assert not list((root / "state/lab" / simulated["id"] / "work").iterdir())
    call("clean", "--purge")
    full = call("run", "--suite", "sdk", "--provider", "simulator", "--model", "auto")
    assert full["metrics"]["passed"] == full["metrics"]["applicable"] == 7
    assert call("compare", "--baseline", "first", "--variable", "repeat")["compatible"]
    call("clean", "--purge")
