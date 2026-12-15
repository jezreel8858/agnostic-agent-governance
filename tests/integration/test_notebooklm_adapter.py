"""Real SDK transport against a deterministic local fixture, not a NotebookLM pilot."""

import asyncio
import copy
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aag.adapters.knowledge.notebooklm import NotebookLMClient

FIXTURE = Path(__file__).parent / "fixtures" / "notebooklm_server.py"


def request(**overrides):
    return {"notebook_id": "notebook-a", "source_ids": ["source-a"], "question": "Find the contract",
            "task_id": "diagnosis-1", "source_digest": "a" * 64,
            "timeout_seconds": 20, "max_output_bytes": 4096, "max_polls": 3, **overrides}


def configuration(tmp_path, scenario="success"):
    return {"adapter": "notebooklm-mcp", "transport": "stdio", "command": sys.executable,
            "args": [str(FIXTURE)], "env": {"AAG_NOTEBOOK_FIXTURE": scenario,
                                            "AAG_NOTEBOOK_LOG": str(tmp_path / "calls.jsonl")},
            "contract_version": "0.16.9", "package_version": "0.18.2", "poll_interval_seconds": 0}


def calls(tmp_path):
    path = tmp_path / "calls.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@contextmanager
def http_provider(tmp_path, scenario="resume"):
    pytest.importorskip("mcp")
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    environment = {**os.environ, **configuration(tmp_path, scenario)["env"], "AAG_NOTEBOOK_PORT": str(port)}
    process = subprocess.Popen([sys.executable, str(FIXTURE), "--http"], env=environment,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                pytest.fail("The fixture HTTP server exited before accepting connections")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.02)
        else:
            pytest.fail("The fixture HTTP server did not start")
        yield {"adapter": "notebooklm-mcp", "transport": "streamable-http",
               "url": f"http://127.0.0.1:{port}/mcp", "headers": {"Authorization": "Bearer raw-secret"},
               "contract_version": "0.16.9", "package_version": "0.16.9", "poll_interval_seconds": 0}
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_adapter_import_does_not_require_or_load_mcp():
    result = subprocess.run([sys.executable, "-c", "import sys; import aag.adapters.knowledge.notebooklm; assert 'mcp' not in sys.modules"],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("scenario", ["success", "text"])
def test_real_stdio_uses_only_fixed_tools_and_checkpointed_explicit_scope(tmp_path, monkeypatch, scenario):
    pytest.importorskip("mcp")
    from mcp import ClientSession

    original_send = ClientSession.send_request
    methods = []

    async def observed_send(self, message, *args, **kwargs):
        methods.append(message.root.method)
        return await original_send(self, message, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", observed_send)
    config = configuration(tmp_path, scenario)
    config["env"].update({"NOTEBOOKLM_DISABLE_HEADLESS_REFRESH": "0", "NOTEBOOKLM_RPC_TRANSPORT": "cdp",
                          "NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES": "9"})
    snapshots = []

    def persist(snapshot):
        snapshots.append(copy.deepcopy(snapshot))
        if snapshot["phase"] == "submitting":
            assert calls(tmp_path) == []
        if snapshot["phase"] == "polling" and snapshot["poll_count"] == 1:
            assert sum(call["name"] == "notebook_query_start" for call in calls(tmp_path)) == 1

    result = NotebookLMClient(config).run(request(), checkpoint=persist)
    assert result["outcome"] == "succeeded", result
    logged = calls(tmp_path)
    assert "tools/list" not in methods
    assert [call["name"] for call in logged] == ["notebook_query_start", "notebook_query_status"]
    start = logged[0]["arguments"]
    assert start["source_ids"] == ["source-a"]
    assert start["new_conversation"] is True and start["conversation_id"] is None
    assert start["disable_headless"] == "1" and start["rpc_transport"] == "http" and start["retries"] == "0"
    assert snapshots[0]["submitted"] is True and snapshots[0]["start_count"] == 1
    assert snapshots[1]["query_id"] == "fixture-query"
    assert snapshots[-1]["phase"] == "completed"
    assert result["citations"] == [{"source_id": "source-a", "citation_number": 1,
                                     "quoted_text": "Literal source passage"}]
    assert result["provider"]["package_version"] == "0.18.2"
    assert result["provider"]["package_version_evidence"] == "operator_declaration"
    assert result["provider"]["server_info"]["name"] == "notebook-contract-fixture"
    assert "instructions" not in json.dumps(result) and "nlm login" not in json.dumps(result)
    assert result["metrics"]["usage"] is None and result["metrics"]["cost"] is None


def test_run_can_be_called_from_a_running_event_loop(tmp_path):
    pytest.importorskip("mcp")

    async def host_handler():
        return NotebookLMClient(configuration(tmp_path)).run(request(), checkpoint=lambda progress: None)

    assert asyncio.run(host_handler())["outcome"] == "succeeded"


def test_callback_is_mandatory_and_failure_prevents_sending(tmp_path):
    client = NotebookLMClient(configuration(tmp_path))
    result = client.run(request())
    assert result["error"]["code"] == "checkpoint_required"
    assert calls(tmp_path) == []
    pytest.importorskip("mcp")

    def fail(snapshot):
        raise OSError("raw-secret in storage exception")

    result = client.run(request(), checkpoint=fail)
    assert result["error"]["code"] == "checkpoint_failed"
    assert calls(tmp_path) == []
    assert "raw-secret" not in json.dumps(result)


@pytest.mark.parametrize("changes", [{"source_ids": []}, {"timeout_seconds": 0},
                                    {"max_polls": True}, {"max_output_bytes": 1}])
def test_invalid_scope_or_budget_is_rejected_without_provider_process(tmp_path, changes):
    result = NotebookLMClient(configuration(tmp_path)).run(request(**changes), checkpoint=lambda state: None)
    assert result["error"]["code"] == "provider_invalid_argument"
    assert calls(tmp_path) == []


@pytest.mark.parametrize("scenario,code,outcome", [
    ("auth", "provider_auth_unavailable", "failed"),
    ("quota", "provider_quota_exceeded", "failed"),
    ("tool-error", "provider_rejected", "unknown"),
    ("missing", "provider_handle_lost", "unknown"),
    ("poll-tool-error", "provider_rejected", "unknown"),
    ("poll-no-id", "provider_invalid_response", "unknown"),
    ("poll-wrong-id", "provider_invalid_response", "unknown"),
    ("poll-incomplete", "provider_invalid_response", "unknown"),
    ("poll-denied", "provider_permission_denied", "failed"),
    ("poll-not-found", "provider_not_found", "failed"),
    ("poll-timeout", "provider_timeout", "unknown"),
    ("malformed", "provider_invalid_response", "unknown"),
    ("pending", "provider_poll_budget_exhausted", "unknown"),
])
def test_provider_failures_are_explicit_bounded_and_do_not_trigger_login_or_retry(tmp_path, scenario, code, outcome):
    pytest.importorskip("mcp")
    result = NotebookLMClient(configuration(tmp_path, scenario)).run(request(max_polls=2), checkpoint=lambda state: None)
    assert result["outcome"] == outcome, result
    assert result["error"]["code"] == code
    logged = calls(tmp_path)
    assert sum(call["name"] == "notebook_query_start" for call in logged) == 1
    assert sum(call["name"] == "notebook_query_status" for call in logged) <= 2
    assert "raw-secret" not in json.dumps(result)
    assert "source_add" not in json.dumps(result)


def test_bounded_unicode_answer_keeps_only_selected_citations_with_explicit_gaps(tmp_path):
    pytest.importorskip("mcp")
    result = NotebookLMClient(configuration(tmp_path, "large")).run(request(max_output_bytes=1024), checkpoint=lambda state: None)
    assert result["outcome"] == "succeeded"
    content = {"answer": result["answer"], "citations": result["citations"]}
    assert len(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()) <= 1024
    assert result["truncated"] is True
    assert "answer_truncated" in result["gaps"] and "citation_out_of_scope" in result["gaps"]
    assert all(citation["source_id"] == "source-a" for citation in result["citations"])
    assert result["metrics"]["out_of_scope_citations"] == 1
    assert result["metrics"]["response_bytes"] > 1024


def test_follow_up_sends_only_the_application_supplied_conversation(tmp_path):
    pytest.importorskip("mcp")
    result = NotebookLMClient(configuration(tmp_path)).run(request(conversation_id="owned-conversation"), checkpoint=lambda state: None)
    assert result["outcome"] == "succeeded"
    sent = calls(tmp_path)[0]["arguments"]
    assert sent["new_conversation"] is False and sent["conversation_id"] == "owned-conversation"


def test_citation_count_matches_local_verifier_limit_and_reports_omissions(tmp_path):
    pytest.importorskip("mcp")
    result = NotebookLMClient(configuration(tmp_path, "many-citations")).run(
        request(max_output_bytes=131072), checkpoint=lambda state: None,
    )
    assert result["outcome"] == "succeeded"
    assert len(result["citations"]) == 64
    assert result["metrics"]["citations_omitted"] == 36
    assert result["truncated"] and "references_truncated" in result["gaps"]


def test_conflicting_citation_identity_is_not_presented_as_supported_reference(tmp_path):
    pytest.importorskip("mcp")
    result = NotebookLMClient(configuration(tmp_path, "conflicting-citations")).run(
        request(source_ids=["source-a", "source-b"]), checkpoint=lambda state: None,
    )
    assert result["outcome"] == "succeeded"
    assert result["citations"] == []
    assert {"citation_mapping_mismatch", "citations_missing"} <= set(result["gaps"])


def test_stdio_resume_preserves_budget_and_never_reposts(tmp_path):
    pytest.importorskip("mcp")
    config = configuration(tmp_path, "pending")
    query = request(max_polls=1)
    first = NotebookLMClient(config).run(query, checkpoint=lambda state: None)
    before = calls(tmp_path)
    resumed = NotebookLMClient(config).run(query, first["progress"], checkpoint=lambda state: None)
    assert resumed["error"]["code"] == "provider_handle_lost"
    assert resumed["outcome"] == "unknown"
    assert resumed["progress"]["start_count"] == first["progress"]["start_count"] == 1
    assert resumed["progress"]["deadline"] == first["progress"]["deadline"]
    assert calls(tmp_path) == before


def test_http_resume_reuses_only_the_existing_id_and_persisted_deadline(tmp_path, monkeypatch):
    with http_provider(tmp_path) as config:
        seen = []

        def interrupt_after_first_poll(state):
            seen.append(copy.deepcopy(state))
            matching = [snapshot for snapshot in seen if snapshot["poll_count"] == 1]
            if len(matching) == 2:
                raise OSError("simulated loss after polling response")

        query = request()
        first = NotebookLMClient(config).run(query, checkpoint=interrupt_after_first_poll)
        assert first["error"]["code"] == "checkpoint_failed", first
        before = calls(tmp_path)
        with monkeypatch.context() as unavailable:
            unavailable.setitem(sys.modules, "mcp", None)
            interrupted = NotebookLMClient(config).run(query, seen[-1], checkpoint=seen.append)
        assert interrupted["outcome"] == "unknown"
        assert interrupted["error"]["code"] == "provider_dependency_missing"
        assert calls(tmp_path) == before
        resumed = NotebookLMClient(config).run(query, seen[-1], checkpoint=lambda state: None)
        assert resumed["outcome"] == "succeeded", resumed
        assert resumed["progress"]["start_count"] == 1 and resumed["progress"]["poll_count"] == 2
        assert resumed["progress"]["deadline"] == first["progress"]["deadline"]
        assert sum(call["name"] == "notebook_query_start" for call in calls(tmp_path)) == 1
        assert "raw-secret" not in json.dumps(resumed)
        before = calls(tmp_path)
        changed = NotebookLMClient(config).run(request(source_digest="b" * 64), seen[-1], checkpoint=lambda state: None)
        assert changed["error"]["code"] == "provider_progress_mismatch"
        expired = {**seen[-1], "deadline": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
        overdue = NotebookLMClient(config).run(query, expired, checkpoint=lambda state: None)
        assert overdue["error"]["code"] == "provider_timeout"
        assert calls(tmp_path) == before


def test_wall_clock_timeout_is_uncertain_and_does_not_resubmit(tmp_path):
    pytest.importorskip("mcp")
    # Start the fixture before counting the one-second observation window. A cold
    # stdio interpreter can exceed it before any effect on Windows.
    with http_provider(tmp_path, "slow") as config:
        result = NotebookLMClient(config).run(request(timeout_seconds=1), checkpoint=lambda state: None)
    assert result["outcome"] == "unknown", result
    assert result["error"]["code"] == "provider_timeout", result
    assert sum(call["name"] == "notebook_query_start" for call in calls(tmp_path)) == 1


def test_neutral_query_recovery_reserves_only_the_next_observation(tmp_path):
    with http_provider(tmp_path) as config:
        client = NotebookLMClient(config)
        deadline = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        query = {"collection_ref": "collection", "source_ids": ["source-a"], "question": "Which contract?",
                 "max_calls": 3, "max_output_bytes": 4096, "timeout_seconds": 30,
                 "deadline": deadline, "scope_digest": "a" * 64}
        saved = []

        def interrupt_after_observation(progress):
            if progress["call_count"] == 2 and saved[-1]["call_count"] == 2:
                raise OSError
            saved.append(progress)

        first = client.query(query, progress=None, checkpoint=interrupt_after_observation)
        assert first["outcome"] == "unknown"
        assert saved[-1]["handle"] == "fixture-query"
        assert saved[-1]["call_count"] == 2
        result = client.query(query, progress=saved[-1], checkpoint=saved.append)
        assert result["outcome"] == "succeeded"
        assert result["continuation_ref"] == "fixture-conversation"
        assert saved[-1]["call_count"] == 3
        assert saved[-1]["details"]["deadline"] == deadline
        assert [item["name"] for item in calls(tmp_path)] == [
            "notebook_query_start", "notebook_query_status", "notebook_query_status",
        ]
