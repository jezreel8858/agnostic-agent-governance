"""Manual composition of the local runtime and its CLI/MCP compatibility facade."""

from __future__ import annotations

import hashlib
from functools import partial
from pathlib import Path

from aag.adapters.evidence.filesystem import workspace_root
from aag.adapters.evidence.manifest import observe_manifest, observed_at
from aag.adapters.execution import local
from aag.adapters.hosts import TARGETS as HOST_TARGETS
from aag.adapters.hosts import project_bundle
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import resolve_paths
from aag.adapters.storage.sqlite import RunStore
from aag.application.operations import OperationContext, Operations
from aag.application.project import PROJECT_FILE, check_parameters, initialize, load_project
from aag.application.tasks import BoundedChange
from aag.domain.errors import GovernanceError
from aag.domain.models import HostCapabilities
from aag.packs import load_default_policy, load_workflow

__all__ = ["GovernanceService", "HOST_TARGETS", "doctor", "initialize_project", "render_bundle",
           "workspace_root"]


def doctor(runtime_dir: Path | None, config_file: Path | None, *, probe: bool) -> dict:
    paths = resolve_paths(runtime_dir, config_file)
    report = {"status": "ok", "paths": paths.to_dict(),
              "capabilities": local.capabilities().to_dict(), "native_hosts_validated": False}
    if probe:
        report["probe"] = paths.probe()
    return report


def initialize_project(workspace: Path, project_id: str | None) -> dict:
    return initialize(workspace_root(workspace), project_id)


def render_bundle(workspace: Path, target: str, output: Path, *, host_version: str,
                  runtime_dir: Path | None, config_file: Path | None) -> dict:
    return project_bundle(workspace_root(workspace), target, output, host_version=host_version,
                          runtime_dir=runtime_dir, config_file=config_file)


def _load_context(workspace: Path) -> OperationContext:
    project, digest = load_project(workspace)
    return OperationContext(PROJECT_FILE, digest, load_default_policy(),
                            partial(check_parameters, project, digest))


class GovernanceService:
    """Coordinate trusted local adapters; model-supplied approvals are never accepted.

    ``approve`` and ``resolve`` are operator APIs, deliberately absent from MCP.
    The local operator and the installation are trusted. A user/agent with full
    shell access to this same account is not isolated by this Python object.
    """

    def __init__(self, workspace: Path, runtime_dir: Path | None = None,
                 config_file: Path | None = None):
        self.workspace = workspace_root(Path(workspace))
        self.paths = resolve_paths(runtime_dir, config_file)
        for path in (self.paths.state, self.paths.cache, self.paths.temporary, self.paths.logs):
            if path.resolve().is_relative_to(self.workspace):
                raise GovernanceError("runtime_inside_workspace", str(path))
        self.paths.ensure()
        workspace_id = hashlib.sha256(str(self.workspace).encode("utf-8")).hexdigest()
        self.store = RunStore(self.paths.state / "workspaces" / workspace_id / "runs.sqlite3")
        self.workspace_lock = WorkspaceLock(self.store.database.with_suffix(".sqlite3.lock"))

        observe = partial(observe_manifest, self.workspace)
        self._operations = Operations(
            store=self.store, lock=self.workspace_lock, workspace=self.workspace,
            temporary=self.paths.temporary, executor=local, host=local.capabilities(),
            context=partial(_load_context, self.workspace), observe=observe,
        )
        self._tasks = BoundedChange(
            operations=self._operations, store=self.store, lock=self.workspace_lock,
            observe=observe, now=observed_at, workflow=partial(load_workflow, "bounded-change"),
        )

    @property
    def host(self) -> HostCapabilities:
        return self._operations.host

    @host.setter
    def host(self, value: HostCapabilities) -> None:
        self._operations.host = value

    def evaluate_request(self, payload: dict) -> dict:
        return self._operations.evaluate_request(payload)

    def prepare(self, request: dict) -> dict:
        return self._operations.prepare(request)

    def status(self, run_id: str) -> dict:
        return self._operations.status(run_id)

    def approve(self, run_id: str, expected_digest: str) -> dict:
        return self._operations.approve(run_id, expected_digest)

    def execute(self, run_id: str) -> dict:
        return self._operations.execute(run_id)

    def reconcile(self, run_id: str) -> dict:
        return self._operations.reconcile(run_id)

    def resolve(self, run_id: str, expected_digest: str, outcome: str, note: str) -> dict:
        return self._operations.resolve(run_id, expected_digest, outcome, note)

    def prepare_task(self, payload: dict) -> dict:
        return self._tasks.prepare(payload)

    def approve_task(self, task_id: str, proposal_revision: int, expected_digest: str) -> dict:
        return self._tasks.approve(task_id, proposal_revision, expected_digest)

    def execute_task(self, task_id: str, proposal_revision: int) -> dict:
        return self._tasks.execute(task_id, proposal_revision)

    def task_status(self, task_id: str, proposal_revision: int) -> dict:
        return self._tasks.status(task_id, proposal_revision)

    def reconcile_task(self, task_id: str, proposal_revision: int) -> dict:
        return self._tasks.reconcile(task_id, proposal_revision)
