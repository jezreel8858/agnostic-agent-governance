"""Manual composition of the local runtime and its CLI/MCP compatibility facade."""

from __future__ import annotations

import hashlib
import os
from contextlib import nullcontext
from dataclasses import replace
from functools import partial
from pathlib import Path

from aag.adapters.evidence.filesystem import workspace_root
from aag.adapters.evidence.manifest import observe_manifest, observed_at
from aag.adapters.execution import local
from aag.adapters.hosts import TARGETS as HOST_TARGETS
from aag.adapters.hosts import ecosystem_bundle, project_bundle
from aag.adapters.storage.ecosystems import Registry
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import RuntimePaths, resolve_paths
from aag.adapters.storage.sqlite import RunStore
from aag.application.consultations import (
    Connection,
    Consultations,
    KnowledgeProvider,
    SourceCatalog,
)
from aag.application.ecosystem_plans import ecosystem_plan_status
from aag.application.operations import OperationContext, Operations
from aag.application.plans import Plans
from aag.application.project import PROJECT_FILE, check_parameters, initialize, load_project
from aag.application.tasks import BoundedChange
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_CONTROLS, KNOWLEDGE_EFFECT
from aag.domain.models import HostCapabilities
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy, load_workflow

__all__ = ["Ecosystem", "GovernanceService", "HOST_TARGETS", "bind_legacy_state", "doctor",
           "initialize_project", "render_bundle", "workspace_root", "skill_library",
           "import_seeds", "import_skill", "curate_skill", "verify_skill_bundle"]


def _database(workspace: Path, paths: RuntimePaths) -> Path:
    workspace_id = hashlib.sha256(str(workspace).encode("utf-8")).hexdigest()
    return paths.state / "workspaces" / workspace_id / "runs.sqlite3"


def _check_runtime(workspace: Path, paths: RuntimePaths) -> None:
    for path in (paths.state, paths.cache, paths.temporary, paths.logs):
        if path.resolve().is_relative_to(workspace):
            raise GovernanceError("runtime_inside_workspace", str(path))


def bind_legacy_state(workspace: Path, runtime_dir: Path | None, config_file: Path | None) -> dict:
    """Operator-only assertion of continuity for a database predating workspace IDs."""
    root = workspace_root(workspace)
    paths = resolve_paths(runtime_dir, config_file)
    _check_runtime(root, paths)
    database = _database(root, paths)
    if not database.is_file():
        raise GovernanceError("legacy_state_missing", "Expected an existing legacy workspace database")
    with WorkspaceLock(database.with_suffix(".sqlite3.lock")):
        store = RunStore(database, workspace=root, bind_legacy=True)
    return {"status": "bound", "legacy_version": store.legacy_version}


def _registered_project(root: Path) -> str:
    try:
        project, _ = load_project(root)
    except GovernanceError as exc:
        if exc.code == "target_missing":
            raise GovernanceError("project_not_initialized", "Initialize this project first") from exc
        raise
    except (ValueError, RecursionError, OSError) as exc:
        raise GovernanceError("invalid_project_config", "Cannot read project manifest") from exc
    return project["project_id"]


def doctor(runtime_dir: Path | None, config_file: Path | None, *, probe: bool) -> dict:
    paths = resolve_paths(runtime_dir, config_file)
    report = {"status": "ok", "paths": paths.to_dict(),
              "capabilities": local.capabilities().to_dict(), "native_hosts_validated": False}
    if probe:
        report["probe"] = paths.probe()
    return report


def initialize_project(workspace: Path, project_id: str | None) -> dict:
    return initialize(workspace_root(workspace), project_id)


def skill_library(runtime_dir: Path | None, config_file: Path | None = None,
                  workspace: Path | None = None, *, paths: RuntimePaths | None = None):
    from aag.adapters.skills.storage import SkillStorage
    from aag.application.skill_imports import SkillImports

    paths = paths or resolve_paths(runtime_dir, config_file)
    if workspace is not None:
        _check_runtime(workspace_root(workspace), paths)
    return SkillImports(SkillStorage(paths.state), observed_at)


def import_seeds(library, skill_id: str | None = None) -> dict:
    from aag.adapters.skills.seeds import SEEDS, SeedSource, load_seed

    versions = []
    for name in SEEDS if skill_id is None else [skill_id]:
        seed = load_seed(name)
        versions.append(library.import_seed(seed, SeedSource(seed)))
    return {"versions": versions}


def import_skill(library, skill_id: str, source: str, path: str,
                 repository: str | None, revision: str | None) -> dict:
    if source == "github" and repository and revision:
        if os.environ.get("AAG_DISABLE_GITHUB_SKILLS"):
            raise GovernanceError("skill_source_disabled", "GitHub acquisition disabled locally")
        from aag.adapters.skills.github import GitHubSource

        return library.acquire(skill_id, GitHubSource(repository, revision, path))
    if source == "filesystem" and repository is None and revision is None:
        from aag.adapters.skills.filesystem import FilesystemSource

        return library.acquire(skill_id, FilesystemSource(Path(path)))
    raise GovernanceError("invalid_skill_source", "Only GitHub requires --repository and --ref")


def curate_skill(library, skill_id: str, digest: str, review: Path, license_name: str,
                 attribution: str, adapted: Path | None) -> dict:
    from aag.adapters.skills.filesystem import FilesystemSource
    from aag.adapters.skills.storage import read_document

    return library.curate(skill_id, digest, read_document(review), license_name, attribution,
                          FilesystemSource(adapted) if adapted else None)


def verify_skill_bundle(library, bundle: Path, skills: list[str]) -> dict:
    from aag.adapters.hosts.projections import verify_external
    from aag.adapters.skills.storage import read_document

    with library.selection(skills) as selected:
        return verify_external(bundle.expanduser().absolute(), selected, read_document)


def _selected_skills(paths: RuntimePaths, output: Path, skills: list[str]):
    root = paths.state / "skills"
    dest = output.expanduser().resolve()
    if root.is_relative_to(dest) or dest.is_relative_to(root):
        raise GovernanceError("skill_bundle_conflict", "Keep staging separate from library state")
    return skill_library(None, paths=paths).selection(skills)


def render_bundle(workspace: Path, target: str, output: Path, *, host_version: str,
                  runtime_dir: Path | None, config_file: Path | None,
                  skills: list[str] | None = None) -> dict:
    root = workspace_root(workspace)
    selection = nullcontext()
    if skills:
        paths = resolve_paths(runtime_dir, config_file)
        _check_runtime(root, paths)
        selection = _selected_skills(paths, output, skills)
    with selection as selected:
        return project_bundle(root, target, output, host_version=host_version, external=selected,
                              runtime_dir=runtime_dir, config_file=config_file)


def _provider(settings: dict, base: Path) -> KnowledgeProvider:
    if settings["adapter"] == "notebooklm-mcp":
        from aag.adapters.knowledge.notebooklm import NotebookLMClient

        return NotebookLMClient.from_settings(settings, base)
    raise GovernanceError("knowledge_provider_unavailable", "Unknown provider")


def _catalog(settings: dict, base: Path) -> SourceCatalog:
    if settings["adapter"] == "notebooklm-codebase-sync":
        from aag.adapters.evidence.sync import SyncCatalog

        return SyncCatalog(settings, base)
    raise GovernanceError("knowledge_catalog_unavailable", "Unknown catalog")


def _connection(workspace: Path, path: Path, connection_id: str) -> Connection:
    if path.resolve().is_relative_to(workspace):
        raise GovernanceError("knowledge_config_inside_workspace", "Use an external operator configuration")
    try:
        from aag.adapters.knowledge.config import load_connection

        settings = load_connection(path, connection_id)
        provider = _provider(settings["provider"], path.parent)
        catalog = _catalog(settings["catalog"], path.parent)
    except GovernanceError:
        raise
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise GovernanceError("knowledge_unavailable", "Configured adapter unavailable") from exc
    return Connection(settings["destination_id"], settings["limits"], provider, catalog)


def _load_context(workspace: Path, capability: str | None = None) -> OperationContext:
    project, digest = load_project(workspace)
    policy = load_default_policy()
    # Keep the exact local policy snapshot of v2 proposals predating external effects.
    if capability != KNOWLEDGE_CAPABILITY:
        policy = replace(policy,
                         allowed_effects=tuple(e for e in policy.allowed_effects if e != KNOWLEDGE_EFFECT),
                         required_controls={k: v for k, v in policy.required_controls.items() if k != KNOWLEDGE_EFFECT},
                         approval_effects=tuple(e for e in policy.approval_effects if e != KNOWLEDGE_EFFECT))
    return OperationContext(PROJECT_FILE, digest, policy,
                            partial(check_parameters, project, digest))


class GovernanceService:
    """Coordinate trusted local adapters; model-supplied approvals are never accepted.

    ``approve`` and ``resolve`` are operator APIs, deliberately absent from MCP.
    The local operator and the installation are trusted. A user/agent with full
    shell access to this same account is not isolated by this Python object.
    """

    def __init__(self, workspace: Path, runtime_dir: Path | None = None,
                 config_file: Path | None = None, *, _paths: RuntimePaths | None = None):
        self.workspace = workspace_root(Path(workspace))
        if _paths is not None and self.workspace != workspace:
            raise GovernanceError("project_redirected", "Workspace binding changed")
        self.paths = _paths or resolve_paths(runtime_dir, config_file)
        _check_runtime(self.workspace, self.paths)
        self.paths.ensure()
        self.store = RunStore(_database(self.workspace, self.paths), workspace=self.workspace)
        self.workspace_lock = WorkspaceLock(self.store.database.with_suffix(".sqlite3.lock"))

        observe = partial(observe_manifest, self.workspace)
        self._consultations = Consultations(
            partial(_connection, self.workspace, self.paths.config_file), self.store.get,
        )
        host = local.capabilities()
        query_host = replace(host, capabilities=(KNOWLEDGE_CAPABILITY,), controls=KNOWLEDGE_CONTROLS)
        self._operations = Operations(
            store=self.store, lock=self.workspace_lock, workspace=self.workspace,
            temporary=self.paths.temporary, executor=local, host=host,
            query=self._consultations, query_host=query_host,
            context=partial(_load_context, self.workspace), observe=observe,
        )
        self._tasks = BoundedChange(
            operations=self._operations, store=self.store, lock=self.workspace_lock,
            observe=observe, now=observed_at, workflow=partial(load_workflow, "bounded-change"),
        )
        namespace = {"workspace_id": self.store.database.parent.name, "database": str(self.store.database.resolve())}
        # Preserve existing v3 reviews on explicit adoption. Fresh stores also
        # distinguish a new checkout if an operator archives the old database.
        if self.store.legacy_version != 3:
            namespace["directory"] = self.store.workspace_identity
        self._plans = Plans(
            store=self.store, operations=self._operations, task_status=self._tasks.status,
            namespace=canonical_digest(namespace),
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

    def prepare_consultation(self, payload: dict) -> dict:
        request = self._consultations.compile(payload)
        return self._consultations.report(self.prepare(request.to_dict()))

    def consultation_status(self, run_id: str) -> dict:
        self._consultations.require_run(run_id)
        return self._consultations.report(self.status(run_id))

    def execute_consultation(self, run_id: str) -> dict:
        self._consultations.require_run(run_id)
        return self._consultations.report(self.execute(run_id))

    def reconcile_consultation(self, run_id: str) -> dict:
        self._consultations.require_run(run_id)
        return self._consultations.report(self.reconcile(run_id))

    def verify_consultation_citations(self, run_id: str, proposals: dict) -> dict:
        return self._consultations.verify(run_id, proposals)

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

    def register_plan(self, plan: dict) -> dict:
        return self._plans.register(plan)

    def record_plan(self, record: dict) -> dict:
        return self._plans.record(record)

    def plan_status(self, plan_id: str, plan_revision: int | None = None, task_id: str | None = None,
                    record_id: str | None = None, export: str | None = None) -> dict:
        return self._plans.status(plan_id, plan_revision, task_id, record_id, export)


class Ecosystem:
    """Resolve one explicit local destination per call, never an active project."""

    def __init__(self, ecosystem_id: str, runtime_dir: Path | None = None,
                 config_file: Path | None = None):
        self.ecosystem_id = ecosystem_id
        self.registry = Registry(ecosystem_id, runtime_dir, config_file)
        self._services: dict[str, GovernanceService] = {}

    def _reference(self, alias: str) -> str:
        database = _database(self.registry.roots[alias], self.registry.paths)
        digest = canonical_digest({"ecosystem_id": self.ecosystem_id, "alias": alias,
                                   "directory": self.registry.identities[alias],
                                   "workspace_id": database.parent.name, "database": str(database)})
        return f"{alias}@{digest}"

    def resolve(self, project_ref: str) -> Path:
        if not isinstance(project_ref, str) or len(project_ref) > 129:
            raise GovernanceError("invalid_project_ref", "Supply a qualified project reference")
        alias, _, _ = project_ref.partition("@")
        root = self.registry.roots.get(alias)
        if root is None or self._reference(alias) != project_ref:
            raise GovernanceError("invalid_project_ref", "Unknown or stale reference; inspect projects")
        self.registry.check()
        self.registry.check_project(alias, _database(root, self.registry.paths))
        return root

    def projects(self) -> dict:
        self.registry.check()
        projects = []
        for alias in sorted(self.registry.roots):
            ref = self._reference(alias)
            item = {"alias": alias, "project_ref": ref, "project_id": None,
                    "available": False, "initialized": False}
            try:
                root = self.registry.roots[alias]
                self.registry.check_project(alias, _database(root, self.registry.paths))
                item.update(available=True, initialized=True, project_id=_registered_project(root))
            except GovernanceError as exc:
                item.update(available=exc.code == "project_not_initialized", reason={"code": exc.code})
            projects.append(item)
        return {"ecosystem_id": self.ecosystem_id, "projects": projects}

    def service(self, project_ref: str) -> GovernanceService:
        root = self.resolve(project_ref)
        if project_ref not in self._services:
            # Concurrent first use may construct two equivalent facades. SQLite serializes
            # opening the same store. Never hold an ecosystem lock across project I/O.
            try:
                instance = GovernanceService(root, _paths=self.registry.paths)
            except OSError as exc:
                raise GovernanceError("workspace_unavailable", "Cannot open project state") from exc
            self._services.setdefault(project_ref, instance)
        return self._services[project_ref]

    def envelope(self, project_ref: str, result: dict) -> dict:
        return {"ecosystem_id": self.ecosystem_id, "project_ref": project_ref, "result": result}

    def plan_status(self, plan: dict) -> dict:
        def initialized(project_ref: str) -> GovernanceService:
            service = self.service(project_ref)
            _registered_project(service.workspace)
            return service

        return ecosystem_plan_status(self.ecosystem_id, plan, initialized)

    def render(self, target: str, output: Path, host_version: str, skills: list[str] | None = None) -> dict:
        self.registry.check()
        output = output.expanduser().absolute()
        self.registry.require_external(output)
        paths = self.registry.paths
        selection = _selected_skills(paths, output, skills) if skills else nullcontext()
        with selection as selected:
            return ecosystem_bundle(
                self.ecosystem_id, target, output, host_version=host_version, config_file=paths.config_file,
                runtime_dir=paths.state.parent if paths.source in {"environment", "argument"} else None,
                external=selected,
            )
