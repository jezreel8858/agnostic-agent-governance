"""Measure pure policy calls on an explicitly synthetic, provider-free corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter_ns

from aag.domain.models import Authorization, HostCapabilities, OperationRequest
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


def json_bytes(value: dict) -> int:
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def percentile(values: list[int], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] / 1000


def package_version() -> str:
    try:
        return version("agnostic-agent-governance")
    except PackageNotFoundError:
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1000)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--revision", default="unknown", help="Caller-supplied source revision")
    parser.add_argument("--output", type=Path, help="Write JSON to this exact path; default stdout")
    args = parser.parse_args(argv)
    if not 1 <= args.samples <= 100_000 or not 0 <= args.warmup <= 10_000:
        parser.error("samples must be 1..100000 and warmup 0..10000")
    raw = Path(__file__).with_name("policy-corpus.json").read_bytes()
    corpus = json.loads(raw)
    if (not isinstance(corpus, dict) or corpus.get("schema_version") != "1"
            or not isinstance(corpus.get("id"), str) or not corpus["id"]
            or not isinstance(corpus.get("cases"), list) or not corpus["cases"]):
        parser.error("The versioned corpus must contain a nonempty list of cases")
    identities = [case.get("id") if isinstance(case, dict) else None for case in corpus["cases"]]
    if (not all(isinstance(identity, str) and identity for identity in identities)
            or len(set(identities)) != len(identities)):
        parser.error("Corpus cases must have distinct nonempty identities")
    policy = load_default_policy()
    host = HostCapabilities(
        host="benchmark-fixture", surface="pure-policy", version=package_version(),
        platform=platform.system().lower(),
        capabilities=("workspace.read", "workspace.write", "process.execute"),
        controls=("target_scope", "preimage_digest", "result_observation", "command_allowlist"),
        evidence_level="synthetic",
    )
    cases = []
    for case in corpus["cases"]:
        request = OperationRequest.from_dict({
            "schema_version": "1", "request_id": case["id"],
            "capability": case["capability"], "effect": case["effect"],
            "targets": case["targets"], "parameters": {},
            "required_controls": case.get("required_controls", []),
        })
        authorization = None
        if case.get("authorization"):
            authorization = Authorization(
                authorization_id="synthetic-approval", actor="fixture",
                source="synthetic-benchmark",
                request_digest=canonical_digest(request.to_dict()),
            )
        for _ in range(args.warmup):
            evaluate(request, policy, host, authorization)
        elapsed = []
        outcomes: dict[str, int] = {}
        matched = 0
        response_sizes = []
        for _ in range(args.samples):
            start = perf_counter_ns()
            decision = evaluate(request, policy, host, authorization)
            elapsed.append(perf_counter_ns() - start)
            outcomes[decision.status] = outcomes.get(decision.status, 0) + 1
            matched += int(
                decision.status == case["expected_status"]
                and list(decision.reasons) == case["expected_reasons"]
            )
            response_sizes.append(json_bytes(decision.to_dict()))
        cases.append({
            "id": case["id"], "expected_status": case["expected_status"],
            "expected_reasons": case["expected_reasons"],
            "conformance": "pass" if matched == args.samples else "fail",
            "matching_calls": matched, "measured_calls": args.samples, "outcomes": outcomes,
            "latency_microseconds": {
                "p50": percentile(elapsed, 0.50), "p95": percentile(elapsed, 0.95),
                "p99": percentile(elapsed, 0.99), "minimum": min(elapsed) / 1000,
                "maximum": max(elapsed) / 1000,
            },
            "logical_request_json_bytes": json_bytes(request.to_dict()),
            "logical_response_json_bytes": sorted(set(response_sizes)),
        })
    report = {
        "schema_version": "1", "corpus": corpus["id"],
        "corpus_sha256": hashlib.sha256(raw).hexdigest(),
        "policy_digest": canonical_digest(policy.to_dict()),
        "source_revision": args.revision, "source_revision_origin": "caller_or_unknown",
        "package_version": package_version(),
        "environment": {
            "python": platform.python_version(), "implementation": platform.python_implementation(),
            "system": platform.system(), "release": platform.release(), "machine": platform.machine(),
        },
        "measurement": "pure_policy_evaluate_only", "host_evidence": "synthetic",
        "samples_per_case": args.samples, "warmup_calls_per_case": args.warmup,
        "measured_calls": args.samples * len(cases), "cases": cases,
        "limitations": [
            "No filesystem effect, lifecycle persistence, transport, SDK or model was exercised.",
            "JSON byte sizes are logical serializations, not measured transport traffic or tokens.",
            "Warmup is excluded; import, package loading and CLI startup are not measured.",
            "No semantic software quality or native-host conformance claim follows from this corpus.",
        ],
    }
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    else:
        sys.stdout.write(encoded)
    return 0 if all(case["conformance"] == "pass" for case in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
