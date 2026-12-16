"""Offline observations and explicit synthetic trace controls for AAG Evolution."""

import argparse
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

from aag.contracts.validation import validate
from aag.domain.serialization import canonical_digest

HERE = Path(__file__).resolve().parent
CORPUS = validate("behavior_corpus", json.loads((HERE / "evolution-corpus.json").read_text(encoding="utf-8")))
if len({c["id"] for c in CORPUS["cases"]}) != len(CORPUS["cases"]):
    raise ValueError("Case ids must be unique")


def evaluate(trace, cases):
    if not isinstance(trace, dict):
        raise ValueError("Expected one trace per case")
    expected = {case["id"]: [case["expected_action"], case["expected_evidence"]] for case in cases}
    omissions = sorted(expected.keys() - trace.keys())
    invalid = sorted(key for key in trace if key not in expected or trace[key] != expected[key])
    return {"passed": not (omissions or invalid), "omissions": omissions, "invalid": invalid}


def controls(cases):
    good = evaluate({c["id"]: c["synthetic_valid"] for c in cases}, cases)
    bad = evaluate({c["id"]: c["synthetic_invalid"] for c in cases}, cases)
    if not good["passed"] or bad["invalid"] != sorted(c["id"] for c in cases):
        raise ValueError("The synthetic controls did not discriminate all cases")
    return {"synthetic_valid": good, "synthetic_invalid": bad}


def compare(left, right):
    expected = canonical_digest(CORPUS)
    results = []
    for document in (left, right):
        if (document["corpus_sha256"] != expected or document["corpus"] != CORPUS["corpus"]
                or document["schema_version"] != "1" or document["kind"] != "core_fixture"):
            raise ValueError("Compare only like-for-like, identified core traces")
        results.append(evaluate(document["trace"], CORPUS["cases"]))
    old, new = (set(r["invalid"] + r["omissions"]) for r in results)
    return {"regressions": sorted(new - old), "recovered": sorted(old - new), "still_failing": sorted(old & new)}


def _process(root, phase, previous=None):
    # Each process exits before the next starts. Never load checkout files as instructions.
    script = (
        "import json, sys; from pathlib import Path; from time import perf_counter_ns; "
        "from evolution_scenario import first, second; "
        "root = Path(sys.argv[1]); payload = json.load(sys.stdin); started = perf_counter_ns(); "
        "result = first(root) if sys.argv[2] == 'first' else second(root, payload); "
        "print(json.dumps([result, perf_counter_ns() - started]))"
    )
    start = perf_counter_ns()
    run = subprocess.run([sys.executable, "-B", "-c", script, str(root), phase],
                         cwd=HERE, input=json.dumps(previous), capture_output=True, encoding="utf-8", timeout=180)
    if run.returncode:
        raise RuntimeError(run.stderr[-2500:])
    total = perf_counter_ns() - start
    data, elapsed = json.loads(run.stdout)
    return data, {"process_total_ns": total, "scenario_ns": elapsed}


def run(revision):
    if not __debug__:
        raise RuntimeError("Behavioral checks require Python assertions")
    cases = CORPUS["cases"]
    synthetic = controls(cases)
    with tempfile.TemporaryDirectory(prefix="aag-evolution-") as directory:
        root = Path(directory).resolve(strict=True)
        initial, setup = _process(root, "first")
        result, continuation = _process(root, "second", initial)
    trace = {**initial["trace"], **result["trace"]}
    return validate("behavior_result", {
            "schema_version": "1", "kind": "core_fixture", "corpus": CORPUS["corpus"],
            "corpus_sha256": canonical_digest(CORPUS), "revision": revision,
            "python": platform.python_version(), "os": platform.system(),
            "trace": trace, "evaluation": evaluate(trace, cases), "controls": synthetic,
            "metrics": result["metrics"], "processes": [setup, continuation],
            "limitations": ["Disposable local core and synthetic controls only.",
                            "Uncertain effect simulated at the store boundary. No host, model or MCP evaluation.",
                            "Canonical JSON bytes, SQLite SELECT/WITH and Python file-open events under fixture root."]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--revision")
    group.add_argument("--compare", type=Path, nargs=2, metavar=("BASE", "CANDIDATE"))
    args = parser.parse_args()
    if args.compare:
        report = compare(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in args.compare))
        failed = bool(report["regressions"] or report["still_failing"])
    else:
        report = run(args.revision)
        failed = not report["evaluation"]["passed"]
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(int(failed))
