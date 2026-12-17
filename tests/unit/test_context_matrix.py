"""Structural checks for the offline benchmark, without registering audit hooks in pytest."""

import json
import sqlite3

import pytest

pytest.importorskip("mcp")

from mcp.types import CallToolResult, TextContent

from benchmarks.context_matrix import response_metrics
from benchmarks.experience import size
from benchmarks.mcp_catalog import catalog_metrics
from scripts.discovery_check import Counters, configure_window


@pytest.mark.parametrize("ecosystem", [True, False])
def test_disposable_fixture_ignores_external_runtime(tmp_path, monkeypatch, ecosystem):
    root = tmp_path.resolve()
    external = root / "external"
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(external))
    project = root / "repo-00"
    project.mkdir()
    groups = ["parallel", "ecosystem"] if ecosystem else ["parallel"]
    options = configure_window(root, [project], groups, ecosystem)
    actual = options["ecosystem"].registry.paths.state.parent if ecosystem else options["runtime_dir"]
    assert actual == root / "runtime" and not external.exists()


@pytest.mark.parametrize("error", [True, False])
def test_reports_bytes_and_duplication_without_keeping_payloads(error):
    data = {"value": "privado – não guardar"}
    text = "falha" if error else json.dumps(data, indent=2)
    result = CallToolResult(
        content=[TextContent(type="text", text=text)], structuredContent=data, isError=error,
    )
    metrics = response_metrics(result)
    assert metrics["text_repeats_structured"] != error
    assert metrics["structured_bytes"] == size(data)
    assert metrics["content_bytes"] == size([{"type": "text", "text": text}])
    assert metrics["result_bytes"] == len(result.model_dump_json(by_alias=True, exclude_none=True).encode())
    assert "privado" not in str(metrics)


def test_distinct_arguments_are_not_charged_as_exact_repeats():
    context = {"type": "object", "title": "first"}
    forms = [context, dict(reversed(context.items())), {**context, "title": "second"}]
    tools = [
        {"name": "work_context" if not i else f"other{i}", "description": "",
         "inputSchema": {"properties": {"work_context": schema}}}
        for i, schema in enumerate(forms)
    ]
    report = catalog_metrics(tools)
    assert report["repeated_argument_bytes"] == size(context)
    assert report["context_argument_bytes"] == sum(map(size, forms))
    assert report["schema_bytes"] == size(tools)


def test_count_sql_statements_without_paths_or_values_and_restore_on_cancel(tmp_path):
    counters = Counters(tmp_path)
    connect = sqlite3.connect
    with pytest.raises(InterruptedError), counters.measure() as counts:
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE events (name TEXT)")
            db.execute("INSERT INTO events VALUES (?)", ("privado",))
            db.execute("SELECT name FROM events").fetchall()
        finally:
            db.close()
        raise InterruptedError
    assert sqlite3.connect is connect and counters.active is None
    assert counts["sql_reads"] == 1 and counts["sql_writes"] == 2
    assert "privado" not in str(counts) and str(tmp_path) not in str(counts)
