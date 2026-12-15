"""Measure the packaged skill corpus offline, with disposable synthetic approvals."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from time import perf_counter_ns

from policy import package_version

from aag.adapters.skills.seeds import SEEDS, load_seed
from aag.application.service import import_seeds, initialize_project, render_bundle, skill_library
from aag.contracts.validation import validate
from aag.domain.serialization import canonical_digest
from aag.domain.skill_admission import admit, scan


def sizes(seed: dict) -> dict:
    final = seed["curated"]
    # Admission emits a JSON string for the description on the third line.
    description = json.loads(final["SKILL.md"].splitlines()[2].removeprefix("description: "))
    return {
        "digest": seed["digest"],
        "snapshot_bytes": sum(len(text.encode()) for text in seed["original"].values()),
        "curated_bytes": sum(len(text.encode()) for text in final.values()),
        "description_bytes": len(description.encode()),
        "skill_bytes": len(final["SKILL.md"].encode()),
        "reference_bytes": sum(len(text.encode()) for path, text in final.items()
                               if path not in {"SKILL.md", "LICENSE", "ATTRIBUTION"}),
    }


def scenario(root: Path, library, seeds: dict, ids: tuple[str, ...]) -> dict:
    selectors = [f"{key}@{seeds[key]['digest']}" for key in ids]
    integrity_us = None
    if selectors:
        start = perf_counter_ns()
        with library.selection(selectors) as selected:
            pass
        integrity_us = (perf_counter_ns() - start) / 1000
        if set(selected) != set(ids):
            raise ValueError("Unexpected skill selection")

    output = root / f"bundle-{len(ids)}"
    start = perf_counter_ns()
    render_bundle(root / "project", "codex", output, host_version="unknown",
                  runtime_dir=root / "runtime", config_file=root / "config.toml", skills=selectors)
    projection_us = (perf_counter_ns() - start) / 1000

    # Check the actual output independently of the timed calls.
    guide_bytes = (output / "AGENTS.md").stat().st_size
    for key, seed in seeds.items():
        directory = output / ".agents" / "skills" / key
        if key not in ids:
            if directory.exists():
                raise ValueError("An unselected skill was projected")
            continue
        for path, content in seed["curated"].items():
            if (directory / path).read_bytes() != content.encode():
                raise ValueError("Projected bytes differ from the corpus")
    resources = [sizes(seeds[key]) for key in ids]
    loaded = guide_bytes + sum(item["skill_bytes"] for item in resources)
    return {
        "selection": ids, "integrity_us": integrity_us, "selection_and_projection_us": projection_us,
        "guide_bytes": guide_bytes,
        "external_description_bytes": sum(item["description_bytes"] for item in resources),
        "guide_and_external_skills_bytes": loaded,
        "with_references_bytes": loaded + sum(item["reference_bytes"] for item in resources),
    }


def sample(root: Path, seeds: dict) -> dict:
    (root / "project").mkdir()
    initialize_project(root / "project", "synthetic")
    config = root / "config.toml"
    config.write_text("", encoding="utf-8")
    library = skill_library(runtime_dir=root / "runtime", config_file=config)
    start = perf_counter_ns()
    imported = import_seeds(library)["versions"]
    import_us = (perf_counter_ns() - start) / 1000
    if ({item["skill_id"]: item["digest"] for item in imported}
            != {key: seed["digest"] for key, seed in seeds.items()}
            or any(item["status"] != "reviewed" for item in imported)):
        raise ValueError("Expected all six exact versions without operator approval")

    data = {key: {path: text.encode() for path, text in seed["curated"].items()}
            for key, seed in seeds.items()}
    start = perf_counter_ns()
    for key, seed in seeds.items():
        validate("skill_manifest", seed["manifest"])
        final = admit(key, data[key])
        if final != data[key] or scan(final) != seed["manifest"]["findings"]:
            raise ValueError("Unexpected admission result")
    validation_us = (perf_counter_ns() - start) / 1000

    # Synthetic only. The caller cannot select a persistent catalog.
    for key, seed in seeds.items():
        library.approve(key, seed["digest"], reviewed=True, accept_risks=True)
    return {
        "import_us": import_us, "validation_us": validation_us,
        "scenarios": [scenario(root, library, seeds, ids) for ids in ((), ("mattpocock-tdd",), SEEDS)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--revision", default="unknown", help="Source revision supplied by caller")
    parser.add_argument("--output", type=Path, help="New JSON file, defaults to stdout")
    parser.add_argument("--temp-dir", type=Path, default=Path(gettempdir()))
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("Use 1 to 100 samples per scenario")
    temp_dir = args.temp_dir.resolve()
    if temp_dir.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Choose a temporary directory outside the checkout")

    seeds = {key: load_seed(key) for key in SEEDS}
    corpus = {key: sizes(seed) for key, seed in seeds.items()}
    results = []
    for _ in range(args.samples):
        with TemporaryDirectory(prefix="aag-skill-benchmark-", dir=temp_dir) as root:
            results.append(sample(Path(root), seeds))
    report = {
        "schema_version": "1", "measurement": "offline_skill_imports", "target": "codex",
        "approval": "synthetic_disposable_only",
        "source_revision": args.revision, "source_revision_origin": "caller_or_unknown",
        "package_version": package_version(),
        "environment": {"python": platform.python_version(), "system": platform.system(),
                        "release": platform.release(), "machine": platform.machine()},
        "corpus": corpus, "corpus_digest": canonical_digest(corpus), "samples": results,
        "limitations": [
            "Import includes validation. Rendering includes integrity checks. Do not sum timings.",
            "No network, model, IDE or MCP traffic was measured.",
            "UTF-8 sizes describe synthetic instruction sets, not model context or tokens.",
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
