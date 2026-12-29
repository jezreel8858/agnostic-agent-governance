"""Measure synthetic instructions, offline handoff and single-project use in an ecosystem."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from time import perf_counter_ns

from policy import package_version

from aag.adapters.storage.modules import installed
from aag.application.service import Ecosystem, GovernanceService, initialize_project
from aag.domain.serialization import canonical_digest, canonical_json
from aag.packs import load_manifest, read_pack_file
from aag.packs.lab import engineering

# Capture the CLI's UTF-8 payload before sending it over a local pipe. The monotonic
# clock is shared by processes on supported Python versions. No model is contacted.
CLI_PROBE = """
import contextlib, io, sys, time
from aag.interfaces.cli import main
ready = time.perf_counter_ns()
with contextlib.redirect_stdout(io.StringIO()) as stream:
    code = main()
data = stream.getvalue().encode('utf-8')
start = time.perf_counter_ns()
sys.stdout.buffer.write(data)
sys.stdout.buffer.flush()
print(ready, start, time.perf_counter_ns(), file=sys.stderr)
sys.exit(code)
"""


def instruction_sets(cases: list[dict]) -> dict:
    manifest = load_manifest()
    skills = {item["id"]: item for item in manifest["skills"]}
    sizes, digests = {}, {}

    def size(path: str) -> int:
        if path not in sizes:
            data = read_pack_file(path).encode("utf-8")
            sizes[path] = len(data)
            digests[path] = hashlib.sha256(data).hexdigest()
        return sizes[path]

    essential = size(manifest["instructions"])
    scenarios = {}
    for case in cases:
        selected = case["skills"]
        extra = case.get("references_for", [])
        if (not case["id"] or case["id"] in scenarios or not case["prompt"]
                or not case["expected"] or not case["acceptance"]
                or len(selected) != len(set(selected)) or not set(extra) <= set(selected)):
            raise ValueError("Invalid collaboration scenario")
        skill_bytes = {key: size(skills[key]["path"]) for key in selected}
        refs = {path: size(path) for key in extra for path in skills[key]["references"]}
        scenarios[case["id"]] = {
            "skill_bytes": skill_bytes, "reference_bytes": refs,
            "instruction_bytes": essential + sum(skill_bytes.values()) + sum(refs.values()),
        }
    return {
        "pack_version": manifest["version"], "pack_digest": canonical_digest(manifest),
        "essential_bytes": essential, "resource_sha256": digests, "scenarios": scenarios,
    }


def engineering_metrics() -> dict:
    """Count only requested resource bodies. The selection is scripted, never inferred."""
    data = engineering()
    libraries = {name: installed(name, {}) for name in ("aag-workflows", "aag-agents")}
    for key, digest in data["baseline"].items():
        if libraries["aag-workflows"].resources[key]["digest"] != digest:
            raise ValueError("Baseline resource no longer identical to the reference")

    def measure(keys):
        sizes = {}
        for key in keys:
            lib = libraries["aag-agents" if key.startswith("aag-") else "aag-workflows"]
            sizes[key] = len(canonical_json(lib.body(key)).encode())
        return {"body_reads": len(keys), "body_bytes": sum(sizes.values())}

    scenarios = {}
    for case in data["cases"]:
        if (case["id"] in scenarios or not case["prompt"] or not case["expected"]
                or not set(case["reference"]) <= data["baseline"].keys()):
            raise ValueError("Invalid engineering scenario")
        scenarios[case["id"]] = {k: measure(case[k]) for k in ("reference", "candidate")}
    return {"reference": data["reference"], "corpus_sha256": canonical_digest(data),
            "scenarios": scenarios, "semantic_support": "not_evaluated",
            "unobserved": ["factual_accuracy", "counterexamples", "coverage",
                           "unnecessary_questions", "host_calls", "model_context"]}


def cli_resume(arguments: list[str]) -> tuple[dict, dict]:
    start = perf_counter_ns()
    process = subprocess.run(
        [sys.executable, "-c", CLI_PROBE, *arguments],
        capture_output=True, check=True, timeout=60,
    )
    elapsed = perf_counter_ns() - start
    ready, output, flushed = map(int, process.stderr.splitlines()[-1].split())
    return json.loads(process.stdout), {
        "startup_and_import_us": (ready - start) / 1000,
        "cli_to_buffer_us": (output - ready) / 1000,
        "stdout_write_and_flush_us": (flushed - output) / 1000,
        "wall_us": elapsed / 1000,
        "stdout_bytes": len(process.stdout),
    }


def handoff(root: Path, corpus: dict) -> dict:
    workspace, runtime, config = root / "project", root / "runtime", root / "config.toml"
    workspace.mkdir()
    config.touch()
    (workspace / "cache.py").write_bytes(corpus["fixture"]["cache.py"].encode("utf-8"))
    initialize_project(workspace, "cache-demo")
    service = GovernanceService(workspace, runtime, config)
    plan, record = corpus["plan"], corpus["record"]
    identity, revision = plan["plan_id"], plan["plan_revision"]
    started = perf_counter_ns()
    service.register_plan(plan)
    registered = perf_counter_ns()
    service.record_plan(record)
    recorded = perf_counter_ns()
    overview = service.plan_status(identity, revision)
    listed = perf_counter_ns()
    task_id = overview["next_task_id"]
    record_id = overview["tasks"][0]["progress_id"]
    if task_id != record["task_id"] or record_id != record["record_id"]:
        raise ValueError("Recorded progress did not preserve pending work")
    lookup = perf_counter_ns()
    detail = service.plan_status(identity, revision, task_id, record_id)
    retrieved = perf_counter_ns()
    resumed, cli = cli_resume([
        "--workspace", str(workspace), "--runtime-dir", str(runtime), "--config", str(config),
        "plan", "status", identity, "--plan-revision", str(revision),
        "--task-id", task_id, "--record-id", record_id,
    ])
    for status in (detail, resumed):
        if (status["version"] != 1 or status["task"] != plan["tasks"][0]
                or status["record"]["summary"] != record["summary"]
                or status["record"]["record_id"] != record_id):
            raise ValueError("The selected task or its recorded diagnosis was lost")
    return {
        "calls": {"service_direct": 4, "cli": 1, "mcp": 0},
        "service_us": {
            "register": (registered - started) / 1000,
            "record": (recorded - registered) / 1000,
            "overview": (listed - recorded) / 1000,
            "retrieve_task_and_record": (retrieved - lookup) / 1000,
        },
        "logical_json_bytes": {
            "plan": len(canonical_json(plan).encode("utf-8")),
            "record": len(canonical_json(record).encode("utf-8")),
            "detail": len(canonical_json(detail).encode("utf-8")),
        },
        "cli": cli, "recovered_record_id": resumed["record"]["record_id"],
    }


def audit_access(
    events: list[tuple[str, str]], workspace: Path, database: Path, *,
    after_discovery: int, before_service: int, before_operation: int,
) -> dict:
    """Check the cold-start trace, including the read-only binding check on reselection."""
    allowed_connections = (str(database), database.as_uri() + "?mode=ro")
    databases, sources = set(), set()
    for index, (event, file) in enumerate(events):
        if event == "sqlite3.connect":
            if index < before_service:
                raise ValueError("Premature database access")
            if file not in allowed_connections:
                raise ValueError("Unexpected SQLite connection")
            databases.add(database)
            continue

        path = Path(file)
        if path.is_relative_to(workspace.parent):
            unrelated = index >= after_discovery and not path.is_relative_to(workspace)
            if event != "open" or unrelated:
                raise ValueError("Project scan or unrelated project access")
            if path.parts[-2:] != (".aag", "project.yaml"):
                if index < before_operation:
                    raise ValueError("Source access before preparing a read")
                sources.add(path)
    if databases != {database} or sources != {workspace / "cache.py"}:
        raise ValueError("Expected only the selected database and source file")
    return {"distinct_databases": len(databases), "distinct_source_files": len(sources)}


def ecosystem_sample(root: Path, source: str, size: int, events: list | None) -> dict:
    projects = root / "projects"
    config = root / "config.toml"
    entries = ["[ecosystems.demo.projects]"]
    for index in range(size):
        alias = f"service{index}"
        workspace = projects / alias
        workspace.mkdir(parents=True)
        (workspace / "cache.py").write_bytes(source.encode("utf-8"))
        initialize_project(workspace, f"demo-{index}")
        entries.append(f"{alias} = {json.dumps(workspace.as_posix(), ensure_ascii=False)}")
    config.write_text("\n".join(entries), encoding="utf-8")
    # Target the last registration. Setup, response checks and audit analysis are untimed.
    target = f"service{size - 1}"
    workspace = projects / target
    if events is not None:
        events.clear()
    start = perf_counter_ns()
    ecosystem = Ecosystem("demo", runtime_dir=root / "runtime", config_file=config)
    initialized = perf_counter_ns()
    listing = ecosystem.projects()
    discovered = perf_counter_ns()
    by_alias = {entry["alias"]: entry for entry in listing["projects"]}
    if len(by_alias) != size or not all(p["initialized"] for p in by_alias.values()):
        raise ValueError("Incomplete ecosystem discovery")
    reference = by_alias[target]["project_ref"]
    after_discovery = len(events or ())
    resolve_start = perf_counter_ns()
    resolved = ecosystem.resolve(reference)
    resolved_at = perf_counter_ns()
    before_service = len(events or ())
    service = ecosystem.service(reference)
    opened = perf_counter_ns()
    if resolved != workspace or service.workspace != workspace:
        raise ValueError("Unexpected workspace selection")
    request = {"schema_version": "1", "request_id": "benchmark", "effect": "read",
               "capability": "workspace.read", "targets": ["cache.py"], "parameters": {}}
    before_operation = len(events or ())
    prepare_start = perf_counter_ns()
    run = service.prepare(request)
    prepared = perf_counter_ns()
    selected = ecosystem.service(reference)
    selected_at = perf_counter_ns()
    result = selected.execute(run["run_id"])
    executed = perf_counter_ns()
    if result["status"] != "succeeded" or result["result"]["evidence"][0]["content"] != source:
        raise ValueError("Governed read failed")

    if events is not None:
        counts = audit_access(
            events, workspace, service.store.database, after_discovery=after_discovery,
            before_service=before_service, before_operation=before_operation,
        )
        return {"projects": size, **counts}

    return {
        "projects": size, "listing_bytes": len(canonical_json(listing).encode("utf-8")),
        "service_us": {
            "initialize": (initialized - start) / 1000,
            "discover": (discovered - initialized) / 1000,
            "resolve": (resolved_at - resolve_start) / 1000,
            "first_service": (opened - resolved_at) / 1000,
            "prepare": (prepared - prepare_start) / 1000,
            "select_again": (selected_at - prepared) / 1000,
            "execute": (executed - selected_at) / 1000,
        },
    }


def ecosystems(temp_dir: Path, source: str, samples: int) -> dict:
    sizes = (1, 10, 32)
    events = None

    def sample(size: int) -> dict:
        with TemporaryDirectory(prefix="aag-ecosystem-", dir=temp_dir) as root:
            return ecosystem_sample(Path(root).resolve(), source, size, events)

    timings = [sample(size) for _ in range(samples) for size in sizes]

    # CPython audit hooks last until process exit. Install only after all timing samples.
    def observe(event, args):
        if (events is not None and event in {"open", "sqlite3.connect", "os.scandir", "os.listdir"}
                and isinstance(args[0], (str, bytes, os.PathLike))):
            events.append((event, os.fsdecode(args[0])))

    events = []
    sys.addaudithook(observe)
    try:
        checks = [sample(size) for size in sizes]
    finally:
        events = None
    return {"operation": "workspace.read", "samples_per_size": samples,
            "samples": timings, "access_checks": checks}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--revision", default="unknown", help="Source revision supplied by caller")
    parser.add_argument("--output", type=Path, help="New JSON file, defaults to stdout")
    parser.add_argument("--temp-dir", type=Path, default=Path(gettempdir()))
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("Use 1 to 100 samples per scenario")
    if args.temp_dir.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Choose a temporary directory outside the checkout")
    raw = Path(__file__).with_name("collaboration-corpus.json").read_bytes()
    corpus = json.loads(raw)
    instructions = instruction_sets(corpus["cases"])
    if corpus["schema_version"] != "1" or "resume" not in instructions["scenarios"]:
        parser.error("Expected a v1 collaboration corpus with a resume scenario")
    samples = []
    for _ in range(args.samples):
        with TemporaryDirectory(prefix="aag-benchmark-", dir=args.temp_dir) as root:
            samples.append(handoff(Path(root), corpus))
    report = {
        "schema_version": "1", "measurement": "synthetic_collaboration",
        "source_revision": args.revision, "source_revision_origin": "caller_or_unknown",
        "package_version": package_version(),
        "environment": {
            "python": platform.python_version(), "implementation": platform.python_implementation(),
            "system": platform.system(), "release": platform.release(), "machine": platform.machine(),
        },
        "corpus": corpus["id"], "corpus_sha256": hashlib.sha256(raw).hexdigest(),
        "instructions": instructions,
        "engineering": engineering_metrics(),
        "handoff": {"scenario": "resume", "sample_count": len(samples), "samples": samples},
        "ecosystems": ecosystems(args.temp_dir, corpus["fixture"]["cache.py"], args.samples),
        "limitations": [
            "Instruction sets are synthetic selections. No model, IDE or MCP traffic was observed.",
            "UTF-8 payloads do not establish tokens, credits, savings or actual model context.",
            "CLI timings include instrumentation. Pipe write and flush exclude client parsing.",
            "Recovering a fact does not establish its use by a model or semantic correctness.",
        ],
    }
    result = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(result)
    else:
        sys.stdout.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
