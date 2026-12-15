"""Prepare and optionally approve one bounded task in a disposable workspace."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from aag.adapters.evidence.filesystem import sha256
from aag.application.project import initialize
from aag.application.service import GovernanceService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    parser.add_argument("--approve", action="store_true",
                        help="Explicitly authorize ONLY this disposable fixture's bounded task")
    args = parser.parse_args()
    root = args.workspace.resolve()
    if root.exists() and any(root.iterdir()):
        parser.error("Use a new, empty workspace; this example never overwrites a project")
    if args.runtime_dir.resolve().is_relative_to(root):
        parser.error("Runtime must be outside the example workspace")
    root.mkdir(parents=True, exist_ok=True)
    original = "def add(left, right):\n    return left - right\n"
    corrected = "def add(left, right):\n    return left + right\n"
    (root / "calculator.py").write_text(original, encoding="utf-8", newline="\n")
    (root / "test_calculator.py").write_text(
        "import unittest\nfrom calculator import add\n\n"
        "class CalculatorTest(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
        encoding="utf-8", newline="\n",
    )
    initialize(root, "local-change-demo")
    config_path = root / ".aag" / "project.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["checks"] = {"focused-tests": {
        "argv": ["{python}", "-B", "-m", "unittest", "test_calculator"], "timeout_seconds": 30,
    }}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8", newline="\n")
    service = GovernanceService(root, runtime_dir=args.runtime_dir.resolve())
    task_id, proposal_revision = "local-change-demo", 1
    task = {
        "schema_version": "1", "task_id": task_id, "proposal_revision": proposal_revision,
        "objective": "Make add(2, 3) return 5 and run the focused calculator test.",
        "workflow": "bounded-change",
        "changes": [{"path": "calculator.py", "before_sha256": sha256(original.encode("utf-8")),
                     "content": corrected}],
        "checks": [{"name": "focused-tests", "inputs": ["calculator.py", "test_calculator.py"]}],
    }
    request_path = root / "task-request.json"
    request_path.write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")
    pending = service.prepare_task(task)
    report = {"workspace": str(root), "runtime_dir": str(args.runtime_dir.resolve()),
              "task": pending, "task_request": str(request_path),
              "operator_approval_required": not args.approve}
    if args.approve:
        # The flag authorizes this known fixture, never arbitrary task files or future revisions.
        service.approve_task(task_id, proposal_revision, pending["proposal_digest"])
        service.execute_task(task_id, proposal_revision)
        report["task"] = service.task_status(task_id, proposal_revision)
        if not report["task"]["completion"] or not report["task"]["current_verification"]["valid"]:
            print(json.dumps(report, indent=2))
            return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
