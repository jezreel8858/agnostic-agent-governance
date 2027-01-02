"""Only the local, sanitized projection feeds the static HTML report."""

from html import unescape
from types import SimpleNamespace

import pytest

from aag.interfaces import cli, lab


@pytest.mark.parametrize("status,exceptions,failed,code", [
    ("completed", [], 0, 0),
    ("stopped", [{"reason": "incomplete", "next": "resume"}], 0, 3),
    ("completed", [{"reason": "wrong_scope", "next": "stop_and_review_scope"}], 1, 1),
])
def test_insights_is_offline_and_keeps_exit_status(monkeypatch, capsys, status, exceptions, failed, code):
    metrics = {"failed": failed, "passed": 0, "credits": None, "latency_ms": 0}
    summary = {
        "schema_version": "1", "id": "synthetic", "state": status,
        "metrics": metrics, "exceptions": exceptions,
        "matrix": [{"layer": "sdk", "model": "<script>&", "metrics": metrics,
                    "events": ["sensitive"]}], "prompt": "sensitive",
    }
    def command(options):
        assert options["action"] == "insights" and options["id"] == "synthetic"
        return summary

    monkeypatch.setattr(lab, "laboratory", lambda runtime: SimpleNamespace(command=command))
    args = cli.parse_command(["lab", "insights", "--id", "synthetic", "--format", "html"])
    assert lab.run_lab(args) == code
    output = capsys.readouterr().out
    assert output.startswith("<!doctype html>") and "default-src 'none'" in output
    assert "<script" not in output and "&lt;script&gt;&amp;" in output
    assert "sensitive" not in output and "https:" not in output
    assert "Pendências" in unescape(output) and "sem dado" in output and "<td>0</td>" in output
    assert all(item["next"] in output for item in exceptions)


def test_html_is_not_an_output_for_private_event_streams():
    with pytest.raises(SystemExit):
        cli.parse_command(["lab", "result", "--format", "html"])
