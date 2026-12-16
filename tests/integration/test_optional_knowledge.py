"""Local effects and task completion in a fresh process without optional integrations."""

import os
import subprocess
import sys
from pathlib import Path


def test_local_operations_and_tasks_without_knowledge_adapters(tmp_path):
    # A clean interpreter catches eager imports even when other tests loaded the adapters.
    result = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve())], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")},
        capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0, result.stderr


class _MissingIntegrations:
    modules = {"aag.adapters.knowledge", "aag.adapters.knowledge.notebooklm", "aag.adapters.evidence.sync", "mcp", "notebooklm_tools"}

    def __init__(self):
        self.attempts = []

    def find_spec(self, fullname, path, target=None):
        if fullname in self.modules:
            self.attempts.append(fullname)
            raise ModuleNotFoundError(fullname)


def _exercise_local_runtime(root, settings):
    import yaml

    from aag.application.service import GovernanceService, initialize_project

    workspace = root / "workspace"
    workspace.mkdir(parents=True)
    config = root / "operator.toml"
    config.write_text(settings, encoding="utf-8")
    initialized = initialize_project(workspace, "local")
    project = initialized["project"]
    project["checks"] = {"focused": {"argv": ["{python}", "-B", "check.py"]}}
    Path(initialized["path"]).write_text(yaml.safe_dump(project), encoding="utf-8")
    check = "from pathlib import Path\nassert Path('answer.txt').read_bytes() == b'42'\n"
    (workspace / "check.py").write_text(check, encoding="utf-8")
    service = GovernanceService(workspace, runtime_dir=root / "runtime", config_file=config)
    read = service.prepare({
        "schema_version": "1", "request_id": "read", "capability": "workspace.read",
        "effect": "read", "targets": ["check.py"], "parameters": {},
    })
    assert service.execute(read["run_id"])["status"] == "succeeded"
    task = service.prepare_task({
        "schema_version": "1", "task_id": "local", "proposal_revision": 1,
        "objective": "Write and check the answer", "workflow": "bounded-change",
        "changes": [{"path": "answer.txt", "before_sha256": None, "content": "42"}],
        "checks": [{"name": "focused", "inputs": ["check.py"]}],
    })
    assert task["status"] == "pending_approval"
    service.approve_task("local", 1, task["proposal_digest"])
    assert service.execute_task("local", 1)["status"] == "completed"
    assert (workspace / "answer.txt").read_bytes() == b"42"
    assert service.task_status("local", 1)["current_verification"]["valid"] is True


if __name__ == "__main__":
    missing = _MissingIntegrations()
    assert missing.modules.isdisjoint(sys.modules)
    sys.meta_path.insert(0, missing)
    _exercise_local_runtime(Path("absent"), "")
    _exercise_local_runtime(Path("disabled"), "[knowledge.connections.notes]\nenabled = false\n")
    _exercise_local_runtime(Path("invalid"), "[knowledge.connections.notes]\nenabled = true\nprovider = 42\n")
    assert not missing.attempts, missing.attempts
