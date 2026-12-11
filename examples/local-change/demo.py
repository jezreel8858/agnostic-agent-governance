"""A disposable, explicitly authorized fixture demonstrating the real local adapter."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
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
                        help="Explicitly authorize ONLY this disposable fixture's write and test")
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
    read = {"schema_version": "1", "request_id": "demo-read", "capability": "workspace.read",
            "effect": "read", "targets": ["calculator.py"], "parameters": {}}
    read_run = service.prepare(read)
    service.execute(read_run["run_id"])
    write = {"schema_version": "1", "request_id": "demo-write", "capability": "workspace.write",
             "effect": "write", "targets": ["calculator.py"], "parameters": {"changes": [{
                 "path": "calculator.py", "before_sha256": sha256(original.encode("utf-8")),
                 "content": corrected,
             }]}}
    check = {"schema_version": "1", "request_id": "demo-check", "capability": "process.execute",
             "effect": "execute", "targets": ["test_calculator.py"],
             "parameters": {"check": "focused-tests"}}
    for name, payload in (("read-request.json", read), ("write-request.json", write),
                          ("check-request.json", check)):
        (root / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    pending = service.prepare(write)
    report = {"workspace": str(root), "runtime_dir": str(args.runtime_dir.resolve()),
              "write": pending, "check_request": str(root / "check-request.json"),
              "operator_approval_required": not args.approve}
    if args.approve:
        # Explicit flag authorizes only the known fixture; a failing RED is observed before changing it.
        red = subprocess.run([sys.executable, "-B", "-m", "unittest", "test_calculator"], cwd=root,
                             capture_output=True, text=True, check=False, timeout=30)
        if red.returncode == 0:
            raise RuntimeError("Expected the fixture's baseline test to fail")
        report["red_exit_code"] = red.returncode
        service.approve(pending["run_id"], pending["request_digest"])
        report["write"] = service.execute(pending["run_id"])
        check_run = service.prepare(check)
        service.approve(check_run["run_id"], check_run["request_digest"])
        report["check"] = service.execute(check_run["run_id"])
        if report["write"]["status"] != "succeeded" or report["check"]["status"] != "succeeded":
            print(json.dumps(report, indent=2))
            return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
