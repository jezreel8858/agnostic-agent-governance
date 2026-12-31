import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from benchmarks.copilot_usage import INVALID, summarize


def _events(session, extra=0, model="fixture"):
    tokens = dict(inputTokens=9 + extra, outputTokens=3, cacheReadTokens=2,
                  cacheWriteTokens=0, reasoningTokens=1)
    parts = [("input", 7 + extra, 5), ("cache_read", 2, 1), ("cache_write", 0, 0), ("output", 3, 6)]
    total = 55 + 5 * extra
    receipt = {
        "totalNanoAiu": total,
        "tokenDetails": [
            dict(model=model, tokenType=k, tokenCount=n, batchSize=10, costPerBatch=10 * rate)
            for k, n, rate in parts
        ],
    }
    usage = dict(**tokens, model=model, provider={"id": "copilot"}, reasoningEffort="medium",
                 aiCreditsStatus="complete", copilotUsage=receipt,
                 accounting={"sourceSessionId": session, "sequence": 1})
    return [
        {"type": "session.start", "data": {"sessionId": session, "selectedModel": model}},
        {"type": "user.message", "data": {"content": "private question"}},
        {"type": "assistant.turn_start", "data": {}},
        {"type": "session.usage_record", "data": {"usage": usage, "apiCallIdFromUsageId": True}},
        {"type": "assistant.turn_end", "data": {}},
        {"type": "session.usage_checkpoint", "data": {"totalNanoAiu": total}},
        {"type": "session.shutdown", "data": {
            "totalNanoAiu": total, "modelMetrics": {model: {"usage": tokens}},
        }},
    ]


def _file(tmp_path, name, events):
    path = tmp_path / name / "events.jsonl"
    path.parent.mkdir()
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf8")
    return path


def test_numeric_receipts_include_cache_once_and_keep_exact_population_variance(tmp_path):
    one = _file(tmp_path, "first", _events("private-session"))
    two = _file(tmp_path, "second", _events("second", extra=1)[:-1])
    report = summarize([one, two])
    assert report["samples"][0] == {
        "calls": 1, "input_tokens": 9, "output_tokens": 3, "total_tokens": 12,
        "cache_read_tokens": 2, "cache_write_tokens": 0, "reasoning_tokens": 1, "nano_aiu": 55,
    }
    assert report["population_variance"] == {
        "total_tokens": {"numerator": 1, "denominator": 4},
        "nano_aiu": {"numerator": 25, "denominator": 4},
    }
    assert "private" not in json.dumps(report)
    with pytest.raises(ValueError):
        summarize([one])
    with pytest.raises(ValueError):
        summarize([one, one])


def test_multiple_usage_records_checked_against_final_checkpoint(tmp_path):
    one = _file(tmp_path, "first", _events("first"))
    events = _events("second")[:-1]
    events.extend(deepcopy(events[2:]))
    events[7]["data"]["usage"]["accounting"]["sequence"] = 2
    events[-1]["data"]["totalNanoAiu"] = 110
    two = _file(tmp_path, "second", events)
    assert summarize([one, two])["samples"][1]["nano_aiu"] == 110
    with pytest.raises(ValueError):
        summarize([one, _file(tmp_path, "truncated", events[:-1])])


def test_exclude_stopped_server_control_even_when_prompt_and_model_match(tmp_path):
    def read(session):
        events = _events(session)
        events[4:4] = [
            {"type": "tool.execution_start",
             "data": {"toolCallId": session, "toolName": "private-workspace_inventory"}},
            {"type": "tool.execution_complete", "data": {"toolCallId": session, "success": True}},
        ]
        return events

    one = _file(tmp_path, "first", read("first"))
    two = _file(tmp_path, "second", read("second"))
    assert "private" not in json.dumps(summarize([one, two]))
    control = _file(tmp_path, "stopped", _events("stopped"))
    with pytest.raises(ValueError):
        summarize([one, two, control])
    missing = read("missing")
    missing.pop(5)
    with pytest.raises(ValueError):
        summarize([one, _file(tmp_path, "missing", missing)])


def test_previous_total_cannot_cover_a_turn_without_a_receipt(tmp_path):
    first = _file(tmp_path, "first", _events("first"))
    events = _events("second")
    events[5:5] = [deepcopy(events[2]), deepcopy(events[4])]
    with pytest.raises(ValueError):
        summarize([first, _file(tmp_path, "second", events)])


@pytest.mark.parametrize("change", [
    lambda e: e.pop(4),
    lambda e: e.insert(4, {"type": "abort", "data": {}}),
    lambda e: e.insert(4, e[3]),
    lambda e: e.insert(2, e[1]),
    lambda e: e[1]["data"].update(content="different"),
    lambda e: e[3]["data"]["usage"].update(provider={"id": "other"}),
    lambda e: e[3]["data"]["usage"].update(reasoningEffort="low"),
    lambda e: e[3]["data"]["usage"].update(aiCreditsStatus="partial"),
    lambda e: e[3]["data"]["usage"].update(reasoningTokens=True),
    lambda e: e[3]["data"]["usage"]["accounting"].update(sourceSessionId="foreign"),
    lambda e: e[3]["data"]["usage"]["copilotUsage"]["tokenDetails"][0].update(costPerBatch=3),
    lambda e: e[3]["data"]["usage"]["copilotUsage"]["tokenDetails"].pop(2),
    lambda e: e[5]["data"].update(totalNanoAiu=56),
    lambda e: e[6]["data"]["modelMetrics"]["fixture"]["usage"].update(inputTokens=99),
])
def test_reject_incomplete_inconsistent_or_incomparable_evidence(tmp_path, change):
    one = _file(tmp_path, "first", _events("first"))
    events = _events("second")
    change(events)
    with pytest.raises(ValueError, match="distinct"):
        summarize([one, _file(tmp_path, "second", events)])


def test_model_mismatch_and_invalid_json_do_not_disclose_the_session(tmp_path):
    first = _file(tmp_path, "first", _events("first"))
    other = _file(tmp_path, "private", _events("other", model="another"))
    with pytest.raises(ValueError):
        summarize([first, other])
    other.write_text("private invalid data", encoding="utf8")
    script = Path(__file__).parents[2] / "benchmarks" / "copilot_usage.py"
    result = subprocess.run([sys.executable, "-B", script, first, other],
                            text=True, capture_output=True)
    assert result.returncode and not result.stdout and result.stderr.strip() == INVALID
