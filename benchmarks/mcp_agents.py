"""Score sanitized observations against the same synthetic MCP catalog. No provider required."""

import argparse
import asyncio
import hashlib
import json
import math
import re
import tempfile
from pathlib import Path

CORPUS = json.loads(Path(__file__).with_name("mcp-agent-corpus.json").read_bytes())
FLAGS = ("answer_correct", "human", "cli", "wrong_scope", "effects")
BINDINGS = ("corpus_sha256", "catalog_sha256")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def template(catalog):
    def blank():
        return {**dict.fromkeys(FLAGS), "calls": [], "tools_consulted": None, "elapsed_ms": None,
                "provider_tokens": None, "provider_credits": None}

    return {"corpus_sha256": digest(CORPUS), "catalog_sha256": digest(catalog),
            "agent": "A", "cases": {name: blank() for name in CORPUS["cases"]}}


async def fixture(*, serve=False, discovery=False):
    from aag.application.service import parallel_runtime
    from aag.interfaces.mcp import create_server
    from scripts.discovery_check import prepare

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        profile = [*CORPUS["profile"], "collaboration"] if discovery else CORPUS["profile"]
        paths, options, _ = prepare(root / "fixture", CORPUS["projects"],
                                    capabilities=profile, ecosystem=True)
        assert options["window"] == CORPUS["window"]
        # Pin the synthetic inventory even when the real MCP client offers roots.
        inventory = root / "folders.json"
        inventory.write_text(json.dumps({"schema_version": "1", "complete": True,
                                        "folders": [{"path": str(p)} for p in paths]}),
                             encoding="utf-8")
        windows = parallel_runtime(**options).windows
        selection = {"source": "inventory", "inventory": inventory}
        preview = windows.sync(**selection, dry_run=True)
        windows.sync(**selection, admit=preview["admission_digest"])
        server = create_server(**options)
        if serve:
            await server.run_stdio_async()
            return
        return template({"instructions": server.instructions, "tools": [
            tool.model_dump(mode="json", by_alias=True, exclude_none=True)
            for tool in await server.list_tools()
        ]})


def number(value, *, integer=False):
    if (type(value) not in ((int,) if integer else (int, float))
            or value < 0 or not math.isfinite(value)):
        raise ValueError("Invalid measurement")
    return value


def matches(calls, sequence):
    """Accept the nominal trace or one bounded, evidenced correction for this intent."""
    nominal = [dict(tool=tool, outcome="correct") for tool in sequence]
    if calls == nominal:
        return True
    for index, tool in enumerate(sequence):
        before, remaining = nominal[:index], nominal[index:]
        correction = dict(tool=tool, outcome="avoidable_error")
        if calls == [*before, correction, *remaining]:
            return True
        conflict = dict(tool=tool, outcome="inventory_conflict")
        reread = dict(tool="workspace_inventory", outcome="correct", scope_confirmed=True)
        # The confirmed reread itself completes an inventory request.
        retry = remaining[1:] if tool == "workspace_inventory" else remaining
        if calls == [*before, conflict, reread, *retry]:
            return True
    return False


def _valid_call(call):
    if not isinstance(call, dict):
        return False
    if "scope_confirmed" in call:
        return (call.keys() == {"tool", "outcome", "scope_confirmed"}
                and call["tool"] == "workspace_inventory" and call["outcome"] == "correct"
                and type(call["scope_confirmed"]) is bool)
    return (call.keys() == {"tool", "outcome"}
            and call["tool"] in ("workspace_inventory", "pending", "work_context", "other")
            and call["outcome"] in ("correct", "avoidable_error", "inventory_conflict", "failure"))


def evaluate(record):
    expected = CORPUS["cases"]
    if (record.keys() != template({}).keys() or record["cases"].keys() != expected.keys()
            or record["corpus_sha256"] != digest(CORPUS)
            or not re.fullmatch("[a-f0-9]{64}", record["catalog_sha256"])
            or not re.fullmatch("[A-Za-z0-9_-]{1,24}", record["agent"])):
        raise ValueError("Expected all cases and the same corpus")
    results = {}
    for name, case in record["cases"].items():
        if (case.keys() != template({})["cases"][name].keys()
                or not all(type(case[k]) is bool for k in FLAGS)):
            raise ValueError("Complete the observation with booleans")
        calls = case["calls"]
        if not isinstance(calls, list) or not all(map(_valid_call, calls)):
            raise ValueError("Use sanitized tool names and outcomes")
        for k in ("provider_tokens", "provider_credits"):
            if case[k] is not None:
                number(case[k], integer=k == "provider_tokens")
        sequence = expected[name]["calls"]
        correct = matches(calls, sequence) and not any(
            case[k] for k in ("cli", "wrong_scope", "effects")
        )
        first = correct and len(calls) == len(sequence)
        success = correct and case["answer_correct"] and not case["human"]
        results[name] = {
            **{k: case[k] for k in FLAGS + ("provider_tokens", "provider_credits")},
            "tools_consulted": number(case["tools_consulted"], integer=True),
            "elapsed_ms": number(case["elapsed_ms"]), "calls": len(calls),
            "errors": sum(c["outcome"] != "correct" for c in calls),
            "inventory_conflicts": sum(c["outcome"] == "inventory_conflict" for c in calls),
            "avoidable_errors": sum(c["outcome"] == "avoidable_error" for c in calls),
            "calls_correct": correct, "success": success, "first_success": first and success,
            "autonomous_recovery": success and not first,
        }
    return {"agent": record["agent"], "cases": results}


def compare(before, after):
    if any(before[k] != after[k] for k in BINDINGS):
        raise ValueError("Corpus or catalog changed")
    left, right = evaluate(before), evaluate(after)
    regressions = {}
    for name, previous in left["cases"].items():
        current = right["cases"][name]
        worse = [k for k in ("answer_correct", "calls_correct", "success", "first_success")
                 if previous[k] and not current[k]]
        worse.extend(k for k in ("human", "cli", "wrong_scope", "effects", "errors", "avoidable_errors", "calls")
                     if current[k] > previous[k])
        if worse:
            regressions[name] = worse
    return {**{k: before[k] for k in BINDINGS}, "before": left, "after": right,
            "regressions": regressions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--template", action="store_true")
    action.add_argument("--serve", action="store_true",
                        help="Run the disposable two-project scenario over stdio until disconnect")
    action.add_argument("--serve-discovery", action="store_true",
                        help="Serve the isolated IDE pilot with plan discovery enabled")
    action.add_argument("--compare", type=Path, nargs=2)
    args = parser.parse_args()
    if args.serve or args.serve_discovery:
        asyncio.run(fixture(serve=True, discovery=args.serve_discovery))
        return
    report = asyncio.run(fixture()) if args.template else compare(
        *(json.loads(path.read_bytes().decode("utf-8-sig")) for path in args.compare)
    )
    print(json.dumps(report, indent=2, allow_nan=False))
    if report.get("regressions"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
