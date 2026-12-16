"""The installed wheel exercises the complete happy path on the CI matrix."""

import importlib.util
import json
import socket
import subprocess
import tempfile

import pytest

from aag.interfaces.cli import main


def test_self_test_refuses_temporary_directory_in_project(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    assert main(["self-test", "--offline"]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "failed"
    assert output["items"][0]["message"] == "temporary_inside_workspace"
    assert not list(temp.iterdir())


@pytest.mark.parametrize("sdk", [False, True])
def test_offline_isolation_and_failed_child(tmp_path, monkeypatch, capsys, sdk):
    temp = tmp_path / "temporary"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.setenv("AAG_CONFIG_FILE", str(tmp_path / "missing.toml"))
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("TEST_SECRET", "private-value")
    find = importlib.util.find_spec
    def probe_timeout(report):
        report["items"].append({"status": "failed", "code": "mcp_probe_timeout"})
        report["status"] = "failed"

    available = object() if sdk else None
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: available if name == "mcp" else find(name))
    monkeypatch.setattr("aag.interfaces.mcp.probe_transport", probe_timeout)
    original = subprocess.run
    children = []

    def fail_resume(command, *args, **kwargs):
        if "resume" in command:
            children.append(kwargs["env"])
            raise subprocess.CalledProcessError(2, command, stderr=b"private-value")
        return original(command, *args, **kwargs)

    def offline(*args, **kwargs):
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(subprocess, "run", fail_resume)
    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    assert main(["self-test", "--offline"]) == 1
    stdout = capsys.readouterr().out
    assert "private-value" not in stdout and tmp_path.name not in stdout
    assert len(children) == 1 and not {"TEST_SECRET", "AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"} & children[0].keys()
    result = json.loads(stdout)
    assert result["status"] == "failed"
    items = {row["code"]: row for row in result["items"]}
    if sdk:
        assert items["mcp_stdio"]["message"] == "mcp_probe_timeout"
    else:
        assert items["mcp_stdio"]["status"] == "skipped" and items["mcp_stdio"]["message"]
    failed = {"resume_new_process", "mcp_stdio"} if sdk else {"resume_new_process"}
    assert {code for code, row in items.items() if row["status"] == "failed"} == failed
    assert items["authorization_and_freshness"]["status"] == items["host_integrity"]["status"] == "passed"
    assert list(tmp_path.iterdir()) == [temp] and not list(temp.iterdir())
