"""Synthetic host. Use an installed AAG and a new, disposable directory."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def demo(base: Path) -> None:
    if base.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Choose a directory outside the AAG checkout")
    base.mkdir(parents=True, exist_ok=False)
    aliases = ("service-a", "service-b", "frontend")
    config = base / "operator.toml"
    config.write_text(
        'runtime_dir = "runtime"\n[ecosystems.demo.projects]\n'
        + "".join(f'{alias} = "{alias}"\n' for alias in aliases), encoding="utf-8",
    )
    selection = ["--ecosystem", "demo"]

    def cli(*args, expected=0):
        # Each invocation resumes from disk, without an in-memory service or selected project.
        process = subprocess.run(
            [sys.executable, "-B", "-m", "aag", "--config", str(config), *args],
            cwd=base, capture_output=True, encoding="utf-8", timeout=30,
            env={k: v for k, v in os.environ.items() if k != "AAG_RUNTIME_DIR"},
        )
        if process.returncode != expected:
            raise RuntimeError(process.stderr or process.stdout)
        return json.loads(process.stdout)

    def save(name, content):
        path = base / f"{name}.json"
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        return str(path)

    for alias in aliases:
        root = base / alias
        root.mkdir()
        (root / "contract.txt").write_bytes(b"v1\n")
        (root / "check.py").write_text(
            "from pathlib import Path\n"
            "if Path('contract.txt').read_bytes() != b'v2\\n':\n"
            "    raise SystemExit('Expected contract v2')\n", encoding="utf-8",
        )
        cli("--workspace", str(root), "init", "--project-id", f"demo-{alias}")
    listing = cli(*selection, "projects")
    refs = {p["alias"]: p["project_ref"] for p in listing["projects"] if p["initialized"]}

    def submit(alias, action, name, payload):
        return cli(*selection, "--project", refs[alias], "plan", action,
                   "--file", save(name, payload))["result"]

    identity = {"plan_id": "contract", "plan_revision": 1}
    projects = []
    for alias in aliases:
        scope = {
            "scope": ["contract.txt", "check.py"], "objective": f"Adopt contract v2 in {alias}",
            "acceptance_criteria": ["The file contains the exact v2 line."], "validation": ["python check.py"],
        }
        plan = {
            "schema_version": "1", **identity, **scope, "baseline": {"repository": alias, "revision": "v1"},
            "decisions": ["Change the producer before its consumer."],
            "tasks": [{**scope, "task_id": "adopt", "review_required": alias == "service-a"}],
        }
        receipt = submit(alias, "register", alias, plan)
        projects.append({"project_ref": refs[alias], **receipt})

    def task(alias):
        return {"project_ref": refs[alias], "plan_id": "contract", "task_id": "adopt"}

    a, b, front = aliases
    artifact = save("shared", {
        "schema_version": "1", "ecosystem_id": "demo", "plan_id": "release", "plan_revision": 1,
        "objective": "Coordinate release of contract v2", "projects": projects,
        "dependencies": [{"task": task(b), "depends_on": task(a)},
                         {"task": task(front), "depends_on": task(b)}],
    })

    def inspect(label, next_alias, *, partial=False):
        status = cli(*selection, "ecosystem-plan", "status", "--file", artifact, expected=int(partial))
        if status["ready_tasks"] != [task(next_alias)] or status["partial"] != partial:
            raise RuntimeError(status)
        states = [entry["tasks"][0]["state"] for entry in status["projects"]]
        print(label, states, "next", next_alias)
        return status

    inspect("planned", a)
    fact = {"schema_version": "1", **identity, "task_id": "adopt"}
    submit(a, "record", "progress", {
        **fact, "record_id": "analysis", "expected_version": 0, "kind": "progress",
        "summary": "Producer identified", "pending": ["Update the contract"],
    })

    def implement(alias, version):
        # The host edits its own synthetic files and reports its native check.
        (base / alias / "contract.txt").write_bytes(b"v2\n")
        subprocess.run([sys.executable, "-B", "check.py"], cwd=base / alias, check=True, timeout=10)
        return submit(alias, "record", f"{alias}-impl", {
            **fact, "record_id": "impl", "expected_version": version, "kind": "implementation",
            "summary": "Adopted v2", "declared_tests": ["python check.py passed"],
        })

    implementation = implement(a, 1)
    inspect("awaiting review", a)
    if (base / a / "contract.txt").read_bytes() != b"v2\n":
        raise RuntimeError("Unexpected producer content")
    submit(a, "record", "review", {
        **fact, "record_id": "review", "expected_version": 2, "kind": "review",
        "summary": "Checked the exact producer line", "origin": "self_review", "verdict": "PASS",
        "implementation_id": "impl", "binding_digest": implementation["binding_digest"],
        "findings": [], "limitations": ["Synthetic self-review"], "declared_tests": ["python check.py"],
    })
    inspect("reviewed", b)
    implement(b, 0)
    inspect("resumed", front)
    (base / a / "contract.txt").write_bytes(b"v3\n")
    stale = inspect("modified", a, partial=True)
    producer, consumer, ui = [p["tasks"][0] for p in stale["projects"]]
    if (producer["state"] != "stale" or producer["review"]["current"]
            or not consumer["blocked_by"] or not ui["blocked_by"]):
        raise RuntimeError(stale)
    print("Shared plan", artifact, stale["plan_digest"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="New directory outside any checkout")
    demo(parser.parse_args().directory.expanduser().resolve())
