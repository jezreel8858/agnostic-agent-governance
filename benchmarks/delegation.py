"""Deterministic message accounting and a separate evaluator for optional real pilots."""

import argparse
import json
from pathlib import Path
from time import perf_counter_ns

from aag.domain.serialization import canonical_digest, canonical_json

ARMS = ("principal", "native_subagent", "other_session")
CASES = {
    "list": ("List the open work IDs.", {"work": ["W1", "W2"]}),
    "failure": ("Find the first causal location.", {
        "worker.py": "timeout_ms = 2\nsend(timeout_ms / 1000)",
        "contract.md": "Send should allow two seconds.",
        "result.txt": "Timeout after 2 ms; reports missing."}),
    "review": ("Report lines that violate the contract.", {
        "math.py": "def twice(n):\n    return n * 2 + 1\ndef half(n):\n    return n // 2",
        "contract.md": "twice and half on integers must preserve exact values, including fractions."}),
    "impact": ("Find all consumers of api.total after a signature change.", {
        "api/__init__.py": "def total(x, currency): return x",
        "web/view.py": "from api import total\nprint(total(3))",
        "batch/job.py": "import api\nprint(api.total(7))",
        "other/view.py": "from math import fsum as total\nprint(total([1]))"}),
}
# Evaluator-only. Export the participant object, never this module or the answer key.
EXPECTED = {"list": {"W1", "W2"}, "failure": {"worker.py:1"}, "review": {"math.py:2", "math.py:4"},
            "impact": {"web/view.py:2", "batch/job.py:2"}}
MEASURES = ("first_useful_ns", "completion_ns", "calls", "repeated_reads", "principal_bytes",
            "aggregate_bytes", "rework", "interventions", "recoveries", "unintended_effects")


def task(case):
    objective, files = CASES[case]
    return {"schema_version": "1", "case": case, "objective": objective, "inputs": files,
            "revision": canonical_digest(files), "permissions": ["read"],
            "acceptance": "Return only distinct work IDs or path:line references supported by inputs."}


def size(payload):
    return len(canonical_json(payload).encode())


def score(case, answers):
    if not isinstance(answers, list) or not all(isinstance(s, str) for s in answers):
        raise ValueError("Use a list of answer locations")
    expected, got = EXPECTED[case], set(answers)
    # Counts describe distinct locations. Exactness also requires a duplicate-free answer.
    return {"hits": len(expected & got), "missed": len(expected - got),
            "false_positives": len(got - expected),
            "exact": got == expected and len(answers) == len(got)}


def participant(case, arm, repeat):
    if arm not in ARMS or repeat < 1:
        raise ValueError("Select a documented arm and repetition")
    return dict(task(case), arm=arm, repeat=repeat)


def template(case, arm, repeat):
    return {"participant": participant(case, arm, repeat),
            "observation": {"host": None, "version": None, "model": None, "configuration": None,
                            "invocation_evidence": None, "answers": None, "tokens": None,
                            "credits": None, "provider_receipt": None,
                            **dict.fromkeys(MEASURES)}}


def evaluate(rows):
    """Keep missing data unknown. Do not combine different versions or models into a ranking."""
    seen, results = set(), []
    for row in rows:
        request, obs = row["participant"], row["observation"]
        case, arm, repeat = (request[k] for k in ("case", "arm", "repeat"))
        if request != participant(case, arm, repeat):
            raise ValueError("Changed inputs, permissions or revision")
        key = (case, arm, repeat, *(obs[k] for k in ("host", "version", "configuration", "model")))
        if key in seen or not all(key):
            raise ValueError("Missing or duplicate trial identity")
        seen.add(key)
        if arm != "principal" and not obs.get("invocation_evidence"):
            raise ValueError("Identify the observed delegation or handoff")
        for name in MEASURES:
            value = obs[name]
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("Expected nonnegative observations")
        for a, b in (("principal_bytes", "aggregate_bytes"), ("first_useful_ns", "completion_ns")):
            if None not in (obs[a], obs[b]) and obs[a] > obs[b]:
                raise ValueError("Inconsistent measurements")
        if (obs.get("credits") is not None or obs.get("tokens") is not None) and not obs.get("provider_receipt"):
            raise ValueError("Identify provider telemetry")
        results.append({"trial": key, "source": "operator_report", **score(case, obs["answers"]),
                        "metrics": {k: obs.get(k) for k in (*MEASURES, "credits", "tokens")}})
    return results


def offline():
    """Scripted messages only. Durations are local serialization, never inference."""
    rows = []
    for case in CASES:
        for arm in ARMS:
            start = perf_counter_ns()
            inputs = task(case)
            payload = size(inputs)
            sent = received = 0
            if arm != "principal":
                envelope = dict(inputs, role="review", origin=arm, authority="guidance_only")
                sent = size(envelope)
            # Equal canned responses exercise transport and scoring, not model quality.
            response = {"case": case, "revision": inputs["revision"], "answers": sorted(EXPECTED[case])}
            output = size(response)
            useful = perf_counter_ns() - start
            if arm != "principal":
                received = size(dict(response, origin=arm, source="fixture"))
            summary = score(case, response["answers"])
            principal = payload + received
            rows.append({"case": case, "arm": arm, "revision": inputs["revision"],
                         "fixture_score": summary, "first_useful_ns": useful,
                         "completion_ns": perf_counter_ns() - start,
                         "principal_bytes": principal, "aggregate_bytes": principal + sent,
                         "handoff_bytes": sent, "consolidation_bytes": received,
                         "output_bytes": output, "messages": 2 if sent else 0,
                         "repeated_inputs": int(bool(sent)), "model_measurements": None})
    return {"mode": "serialization_fixture", "cases": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--template", choices=CASES)
    group.add_argument("--evaluate", type=Path, nargs="+")
    parser.add_argument("--arm", choices=ARMS, default=ARMS[0])
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    if args.evaluate:
        report = evaluate([json.loads(p.read_bytes()) for p in args.evaluate])
    elif args.template:
        report = template(args.template, args.arm, args.repeat)
    else:
        report = offline()
    print(json.dumps(report, indent=2))
