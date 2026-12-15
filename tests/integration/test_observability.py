"""Local observations never change effects or relay untrusted content."""

import asyncio
import json
import subprocess
import sys

import pytest

from aag.adapters.storage.observability import writer
from aag.application.service import initialize_project
from aag.interfaces.cli import main
from aag.interfaces.mcp import create_server
from aag.interfaces.observations import Observation


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    root = tmp_path.resolve() / "secret-workspace"
    root.mkdir()
    initialize_project(root, "secret-client")
    config = root.parent / "secret-config.toml"
    config.write_text("runtime_dir='runtime'\n[observability]\nenabled=true\nmax_bytes=4096\n")
    return root, config, root.parent / "runtime" / "logs"


def test_cli_mcp_privacy_correlation_and_export(context, capsys):
    pytest.importorskip("mcp")
    root, config, logs = context
    args = ["--workspace", str(root), "--config", str(config)]
    assert main([*args, "doctor"]) == 0
    assert not logs.exists()
    capsys.readouterr()
    assert main([*args, "plan", "status", "secret-client"]) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    server = create_server(root, config_file=config)
    response = asyncio.run(server.call_tool("plan_status", {"plan_id": "secret-plan"}))
    assert response.isError
    raw = (logs / "events.jsonl").read_text()
    assert error["correlation_id"] in raw and "secret" not in raw
    assert response.structuredContent["error"]["correlation_id"] in raw
    assert {json.loads(line)["interface"] for line in raw.splitlines()} == {"mcp", "cli"}
    # Simulate untrusted extra fields, an injected operation and a torn last line.
    with (logs / "events.jsonl").open("a") as stream:
        sample = json.loads(raw.splitlines()[0])
        stream.write(json.dumps(dict(sample, token="secret-cookie")) + "\n")
        stream.write(json.dumps(dict(sample, operation="secret-command")) + "\n{")
    assert main([*args, "diagnostics", "summary", "--format", "human"]) == 0
    assert "plan_not_found" in capsys.readouterr().out
    output = root.parent / "support.json"
    assert main([*args, "diagnostics", "export", "--output", str(output)]) == 0
    body = output.read_text()
    assert "secret" not in body and "token" not in body and "sqlite3" not in body
    assert json.loads(body)["statistics"]["errors"] == 3
    assert main([*args, "diagnostics", "export", "--output", str(output)]) == 2
    assert output.read_text() == body


def test_disabled_and_failed_logging_cannot_change_decision(context, capsys):
    root, config, logs = context
    assert writer(logs, {}) is None
    assert writer(logs, {"observability": {"enabled": False}}) is None
    args = ["--workspace", str(root), "--config", str(config), "plan", "list"]
    logs.mkdir(parents=True)
    (logs / "events.jsonl").mkdir()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["plans"] == []
    assert not list((logs / "events.jsonl").iterdir())
    config.write_text("runtime_dir='runtime'\n[observability]\nenabled=false\n")
    assert main(args) == 0
    assert not (logs / "events.lock").exists()


def test_rotation_bounds_bytes_and_filters_arbitrary_values(context):
    _, _, logs = context
    sink = writer(logs, {"observability": {"enabled": True, "max_bytes": 1024}})
    for _ in range(12):
        Observation("cli", "plan.list", sink).finish({"status": "secret-prompt", "cookie": "secret"})
    files = list(logs.glob("*.jsonl"))
    assert len(files) == 2
    assert all(0 < path.stat().st_size <= 1024 and "secret" not in path.read_text() for path in files)


def test_concurrent_processes_and_sampling(context, capsys):
    root, config, logs = context
    config.write_text("runtime_dir='runtime'\n[observability]\nenabled=true\n")
    code = """
import sys
from pathlib import Path
from aag.adapters.storage.observability import writer
from aag.interfaces.observations import Observation
sink = writer(Path(sys.argv[1]), {"observability":{"enabled":True}})
for _ in range(25):
    Observation("cli", "plan.list", sink).finish({"secret":"value"})
"""
    children = [subprocess.Popen([sys.executable, "-c", code, str(logs)]) for _ in range(2)]
    try:
        assert [p.wait(timeout=45) for p in children] == [0, 0]
    finally:
        for p in children:
            if p.poll() is None:
                p.kill()
                p.wait()
    rows = [json.loads(line) for line in (logs / "events.jsonl").read_text().splitlines()]
    assert 20 <= len(rows) <= 50
    assert len({r["correlation_id"] for r in rows}) == len(rows)
    assert main(["--workspace", str(root), "--config", str(config), "diagnostics", "summary"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["count"] == len(rows) and summary["duration_ns"]["p95"] is not None
