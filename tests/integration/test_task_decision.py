"""Operator-only decision tests use simulated terminal input in disposable projects."""

import io
import json
import sys

import pytest
import test_tasks
import yaml

from aag.domain.errors import GovernanceError
from aag.interfaces import cli, task_decision

project = test_tasks.project


def terminal(monkeypatch, response):
    monkeypatch.setattr(task_decision, "_terminal", lambda: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO(response))


@pytest.mark.parametrize("answer,decision", [
    ("REFUSE\n", "refused"), ("", "cancelled"), ("\n", "cancelled"),
    ("approve\n", "cancelled"), ("APPROVE", "cancelled"),
    ("DETAILS\nAPPROVE\n", "approved"),
])
def test_local_decision_is_exact_and_never_executes(project, monkeypatch, capsys, answer, decision):
    prepared = project.prepare_task(test_tasks.task_payload())
    terminal(monkeypatch, answer)
    receipt = task_decision.decide(project, "fix-answer", 1)
    shown = capsys.readouterr().err
    assert all(field in shown for field in (prepared["proposal_digest"], "answer.txt", "+after",
                                           "check.py", "timeout_seconds", "risk", "proposal_revision"))
    assert receipt["proposal_digest"] == prepared["proposal_digest"]
    assert receipt["decision"] == decision
    assert (project.task_status("fix-answer", 1)["approval"] is not None) == (decision == "approved")
    assert (project.workspace / "answer.txt").read_text() == "before"
    assert not (project.workspace / "executions.txt").exists()


def test_default_preview_preserves_exact_arguments_before_choice(project, monkeypatch, capsys):
    config = project.workspace / ".aag/project.yaml"
    data = yaml.safe_load(config.read_bytes())
    arguments = ["# sum\nprint(2 + 3)", r"# sum\nprint(2 + 3)", "space ", "\x1b[31m"]
    data["checks"]["focused"]["argv"].extend(arguments)
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    project.prepare_task(test_tasks.task_payload())
    terminal(monkeypatch, "REFUSE\n")
    result = task_decision.decide(project, "fix-answer", 1)
    shown = capsys.readouterr().err.partition("DETAILS / APPROVE")[0]
    argv, = [line.strip().removeprefix("argv  ") for line in shown.splitlines()
             if line.strip().startswith("argv  ")]
    assert json.loads(argv)[-4:] == arguments
    assert "\x1b" not in shown and result["decision"] == "refused"
    assert project.task_status("fix-answer", 1)["approval"] is None


def test_local_decision_fails_closed_on_drift_while_waiting(project, monkeypatch):
    project.prepare_task(test_tasks.task_payload())
    terminal(monkeypatch, "")
    def changed():
        (project.workspace / "dependency.txt").write_text("changed")
        return "APPROVE\n"
    monkeypatch.setattr(sys.stdin, "readline", changed)
    with pytest.raises(GovernanceError, match="current proposal"):
        task_decision.decide(project, "fix-answer", 1)
    assert project.task_status("fix-answer", 1)["approval"] is None


def test_local_decision_cannot_be_piped(project, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("APPROVE\n"))
    args = cli.parse_command(["task", "decide", "fix-answer", "--revision", "1"])
    with pytest.raises(GovernanceError, match="private terminal"):
        cli._project_command(args, project)
