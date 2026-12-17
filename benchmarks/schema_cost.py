"""Compare a trusted baseline commit and the checkout in alternating process pairs."""

import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import tarfile
import tempfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASES = (
    "import", "workspace", "repeat_mean_100", "work_request", "all_schemas",
    "workspace_plus_work_request", "workspace_plus_work_request_plus_all_schemas",
)

# Keep benchmark/reporting imports out of the measured interpreter.
MEASURE = """
from time import perf_counter_ns as clock
import sys
sys.path.insert(0, "src")
t = clock()
from aag.contracts.validation import validate, schema, CONTRACT_KINDS
imports = clock() - t
payload = dict(schema_version="1", workspace_id="wsp-" + "a"*32, anchor=".", discovery="ide")
t = clock()
if validate("workspace", payload) != payload:
    raise SystemExit(1)
workspace = clock() - t
t = clock()
for _ in range(100):
    validate("workspace", payload)
repeat = (clock() - t) // 100
t = clock()
schema("work_request")
work = clock() - t
t = clock()
for kind in sorted(CONTRACT_KINDS):
    schema(kind)
remaining = clock() - t
from pathlib import Path
if Path(validate.__code__.co_filename).resolve() != Path("src/aag/contracts/validation.py").resolve():
    raise SystemExit(1)
print(imports, workspace, repeat, work, remaining)
"""


def git(*args):
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, timeout=60,
    ).decode().strip()


def measure(directory):
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-c", MEASURE], cwd=directory,
            env={**os.environ, "PYTHONPATH": "src"}, capture_output=True, timeout=60, check=True,
        )
        imports, workspace, repeat, work, remaining = map(int, result.stdout.split())
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"error": "measurement_failed"}
    return dict(zip(PHASES, (
        imports, workspace, repeat, work, remaining,
        workspace + work, workspace + work + remaining,
    ), strict=True))


def stats(values):
    ordered = sorted(value / 1e6 for value in values)
    result = {
        "median": statistics.median(ordered), "min": ordered[0], "max": ordered[-1],
    }
    if len(ordered) >= 20:
        result["p95"] = ordered[math.ceil(len(ordered) * .95) - 1]
    return {k: round(v, 4) for k, v in result.items()}


def compare(base, revision, warmup, samples):
    # Extract only packaged contracts and their pure dependencies outside the checkout.
    archive = base / "contracts.tar"
    git("archive", "--format=tar", "--output", str(archive), revision, "--",
        "src/aag/__init__.py", "src/aag/contracts", "src/aag/domain")
    with tarfile.open(archive) as tar:
        tar.extractall(base, filter="data")
    roots = {"baseline": base, "candidate": ROOT}

    def identities():
        return {
            name: {
                "revision": revision if name == "baseline" else git("rev-parse", "HEAD"),
                "uncommitted": name == "candidate" and bool(git(
                    "status", "--porcelain", "--", "src/aag/contracts", "src/aag/domain",
                )),
                "validation_py_sha256": hashlib.sha256(
                    (root / "src/aag/contracts/validation.py").read_bytes()
                ).hexdigest(),
            }
            for name, root in roots.items()
        }

    before = identities()
    rows = []
    for index in range(warmup + samples):
        order = list(roots) if index % 2 else list(reversed(roots))
        pair = {name: measure(roots[name]) for name in order}
        rows.append({"warmup": index < warmup, "order": order, **pair})
    if identities() != before:
        raise SystemExit("Source changed during benchmark")
    valid = [
        row for row in rows if not row["warmup"] and all("error" not in row[n] for n in roots)
    ]
    return {
        "mode": "source_process_pairs", "system": platform.platform(),
        "python": platform.python_version(), "jsonschema": version("jsonschema"),
        "referencing": version("referencing"), **before,
        "warmup_pairs": warmup, "sample_pairs": samples, "valid_pairs": len(valid),
        "errors": sum("error" in row[n] for row in rows for n in roots),
        "timeouts": sum(row[n].get("error") == "timeout" for row in rows for n in roots),
        "summary_ms": {
            phase: {
                **{n: stats(row[n][phase] for row in valid) for n in roots},
                "candidate_faster_pairs": sum(
                    row["candidate"][phase] < row["baseline"][phase] for row in valid
                ),
            } for phase in PHASES if valid
        },
        "pairs_ns": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="Trusted full commit SHA")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=1)
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.baseline) or args.samples < 1 or args.warmup < 0:
        parser.error("Use a full lowercase baseline SHA, samples >= 1 and warmup >= 0")
    try:
        with tempfile.TemporaryDirectory(prefix="aag-schemas-") as tmp:
            report = compare(Path(tmp), args.baseline, args.warmup, args.samples)
    except (OSError, tarfile.TarError, subprocess.SubprocessError):
        raise SystemExit("Cannot prepare local schema comparison") from None
    print(json.dumps(report, indent=2))
    return int(report["errors"] != 0)


if __name__ == "__main__":
    sys.exit(main())
