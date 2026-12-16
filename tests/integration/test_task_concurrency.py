"""Real application processes serialize effects and finalization with pipe barriers."""

from __future__ import annotations

import hashlib
import multiprocessing
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml

from aag.adapters.execution import local
from aag.application.project import initialize
from aag.application.service import GovernanceService
from aag.domain.errors import GovernanceError


def _execute_with_barrier(workspace, runtime, boundary, connection):
    """Pause a real executor at one boundary, without substituting its effects."""
    service = GovernanceService(Path(workspace), runtime_dir=Path(runtime))
    original_execute = local.execute
    original_completion = service.store.record_task_completion

    def rendezvous():
        connection.send({"boundary": boundary})
        if connection.recv() != "continue":
            raise RuntimeError("Unexpected barrier instruction")

    def execute(root, request, temporary):
        if request.effect == "execute" and boundary == "before_check":
            rendezvous()
        result = original_execute(root, request, temporary)
        if request.effect == "execute" and boundary == "after_check":
            rendezvous()
        return result

    def complete(*args, **kwargs):
        rendezvous()
        return original_completion(*args, **kwargs)

    local.execute = execute
    if boundary == "before_completion":
        service.store.record_task_completion = complete
    try:
        result = service.execute_task("concurrent-task", 1)
        connection.send({"result": result})
    except BaseException as error:
        connection.send({"error": getattr(error, "code", type(error).__name__), "message": str(error)})
    finally:
        connection.close()


@pytest.fixture
def prepared_task(tmp_path):
    workspace, runtime = tmp_path / "workspace", tmp_path / "runtime"
    workspace.mkdir()
    calls = tmp_path / "check-calls.txt"
    (workspace / "target.txt").write_bytes(b"old\n")
    (workspace / "check.py").write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "with Path(sys.argv[1]).open('a', encoding='utf-8') as log:\n"
        "    log.write('executed\\n')\n"
        "assert Path('target.txt').read_bytes() == b'new\\n'\n",
        encoding="utf-8",
    )
    initialize(workspace)
    config_path = workspace / ".aag" / "project.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["checks"] = {"focused": {"argv": [sys.executable, "check.py", str(calls)],
                                       "timeout_seconds": 10}}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    service = GovernanceService(workspace, runtime_dir=runtime)
    task = service.prepare_task({
        "schema_version": "1", "task_id": "concurrent-task", "proposal_revision": 1,
        "objective": "Verify the reviewed change while excluding concurrent mediated writes",
        "workflow": "bounded-change",
        "changes": [{"path": "target.txt", "before_sha256": hashlib.sha256(b"old\n").hexdigest(),
                     "content": "new\n"}],
        "checks": [{"name": "focused", "inputs": ["check.py"]}],
    })
    service.approve_task("concurrent-task", 1, task["proposal_digest"])
    # Approve a future preimage explicitly; the executor still checks it immediately
    # before effect. This operation must not interleave with the task or its receipt.
    independent = service.prepare({
        "schema_version": "1", "request_id": "independent-write", "capability": "workspace.write",
        "effect": "write", "targets": ["target.txt"],
        "parameters": {"changes": [{"path": "target.txt",
                                    "before_sha256": hashlib.sha256(b"new\n").hexdigest(),
                                    "content": "later\n"}]},
    })
    service.approve(independent["run_id"], independent["request_digest"])
    return service, workspace, runtime, calls, independent


@contextmanager
def paused_task(workspace, runtime, boundary):
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    process = context.Process(target=_execute_with_barrier,
                              args=(str(workspace), str(runtime), boundary, child))
    process.start()
    child.close()
    try:
        assert parent.poll(15), "The application process did not reach the barrier"
        message = parent.recv()
        assert message == {"boundary": boundary}, message
        yield process, parent
    finally:
        if process.is_alive():
            process.kill()
        process.join(timeout=15)
        parent.close()


@pytest.mark.parametrize("boundary", ["before_check", "before_completion"])
def test_active_task_and_finalization_exclude_standalone_effects_and_valid_status(prepared_task, boundary):
    service, workspace, runtime, calls, independent = prepared_task
    with paused_task(workspace, runtime, boundary) as (process, connection):
        assert (workspace / "target.txt").read_bytes() == b"new\n"
        assert service.store.get_task("concurrent-task", 1)["completion"] is None
        if boundary == "before_check":
            assert not calls.exists()
            assert len(service.store.active_runs()) == 1
        else:
            assert calls.read_text(encoding="utf-8") == "executed\n"
            assert service.store.active_runs() == []
        for action in (lambda: service.execute(independent["run_id"]),
                       lambda: service.task_status("concurrent-task", 1)):
            with pytest.raises(GovernanceError) as caught:
                action()
            assert caught.value.code == "workspace_busy"
        assert service.store.get(independent["run_id"])["status"] == "ready"
        assert service.store.get_task("concurrent-task", 1)["completion"] is None
        connection.send("continue")
        assert connection.poll(15), "The application process did not finish"
        reply = connection.recv()
        assert "result" in reply, reply
        assert reply["result"]["status"] == "completed"
        assert reply["result"]["current_verification"]["valid"] is True
        process.join(timeout=15)
        assert process.exitcode == 0
    assert service.execute(independent["run_id"])["status"] == "succeeded"
    current = service.task_status("concurrent-task", 1)
    assert current["status"] == "stale"
    assert current["current_verification"]["valid"] is False
    assert current["completion"] is not None  # Historical receipt is preserved.


def test_crashed_executor_releases_lock_but_durable_running_needs_resolution_without_replay(prepared_task):
    service, workspace, runtime, calls, independent = prepared_task
    with paused_task(workspace, runtime, "after_check") as (process, _connection):
        assert calls.read_text(encoding="utf-8") == "executed\n"
        process.kill()
        process.join(timeout=15)
        assert process.exitcode != 0
        with service.workspace_lock:
            pass  # OS ownership disappeared, although the durable marker remains.
        active = service.store.active_runs()
        assert len(active) == 1
        assert active[0]["request"]["effect"] == "execute"
        report = service.task_status("concurrent-task", 1)
        assert report["status"] == "running"
        assert report["current_verification"]["valid"] is False
        assert report["completion"] is None
        assert service.execute_task("concurrent-task", 1)["status"] == "running"
        with pytest.raises(GovernanceError) as caught:
            service.execute(independent["run_id"])
        assert caught.value.code == "workspace_busy"
        with pytest.raises(GovernanceError) as caught:
            service.reconcile_task("concurrent-task", 1)
        assert caught.value.code == "execution_may_be_active"
        service.resolve(active[0]["run_id"], active[0]["request_digest"], "succeeded",
                        "The executor was terminated after the command returned")
        report = service.execute_task("concurrent-task", 1)
        assert report["current_verification"]["valid"] is False
        assert report["completion"] is None
        assert "check_not_observed:1" in report["current_verification"]["reasons"]
        assert calls.read_text(encoding="utf-8") == "executed\n"
        assert service.store.active_runs() == []
