"""Restart with only the local operator's pending output, never a provider replay."""

import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from test_work_items import CREATE, approve, call
from test_work_items import bound as bound

from aag.application.service import GovernanceService, initialize_project
from aag.contracts.capabilities import tool_names
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces.cli import main


@pytest.fixture(autouse=True)
def private_configuration(tmp_path, monkeypatch):
    config = tmp_path / "operator.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))


@pytest.fixture
def reader(bound, monkeypatch):
    service, provider = bound
    provider.policy = replace(provider.policy, connection_id="reader", operations=("read", "search"))
    monkeypatch.setattr(GovernanceService, "_item_mode", lambda _: "read")
    return service, provider


def _cli(service):
    return ["--workspace", str(service.workspace), "--runtime-dir", str(service.paths.state.parent),
            "--config", str(service.paths.config_file)]


def _recover(service, run_id, expected):
    # A fresh interpreter has no injected provider. Recovery must be independent
    # of the connection, project mode and original process's in-memory state.
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"),
               PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [sys.executable, "-m", "aag", *_cli(service), "work-item", "recover-read", run_id],
        cwd=service.workspace.parent, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == expected, (result.stdout, result.stderr)
    payload = result.stderr if expected == 2 else result.stdout
    assert payload.startswith("{"), payload
    return json.loads(payload)


@pytest.mark.parametrize(("action", "target"), [("read", {"key": "DEMO-1"}),
                                               ("search", {"text": "private-filter"})])
def test_pending_reference_recovers_interrupted_collection_in_new_process(reader, capsys, action, target):
    service, provider = reader
    collect = provider.collect
    calls = []

    def interrupt(query):
        calls.append(query)
        raise SystemExit(23)

    provider.collect = interrupt
    with pytest.raises(SystemExit):
        call(service, action, project="DEMO", fields=["summary"], **target)
    assert main([*_cli(service), "pending"]) == 0
    [pending] = json.loads(capsys.readouterr().out)["items"]
    assert pending["status"] == "running"
    run_id = pending["run_id"]
    original = service.store.get(run_id)
    assert original["request"]["capability"] == "work_item." + action
    with pytest.raises(GovernanceError) as generic:
        service.reconcile(run_id)
    assert generic.value.code == "work_item_route_required"
    with pytest.raises(GovernanceError):
        call(service, "recover-read", run_id=run_id)
    catalog = tool_names(settings={"mcp": {"capabilities": ["work_items", "work_item_publication"]}})
    assert "work_item_recover_read" not in catalog
    assert service.store.get(run_id) == original
    history = service.store.events(run_id)
    receipt = _recover(service, run_id, 1)
    assert receipt == {
        "schema_version": "1", "run_id": run_id, "request_id": original["request_id"],
        "request_digest": original["request_digest"], "status": "failed", "reason": "READ_INTERRUPTED",
    }
    assert service.store.events(run_id)[:len(history)] == history
    assert service.store.get(run_id)["result"]["reason"] == "READ_INTERRUPTED"
    assert not service.pending()["items"] and len(calls) == 1
    provider.collect = collect
    fresh = call(service, action, project="DEMO", fields=["summary"], **target)
    assert fresh["status"] == "succeeded" and fresh["run_id"] != run_id and provider.reads == 1


def test_legacy_unknown_read_is_recoverable_only_in_its_original_workspace(reader):
    service, provider = reader

    def interrupt(query):
        raise SystemExit

    provider.collect = interrupt
    with pytest.raises(SystemExit):
        call(service, "read", project="DEMO", key="DEMO-1")
    [pending] = service.pending()["items"]
    run_id = pending["run_id"]
    # Pre-fix failures during provider revalidation left this v1 result,
    # without a verification field. Populate it via the original lifecycle.
    previous = service.store.advance(
        run_id, service.store.get(run_id)["revision"], "needs_reconciliation",
        result={"schema_version": "1", "outcome": "unknown",
                "error": {"code": "work_items_unavailable", "message": "Observation interrupted"}},
        evidence={"source": "work_item_adapter", "verification": {"kind": "collection",
                                                                  "digest": canonical_digest({})}},
    )
    other = service.workspace.parent / "second"
    other.mkdir()
    initialize_project(other, "demo")
    second = GovernanceService(other, service.paths.state.parent, service.paths.config_file)
    assert _recover(second, run_id, 2)["error"]["code"] == "run_not_found"
    assert not second.pending()["items"]
    assert service.store.get(run_id) == previous
    assert _recover(service, run_id, 1)["reason"] == "READ_INTERRUPTED"
    assert not service.pending()["items"]


def test_active_collection_holds_workspace_lock_against_operator_process(reader):
    service, provider = reader
    started, release = threading.Event(), threading.Event()
    collect = provider.collect

    def waiting(query):
        started.set()
        assert release.wait(90)
        return collect(query)

    provider.collect = waiting
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(call, service, "read", project="DEMO", key="DEMO-1")
        try:
            assert started.wait(30)
            [pending] = service.pending()["items"]
            assert pending["status"] == "running"
            assert _recover(service, pending["run_id"], 2)["error"]["code"] == "workspace_busy"
            assert service.pending()["items"] == [pending]
        finally:
            release.set()
        assert active.result()["status"] == "succeeded"
    assert provider.reads == 1 and not service.pending()["items"]


def test_read_recovery_cannot_clear_an_uncertain_publication(bound):
    service, provider = bound
    approved = approve(service, CREATE)
    provider.failure = "after"
    assert call(service, "execute")["status"] == "needs_reconciliation"
    run_id = approved["run_id"]
    before = service.store.get(run_id)
    assert _recover(service, run_id, 2)["error"]["code"] == "read_recovery_not_allowed"
    assert service.store.get(run_id) == before
    assert call(service, "reconcile")["reason"] == "IDENTITY_REQUIRED"
    with pytest.raises(GovernanceError):
        call(service, "execute")
    assert provider.calls == 1
