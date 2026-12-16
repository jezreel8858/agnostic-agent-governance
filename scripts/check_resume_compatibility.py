"""Pass fresh plan_status responses to the real pre-evolution v1 validator."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def produce(work: Path) -> dict:
    from _compatibility import ROOT

    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "benchmarks")]
    from continuity import PLAN, complete, prepare

    service, link = prepare(work)
    shared = {
        "scope": ["answer.txt"], "objective": "Discuss the answer",
        "acceptance_criteria": ["Answer is exact"], "validation": ["Check answer"],
    }
    service.register_plan({
        "schema_version": "1", "plan_id": "guided", "plan_revision": 1,
        "baseline": {"repository": "demo", "revision": "fixture"}, "decisions": [],
        "tasks": [{**shared, "task_id": "explain"}], **shared,
    })
    samples = {"guided": service.plan_status("guided", view="resume")}

    def capture(expected):
        response = service.plan_status(PLAN, view="resume")
        if response["evidence"]["bounded_status"] != expected:
            raise RuntimeError(f"Expected a governed task in state {expected}")
        samples[expected] = response

    capture("pending_approval")
    complete(service, link)
    capture("completed")
    with (service.workspace / "verify.py").open("a", encoding="utf-8") as stream:
        stream.write("\n# external change\n")
    capture("stale")
    if (service.workspace / "counter.txt").read_text() != "x":
        raise RuntimeError("Unexpected check execution")
    return samples


def consume(source: Path) -> None:
    sys.path.insert(0, str(source))
    from aag.contracts import validation
    from aag.domain.errors import GovernanceError

    if not Path(validation.__file__).resolve().is_relative_to(source):
        raise RuntimeError("Expected the validator from the extracted base")
    for label, sample in json.load(sys.stdin.buffer).items():
        if validation.validate("plan_resume", sample) != sample:
            raise RuntimeError(f"Prior validator changed {label}")
        for field in ("reuse", "unknown"):
            try:
                validation.validate("plan_resume", {**sample, field: None})
            except GovernanceError as exc:
                if exc.code != "invalid_contract":
                    raise
            else:
                raise RuntimeError(f"Prior validator allowed {field}")
        print(f"{label}: compatible, extra fields rejected")


def run() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _compatibility import BASE, extract_base

    with tempfile.TemporaryDirectory(prefix="aag-resume-") as folder:
        work = Path(folder).resolve()
        prior = extract_base(work)
        samples = produce(work)
        subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(prior / "src")],
            cwd=work, input=json.dumps(samples).encode(), check=True, timeout=90,
            env={k: v for k, v in os.environ.items() if not k.startswith("AAG_")},
        )
        print(f"Validated {len(samples)} plan_resume responses with {BASE[:7]}.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    else:
        consume(Path(sys.argv[1]))
