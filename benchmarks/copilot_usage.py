"""Compare explicit one-prompt Copilot session receipts offline without exporting their contents."""

import json
import sys
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from statistics import pvariance

INVALID = "Expected at least two distinct, comparable events.jsonl files with complete usage."
TOKENS = {
    "inputTokens": "input_tokens",
    "outputTokens": "output_tokens",
    "cacheReadTokens": "cache_read_tokens",
    "cacheWriteTokens": "cache_write_tokens",
    "reasoningTokens": "reasoning_tokens",
}


def _require(condition):
    if not condition:
        raise ValueError(INVALID)


def _count(value):
    _require(type(value) is int and value >= 0)
    return value


def _text(value):
    _require(isinstance(value, str) and value.strip())
    return value


def _charge(usage):
    receipt = usage["copilotUsage"]
    _require(usage["aiCreditsStatus"] == "complete")
    _require(usage["provider"]["id"] == "copilot")
    price = Fraction()
    counts = {}
    for part in receipt["tokenDetails"]:
        kind = part["tokenType"]
        _require(kind not in counts and part["model"] == usage["model"])
        counts[kind] = _count(part["tokenCount"])
        batch = _count(part["batchSize"])
        _require(batch > 0)
        price += Fraction(counts[kind] * _count(part["costPerBatch"]), batch)
    # Cached input is already included in inputTokens. Reasoning is part of output.
    _require(counts == {
        "input": usage["inputTokens"] - usage["cacheReadTokens"] - usage["cacheWriteTokens"],
        "cache_read": usage["cacheReadTokens"],
        "cache_write": usage["cacheWriteTokens"],
        "output": usage["outputTokens"],
    })
    _require(usage["reasoningTokens"] <= usage["outputTokens"])
    total = _count(receipt["totalNanoAiu"])
    _require(price == total)
    return total


def _sample(path, sessions):
    _require(path.name == "events.jsonl" and path.is_file())
    row = dict.fromkeys((*TOKENS.values(), "calls", "nano_aiu"), 0)
    session = prompt = model = effort = None
    closed = checkpoint = False
    calls_at_start = None
    tools, pending = [], set()
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            event = json.loads(line)
            kind, data = event["type"], event["data"]
            _require(not closed and _text(kind) not in {"abort", "session.error"})
            if kind == "session.start":
                _require(session is None)
                session = _text(data["sessionId"])
                _require(session not in sessions)
                sessions.add(session)
                model = _text(data["selectedModel"])
                continue
            _require(session is not None)
            if kind == "user.message":
                _require(prompt is None)
                prompt = _text(data["content"])
            elif kind == "assistant.turn_start":
                _require(prompt is not None and calls_at_start is None)
                calls_at_start = row["calls"]
                checkpoint = False
            elif kind == "assistant.turn_end":
                _require(calls_at_start is not None and row["calls"] > calls_at_start)
                calls_at_start = None
            elif kind == "tool.execution_start":
                call = _text(data["toolCallId"])
                _require(calls_at_start is not None and call not in pending)
                pending.add(call)
                tools.append(_text(data["toolName"]))
            elif kind == "tool.execution_complete":
                _require(data["success"] is True)
                pending.remove(_text(data["toolCallId"]))
            elif kind == "session.usage_record":
                _require(calls_at_start is not None)
                row["calls"] += 1
                usage = data["usage"]
                _require(usage["accounting"]["sourceSessionId"] == session)
                _require(_count(usage["accounting"]["sequence"]) == row["calls"])
                _require(usage["model"] == model)
                current = _text(usage["reasoningEffort"])
                _require(effort is None or effort == current)
                effort = current
                for key, field in TOKENS.items():
                    row[field] += _count(usage[key])
                row["nano_aiu"] += _charge(usage)
                checkpoint = False
            elif kind in {"session.usage_checkpoint", "session.shutdown"}:
                _require(_count(data["totalNanoAiu"]) == row["nano_aiu"])
                checkpoint = True
                if kind == "session.shutdown":
                    _require(set(data["modelMetrics"]) == {model})
                    final = data["modelMetrics"][model]["usage"]
                    _require(all(_count(final[k]) == row[field] for k, field in TOKENS.items()))
                    closed = True
    _require(row["calls"] and checkpoint and calls_at_start is None and not pending)
    row["total_tokens"] = row["input_tokens"] + row["output_tokens"]
    return (prompt, model, effort, tuple(tools)), row


def summarize(paths: Sequence[Path]) -> dict:
    """Read only the supplied files. Never include identifiers, paths or messages in the report."""
    sessions, scenarios = set(), set()
    rows = []
    try:
        _require(len(paths) >= 2)
        for path in paths:
            scenario, row = _sample(path, sessions)
            scenarios.add(scenario)
            _require(len(scenarios) == 1)
            rows.append(row)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise ValueError(INVALID) from None
    variance = {}
    for field in ("total_tokens", "nano_aiu"):
        value = pvariance(Fraction(row[field]) for row in rows)
        variance[field] = {"numerator": value.numerator, "denominator": value.denominator}
    return {"samples": rows, "population_variance": variance}


if __name__ == "__main__":
    try:
        print(json.dumps(summarize([Path(arg) for arg in sys.argv[1:]]), indent=2))
    except ValueError:
        sys.exit(INVALID)
