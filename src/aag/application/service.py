"""Manual composition of the local runtime and its CLI/MCP compatibility facade."""

from __future__ import annotations

import hashlib
import os
import re
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from functools import partial, wraps
from inspect import signature
from pathlib import Path

from aag.adapters.evidence.filesystem import workspace_root
from aag.adapters.evidence.manifest import observe_manifest, observed_at
from aag.adapters.execution import local
from aag.adapters.hosts import TARGETS as HOST_TARGETS
from aag.adapters.storage.coordination import Coordination
from aag.adapters.storage.ecosystems import Registry, direct_entry
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import (
    RuntimePaths,
    config_location,
    directory_id,
    portable_path,
    read_settings,
    resolve_paths,
    runtime_paths,
)
from aag.adapters.storage.sqlite import RunStore, inspect_activity, inspect_database
from aag.application import views
from aag.application.consultations import (
    Connection,
    Consultations,
    KnowledgeProvider,
    SourceCatalog,
)
from aag.application.documents import Documents
from aag.application.operations import OperationContext, Operations
from aag.application.plans import Plans
from aag.application.project import PROJECT_FILE, check_parameters, initialize, load_project
from aag.application.tasks import BoundedChange
from aag.application.work_items import WorkItems
from aag.application.work_items import capabilities as item_capabilities
from aag.contracts.capabilities import effective_groups, groups, tool_names
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_CONTROLS, KNOWLEDGE_EFFECT
from aag.domain.models import HostCapabilities
from aag.domain.plans import check_page
from aag.domain.risk import assess_risk
from aag.domain.serialization import canonical_digest
from aag.domain.work import RECOVERY_METHODS, require
from aag.domain.work_items import ITEM_CAPABILITIES, WRITES, WorkItemProvider
from aag.packs import load_default_policy, load_workflow, skill_guidance, window_guidance

__all__ = ["Ecosystem", "GovernanceService", "HOST_TARGETS", "bind_legacy_state", "doctor",
           "initialize_project", "render_bundle", "workspace_root", "skill_library",
           "import_seeds", "import_skill", "curate_skill", "verify_skill_bundle",
           "operator_settings", "observation_sink", "manage_installation", "diagnostics", "inspect_task",
           "review_tests", "inconclusive_review", "audit_skills", "skill_guidance", "window_guidance", "onboard"]


def _database(workspace: Path, paths: RuntimePaths) -> Path:
    workspace_id = hashlib.sha256(str(workspace).encode("utf-8")).hexdigest()
    return paths.state / "workspaces" / workspace_id / "runs.sqlite3"


def _check_runtime(workspace: Path, paths: RuntimePaths) -> None:
    for path in (paths.state, paths.cache, paths.temporary, paths.logs):
        if portable_path(path.resolve()).is_relative_to(portable_path(workspace)):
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


def doctor(runtime_dir: Path | None, config_file: Path | None, *, probe: bool,
           workspace: Path | None = None, ecosystem: Ecosystem | None = None,
           host: str | None = None, host_version: str = "unknown", bundle: Path | None = None,
           executable: Path | None = None, skills: list[str] | None = None, mcp: bool = False) -> dict:
    from aag.adapters.storage.preflight import inspect_context

    projects = {}
    if ecosystem:
        registry = ecosystem.registry
        registry.check()
        paths, settings = registry.paths, registry.settings
        for alias, root in registry.roots.items():
            database = _database(root, paths)
            projects[alias] = (root, partial(registry.check_project, alias, database))
    else:
        paths = resolve_paths(runtime_dir, config_file)
        if workspace is not None:
            root = workspace_root(workspace)
            _check_runtime(root, paths)
            projects["workspace"] = (root, partial(inspect_database, _database(root, paths), root))
        settings = operator_settings(paths, root if projects else None)

    def verify():
        options = dict(host_version=host_version, executable=executable, skills=skills, verify=True)
        if ecosystem:
            result = ecosystem.render(host, bundle, **options)
        else:
            result = render_bundle(workspace, host, bundle, runtime_dir=runtime_dir,
                                   config_file=config_file, **options)
        return {"target": host, "status": result["status"]}

    def selection():
        with skill_library(None, paths=paths).selection(skills, snapshot=True) as selected:
            return {"verified": len(selected)}

    if (bundle and (not host or not (ecosystem or workspace))) or (executable and not bundle):
        raise GovernanceError("invalid_bundle_selection", "Verify an explicit host, bundle and project context")
    return inspect_context(paths, settings, projects, ecosystem=bool(ecosystem), probe=probe, mcp=mcp,
                           host=host, host_version=host_version, load_project=load_project,
                           parameters=check_parameters, verify=verify if bundle else None,
                           selected=selection if skills and not bundle else None)


def observation_sink(runtime_dir, config_file, workspace, ecosystem_id):
    try:
        from aag.adapters.storage.observability import writer

        config = config_location(config_file, os.environ)
        if not config.is_file():
            return None
        settings = read_settings(config)
        if not settings.get("observability", {}).get("enabled"):
            return None
        if ecosystem_id is not None:
            registry = Registry(ecosystem_id, runtime_dir, config_file)
            return writer(registry.paths.logs, registry.settings)
        root = workspace_root(workspace or Path.cwd())
        paths = runtime_paths(runtime_dir, config.resolve(), settings.get("runtime_dir"), os.environ)
        _check_runtime(root, paths)
        _require_operator_file(paths, root)
        return writer(paths.logs, settings)
    except Exception:
        return None


def diagnostics(runtime_dir, config_file, workspace, ecosystem, output):
    from aag.adapters.storage.observability import support

    paths = ecosystem.registry.paths if ecosystem else resolve_paths(runtime_dir, config_file)
    if workspace is not None:
        _check_runtime(workspace_root(workspace), paths)
    report = None if output is None else doctor(
        runtime_dir, config_file, probe=False, workspace=workspace, ecosystem=ecosystem,
    )
    return support(paths.logs, report, output)


def review_tests(base: dict, candidate: dict) -> dict:
    from aag.adapters.evidence.review import compare_tests

    return compare_tests(base, candidate)


def inconclusive_review(reason: str) -> dict:
    return validate("test_integrity", {
        "schema_version": "1", "status": "inconclusive", "authority": "guidance_only",
        "base_digest": None, "candidate_digest": None, "findings": [], "gaps": [reason],
        "risk": assess_risk(scope=[], uncertain=True),
        "limitations": ["Provide two complete, bounded test_snapshot v1 documents."],
    })


def inspect_task(service, task_id, revision):
    from aag.adapters.evidence.inspection import preview
    from aag.adapters.evidence.review import proposal_review

    with service.workspace_lock:
        task = service.task_status(task_id, revision)
        preimages = {}
        result = preview(service.workspace, task, _registered_project(service.workspace), preimages=preimages)
        review = proposal_review(service.workspace, service.store, task, preimages=preimages)
        return {**result, "readiness": task["readiness"], "test_integrity": review, "risk": review["risk"],
                "reuse": views.verification_reuse(task)}


def manage_installation(**options) -> dict:
    from aag.adapters import installation

    return installation.manage(**options)


def operator_settings(paths: RuntimePaths, workspace: Path | None = None) -> dict:
    settings = read_settings(paths.config_file) if paths.config_selected else {}
    if workspace is not None and {"mcp", "observability", "parallel", "modules", "review_confirmations"} & settings.keys():
        _require_operator_file(paths, workspace)
    return settings


def _require_operator_file(paths, workspace):
    if portable_path(paths.config_file.resolve()).is_relative_to(portable_path(workspace)):
        raise GovernanceError("invalid_local_config", "Use operator settings outside the workspace")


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


def verify_skill_bundle(library, bundle: Path, skills: list[str], host: str | None = None) -> dict:
    from aag.adapters.hosts.projections import verify_external
    from aag.adapters.skills.storage import read_document

    with library.selection(skills) as selected:
        return verify_external(bundle.expanduser().absolute(), selected, read_document, host)


def audit_skills(workspace: Path | None, runtime_dir: Path | None, config_file: Path | None, *,
                 host: str | None = None, destination: Path | None = None, base: str | None = None,
                 no_catalog: bool = False, ecosystem: Ecosystem | None = None) -> dict:
    """Read-only operator inspection, independent of admission for new projections."""
    from aag.adapters.hosts.inventory import ProjectionHistory
    from aag.adapters.hosts.skill_audit import inspect_copies
    from aag.domain.skill_audit import SkillAudit

    selection = (host, destination, base)
    if any(x is not None for x in selection) and not all(selection):
        raise GovernanceError("invalid_skill_audit", "Provide --host, --destination and --base together")
    if ecosystem:
        ecosystem.registry.check()
        paths = ecosystem.registry.paths
        root = None
    else:
        paths = resolve_paths(runtime_dir, config_file)
        root = workspace_root(workspace or Path.cwd()) if workspace or host else None
        if root:
            _check_runtime(root, paths)
    origin = None
    if host:
        history = ProjectionHistory(paths, root, ecosystem.ecosystem_id if ecosystem else None, base)
        origin = history.load(host, destination)
    report = SkillAudit()
    if not no_catalog:
        try:
            report = skill_library(None, paths=paths).audit()
        except ImportError:
            report = SkillAudit(catalog="unavailable")
        except (GovernanceError, OSError) as exc:
            report = SkillAudit(catalog="invalid")
            rule = "unsafe_path" if getattr(exc, "code", "") == "unsafe_skill_storage" else "catalog_integrity"
            report.flag(None, None, "invalid", rule, "No stable local catalog snapshot.",
                        "Check catalog integrity and runtime paths. Retry after concurrent updates.")
    if origin:
        inspect_copies(report, destination, origin)
    return validate("skill_audit", report.result(host, base))


def _selected_skills(paths: RuntimePaths, output: Path, skills: list[str], *, snapshot=False):
    root = paths.state / "skills"
    dest = output.expanduser().resolve()
    if root.is_relative_to(dest) or dest.is_relative_to(root):
        raise GovernanceError("skill_bundle_conflict", "Keep staging separate from library state")
    return skill_library(None, paths=paths).selection(skills, snapshot=snapshot)


def render_bundle(workspace: Path, target: str, output: Path, *, host_version: str,
                  runtime_dir: Path | None, config_file: Path | None,
                  skills: list[str] | None = None, executable: Path | None = None,
                  verify: bool = False, destination: Path | None = None,
                  register: bool = False, base: str | None = None) -> dict:
    from aag.adapters.hosts import project_bundle
    from aag.adapters.hosts.inventory import ProjectionHistory, check_staging

    root = workspace_root(workspace)
    paths = resolve_paths(runtime_dir, config_file)
    _check_runtime(root, paths)
    check_staging(paths, output)
    history = ProjectionHistory(paths, root, None, base, register) if register or base is not None else None
    settings = operator_settings(paths, root)
    selection = nullcontext()
    if skills:
        selection = _selected_skills(paths, output, skills, snapshot=(verify or destination is not None) and not register)
    with selection as selected:
        return project_bundle(root, target, output, host_version=host_version, external=selected,
                              executable=executable, verify=verify, destination=destination, history=history,
                              tools=tool_names(settings=settings), **paths.launch_options())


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
    if portable_path(path.resolve()).is_relative_to(portable_path(workspace)):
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


def _work_item_provider(workspace: Path, paths: RuntimePaths) -> WorkItemProvider:
    from aag.adapters.storage.paths import private_path

    path = private_path(paths.config_file.with_name("work-items.toml"))
    require(not path.is_relative_to(workspace) and path.is_file(), "work_items_unavailable",
            "Configure a conexão privada fora do projeto")
    try:
        from aag.adapters.jira import load_provider

        return load_provider(path)
    except (ImportError, OSError, ValueError):
        raise GovernanceError("work_items_unavailable", "Confira a configuração privada") from None


def work_item_capabilities(workspace: Path, paths: RuntimePaths, mode: str) -> dict:
    try:
        policy = _work_item_provider(workspace, paths).policy if mode != "off" else None
    except GovernanceError:
        policy = None
    return item_capabilities(mode, policy)


def _load_context(workspace: Path, capability: str | None = None) -> OperationContext:
    project, digest = load_project(workspace)
    policy = load_default_policy()
    # Keep the exact local policy snapshot of v2 proposals predating external effects.
    if capability != KNOWLEDGE_CAPABILITY and capability not in WRITES:
        policy = replace(policy,
                         allowed_effects=tuple(e for e in policy.allowed_effects if e != KNOWLEDGE_EFFECT),
                         required_controls={k: v for k, v in policy.required_controls.items() if k != KNOWLEDGE_EFFECT},
                         approval_effects=tuple(e for e in policy.approval_effects if e != KNOWLEDGE_EFFECT))
    return OperationContext(PROJECT_FILE, digest, policy,
                            partial(check_parameters, project, digest))


def cancellable_read(stop, operation, *args, **kwargs):
    """Bind a single read to its caller without changing shared services or writer paths."""
    from aag.adapters import worktrees

    token = worktrees.read_stop.set(stop)
    try:
        worktrees.check_read()
        return operation(*args, **kwargs)
    finally:
        worktrees.read_stop.reset(token)


def parallel_runtime(window="default", runtime_dir=None, config_file=None, *,
                     ecosystem=None, workspace=None, preview=None, inspection_roots=()):
    """Compose removable local capabilities only when explicitly selected."""
    from aag.adapters import discovery, worktrees
    from aag.adapters.storage.sqlite import workspace_evidence_scope
    from aag.application import portability
    from aag.application.parallel import Parallel
    from aag.application.windows import Windows

    require(isinstance(window, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", window),
            "invalid_window", "Choose an explicit portable window identifier")
    registry = ecosystem.registry if ecosystem else None
    if preview:
        paths, settings = preview
    else:
        paths = registry.paths if registry else resolve_paths(runtime_dir, config_file)
        settings = registry.settings if registry else operator_settings(paths, workspace)
    namespace = canonical_digest({"config": str(paths.config_file),
                                  "ecosystem": ecosystem.ecosystem_id if ecosystem else None})
    index = Coordination(paths.state, namespace, window)

    def check_config():
        if registry:
            registry.check()
        if preview:
            return
        require(operator_settings(paths) == settings, "ecosystem_changed", "Restart after TOML changes")

    def check(path):
        _check_runtime(path, paths)
        _require_operator_file(paths, path)
        direct_entry(path)
        for folder in (paths.state, paths.temporary, paths.logs, paths.cache):
            require(not portable_path(path).is_relative_to(portable_path(folder)),
                    "workspace_inside_runtime", "Separate state and checkouts")
        database = _database(path, paths)
        for candidate in (database.parent, database, database.with_suffix(".sqlite3.lock")):
            direct_entry(candidate)

    def identity(path):
        info = path.stat()
        value = directory_id(info)
        require(value, "workspace_identity_unavailable", "Use a direct local directory")
        return f"{value}:{getattr(info, 'st_birthtime_ns', '')}"

    def check_binding(path, expected):
        database = _database(path, paths)
        require(identity(path) == expected["directory"]
                and _registered_project(path) == expected["project_id"] and database.is_file(),
                "project_binding_changed", "Restore the original project and database")
        require(workspace_evidence_scope(database, path) == expected["database"],
                "database_changed", "Restore the original physical database")

    def open_project(path, expected=None):
        require(not preview, "preview_only", "Preview cannot open a project")
        check(path)
        if expected and "candidate" in expected and "checkout" not in expected:
            # An interrupted adoption must never silently create a replacement store.
            database = _database(path, paths)
            require(inspect_database(database, path) == 4, "database_changed",
                    "Restore the original workspace database")
            if "database" in expected:
                require(workspace_evidence_scope(database, path) == expected["database"],
                        "database_changed", "Restore the original physical database")
        elif expected:
            check_binding(path, expected)
            inspect_database(_database(path, paths), path)
        service = GovernanceService(path, _paths=paths)
        if expected and "database" in expected:
            require(service.store.evidence_scope() == expected["database"],
                    "database_changed", "Restore the original physical database")
        return service

    parallel_settings = dict(settings.get("parallel", {}))
    if inspection_roots:
        parallel_settings["allowed"] = [*parallel_settings.get("allowed", []), *inspection_roots]
    windows = Windows(index, discovery, settings=parallel_settings,
                      registered=registry.roots if registry else {}, check=check,
                      identity=identity, check_binding=check_binding,
                      open_project=open_project, initialize=initialize,
                      load_project=load_project, check_config=check_config, validate_tree=worktrees.validate_checkout,
                      check_read=worktrees.check_read, anchor=workspace_root(workspace) if workspace else None,
                      check_registered=(lambda alias, path: registry.check_project(
                          alias, _database(path, paths))) if registry else None)

    def prerequisites(projects):
        from aag.adapters.storage.preflight import parallel_readiness

        probe = parallel_readiness(paths, settings, projects)
        configured = probe["worktree_dir"] != "missing"
        enabled = groups(settings)
        return {
            "mcp": {name: name in enabled for name in ("parallel", "operations", "tasks")},
            "worktree_dir": probe["worktree_dir"],
            "write_access": probe["worktree_check"]["write_access"] if configured else "not_verified",
            "git_available": probe["git_available"],
        }

    def activity(path, tree):
        state = inspect_activity(_database(path, paths), path)
        check_binding(path, tree)
        return state

    return Parallel(windows, worktrees, portability, prerequisites, activity)


def _agent_binding(workspace, paths):
    return canonical_digest({"config": str(paths.config_file), "workspace": str(workspace),
                             "identity": directory_id(workspace.stat())})


def _agent_writer(workspace, paths, service=None):
    """Take the workspace lock inside the common file lock, only for native changes."""
    require(service is None or (service.workspace == workspace and service.paths == paths),
            "project_binding_changed", "Use the writer bound to the selected checkout")
    expected = _agent_binding(workspace, paths)

    @contextmanager
    def writer(parents):
        from aag.adapters.worktrees import publication_checkout

        root, physical = publication_checkout(workspace)
        lock = (service.workspace_lock if service and root == workspace else
                WorkspaceLock(_database(root, paths).with_suffix(".sqlite3.lock")))

        def authorize():
            require(_agent_binding(workspace, paths) == expected
                    and publication_checkout(workspace) == (root, physical)
                    and all(publication_checkout(parent, fallback=workspace) == (root, physical)
                            for parent in parents),
                    "project_binding_changed", "Restore the selected checkout")
            if service:
                require(not service.work_guard or root == workspace, "work_context_required",
                        "Use the context for the exact destination")
                service.authorize_write("module_profiles", {"physical": physical})
            else:
                options = {"physical": physical} if physical else {}
                Coordination(paths.state).require_unmanaged(workspace, **options)

        with lock:
            authorize()
            yield authorize

    return writer


def module_library(workspace, paths, scope=None, *, files=None, settings=None, service=None, ecosystem=None):
    from aag.adapters.hosts.agents import agent_profile, agent_server
    from aag.adapters.storage.modules import Library, installed
    from aag.adapters.storage.onboarding import OnboardingFiles
    from aag.adapters.storage.paths import private_path
    from aag.application.modules import Modules
    from aag.packs.modules import OFFICIAL

    _check_runtime(workspace, paths)
    private_path(paths.state / "modules")
    config = str(paths.config_file)
    personal = canonical_digest({"config": config, "scope": "user"})
    local = _agent_binding(workspace, paths)
    targets = {k: paths.state / "modules" / (v + ".json")
               for k, v in (("project", local), ("user", personal))}
    onboarding = files is not None
    if files is None:
        files = OnboardingFiles(paths.state, local if scope != "user" else personal, project=workspace,
                                agent_binding=local, agent_writer=_agent_writer(workspace, paths, service))
    if settings is None:
        settings = operator_settings(paths, workspace)

    def refresh():
        require(onboarding or operator_settings(paths, workspace) == settings, "module_settings_changed",
                "Reopen after operator settings change")

    return Modules(workspace=workspace, files=files, scope=scope, paths=targets,
                   agent_server=partial(agent_server, files),
                   official=OFFICIAL, installed=installed, acquire=Library, project=agent_profile,
                   capabilities=set(groups(settings)) if ecosystem is None else effective_groups(ecosystem, settings),
                   capability_scope="configured_only" if ecosystem is None else "server",
                   allowed=settings.get("modules", {}).get("allowed"),
                   preview_work_items=lambda mode: work_item_capabilities(workspace, paths, mode),
                   refresh=refresh)


def onboard(options, *, probe=None, service=None):
    """Compose the local operator flow. No administrative entry is exposed by MCP."""
    from aag.adapters import onboarding as environment
    from aag.adapters.hosts.mcp_config import prepare_mcp_undo, restore_mcp
    from aag.adapters.hosts.onboarding import project_host
    from aag.adapters.storage.onboarding import OnboardingFiles, checked
    from aag.adapters.storage.preflight import parallel_readiness
    from aag.application.onboarding import Onboarding
    from aag.application.project import parse_project, project_template

    anchor = checked(options["anchor"]).resolve(strict=True)
    options = dict(options, anchor=anchor)
    paths, raw, settings = environment.observe(options, anchor)
    binding = canonical_digest({k: str(options.get(k)) for k in
                                ("anchor", "ecosystem", "host", "scope", "window", "profile")}
                               | {"config": str(paths.config_file)})
    files = OnboardingFiles(paths.state, binding, mcp_restore=restore_mcp,
                            mcp_undo=partial(prepare_mcp_undo, toml=options["host"] == "codex"),
                            project=anchor if options["scope"] == "project" else None,
                            agent_binding=_agent_binding(anchor, paths),
                            agent_writer=_agent_writer(anchor, paths, service),
                            onboard={k: options[k] for k in ("host", "profile", "scope", "window", "ecosystem")
                                     if options.get(k)},
                            private_dirs=(paths.cache, paths.logs, paths.temporary))
    runtime = paths.launch_options()["runtime_dir"]

    def windows(preview, inspections):
        eco = Ecosystem(options["ecosystem"], runtime, paths.config_file) if options.get("ecosystem") else None
        if eco:
            require(anchor in eco.registry.roots.values(), "window_mismatch", "Select a registered anchor")
        return parallel_runtime(options["window"], runtime, paths.config_file, ecosystem=eco, workspace=anchor,
                                preview=(paths, settings) if preview else None,
                                inspection_roots=inspections).windows

    def selection(selectors, snapshot):
        if not selectors:
            return nullcontext()
        return skill_library(None, paths=paths).selection(selectors, snapshot=snapshot)

    modules = None
    if (options.get("module_profile") or options.get("module") or options.get("jira_mode")
            or options.get("jira_agent") or options["action"] == "rollback"):
        modules = module_library(anchor, paths, options["scope"], files=files, settings=settings,
                                 ecosystem=bool(options.get("ecosystem")))
    def configured_checks():
        manifest = files.read(anchor / PROJECT_FILE)
        return parse_project(manifest)[0]["checks"] if manifest is not None else {}

    return Onboarding(options, modules=modules, files=files, paths=paths, windows=windows, selection=selection,
                      configured_checks=configured_checks,
                      inspect=partial(environment.inspect_environment, options, paths, raw),
                      readiness=partial(parallel_readiness, paths, settings),
                      project=project_host, inventory=environment.inventory_file, template=project_template,
                      probe=probe, raw=raw, settings=settings).run()


def _writer(method):
    """Guard direct run/task entry too. Nested effects use the same reentrant lock."""
    parameters = signature(method)

    @wraps(method)
    def checked(self, *args, **kwargs):
        if self.work_guard is None and method.__name__ in {"record_plan", "register_plan"}:
            # Legacy optimistic appends can race deliberately. Preserve expected_version.
            Coordination(self.paths.state).require_unmanaged(self.workspace)
            return method(self, *args, **kwargs)
        with self.workspace_lock:
            self.authorize_write(method.__name__, parameters.bind(self, *args, **kwargs).arguments)
            return method(self, *args, **kwargs)
    return checked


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
        self.work_guard = None
        self.delegation_route = None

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
            reservation=self._task_reservation,
        )
        namespace = {"workspace_id": self.store.database.parent.name, "database": str(self.store.database.resolve())}
        # Preserve existing v3 reviews on explicit adoption. Fresh stores also
        # distinguish a new checkout if an operator archives the old database.
        if self.store.legacy_version != 3:
            namespace["directory"] = self.store.workspace_identity
        self.documents = Documents(
            store=self.store.document_store(),
            lock=self.workspace_lock, observe=observe, now=observed_at,
            protected=lambda: load_default_policy().protected_paths,
        )
        self._plans = Plans(
            store=self.store, operations=self._operations, task_status=self._tasks.status,
            task_risk=self.task_risk, task_reuse=views.verification_reuse,
            document_current=self.documents.reference_current,
            namespace=canonical_digest(namespace), confirmations=self.review_confirmations,
            checkout=self.checkout_reference, validate_submission=self._validate_submission,
        )

    def _task_reservation(self, task_id, proposal_revision):
        """Observe the same routing and claim checks as approval without making a decision."""
        try:
            self.authorize_write("approve_task", {"task_id": task_id, "proposal_revision": proposal_revision})
        except GovernanceError as exc:
            if exc.code == "reservation_expired":
                return "expired"
            if exc.code in {"work_context_required", "worktree_required", "reservation_stale",
                            "writer_required", "reservation_scope_unknown", "reservation_task_mismatch"}:
                return "unavailable"
            return "unknown"
        except OSError:
            return "unknown"
        return "verified" if self.work_guard else "not_required"

    def authorize_write(self, method, inputs):
        """Recheck routing and lease under the target workspace lock."""
        if self.work_guard is None:
            pending = Coordination(self.paths.state).require_unmanaged(
                self.workspace, recovery=method in RECOVERY_METHODS,
                physical=inputs.get("physical") if method == "module_profiles" else None)
            if pending:
                from aag.adapters import worktrees

                worktrees.validate_checkout(pending["candidate"])
                require(self.store.evidence_scope() == pending["database"]
                        and _registered_project(self.workspace) == pending["project_id"],
                        "project_binding_changed", "Restore the original project and database")
        else:
            self.work_guard(method, inputs)

    @property
    def host(self) -> HostCapabilities:
        return self._operations.host

    @host.setter
    def host(self, value: HostCapabilities) -> None:
        self._operations.host = value

    def evaluate_request(self, payload: dict) -> dict:
        return self._operations.evaluate_request(payload)

    def request_risk(self, payload: dict) -> dict:
        evaluated = self.evaluate_request(payload)
        decision = evaluated["decision"]
        request = evaluated["request"]
        risk = assess_risk(scope=request["targets"], effect=request["effect"],
                           controls_available=decision["status"] != "deny")
        return {"decision": decision, "risk": validate("engineering_risk", risk),
                "request_digest": evaluated["request_digest"], "diagnostic_only": True}

    def task_risk(self, report: dict) -> dict:
        from aag.adapters.evidence.review import proposal_review

        return proposal_review(self.workspace, self.store, report)["risk"]

    @_writer
    def prepare(self, request: dict) -> dict:
        return self._operations.prepare(request)

    def status(self, run_id: str, view: str = "full") -> dict:
        require(self.store.get(run_id)["request"]["capability"] not in ITEM_CAPABILITIES,
                "work_item_route_required", "Use work-item status")
        if views.compact(view):
            return views.run_summary(self.store.get(run_id))
        return self._operations.status(run_id)

    def review_confirmations(self):
        settings = operator_settings(self.paths, self.workspace)
        if settings.get("review_confirmations"):
            from aag.adapters.storage.paths import private_path
            private_path(self.paths.config_file)
        return settings.get("review_confirmations", {})

    def pending(self, limit: int = 10) -> dict:
        check_page(limit)
        items = self.store.pending(limit + 1, confirmations=self.review_confirmations)
        return validate("pending", {
            "schema_version": "1", "validity": "historical",
            "items": items[:limit], "has_more": len(items) > limit,
        })

    @_writer
    def approve(self, run_id: str, expected_digest: str) -> dict:
        row = self.store.get(run_id)
        if row["request"]["capability"] in WRITES:
            items = WorkItems(self._operations, self._item_connection)
            return replace(self._operations, items=items).approve(run_id, expected_digest)
        return self._operations.approve(run_id, expected_digest)

    def _item_mode(self) -> str:
        from aag.application.modules import work_item_mode

        return work_item_mode(self.modules().read())

    def _item_connection(self) -> tuple[str, WorkItemProvider]:
        mode = self._item_mode()
        require(mode != "off", "work_items_disabled", "Habilite o módulo no projeto")
        return mode, _work_item_provider(self.workspace, self.paths)

    @_writer
    def recover_work_item_read(self, run_id: str) -> dict:
        self.workspace_lock.require_outermost()
        return WorkItems(self._operations, self._item_connection).recover_read(run_id)

    @_writer
    def refuse_work_item(self, run_id: str, expected_digest: str) -> dict:
        items = WorkItems(self._operations, self._item_connection)
        return replace(self._operations, items=items).refuse_work_item(run_id, expected_digest)

    @_writer
    def work_items(self, request: dict) -> dict:
        if request == {"schema_version": "1", "action": "capabilities"}:
            return {"schema_version": "1", **work_item_capabilities(
                self.workspace, self.paths, self._item_mode())}
        items = WorkItems(self._operations, self._item_connection)
        return items.dispatch(request)

    @_writer
    def execute(self, run_id: str) -> dict:
        return self._operations.execute(run_id)

    @_writer
    def reconcile(self, run_id: str) -> dict:
        return self._operations.reconcile(run_id)

    @_writer
    def resolve(self, run_id: str, expected_digest: str, outcome: str, note: str) -> dict:
        return self._operations.resolve(run_id, expected_digest, outcome, note)

    def prepare_consultation(self, payload: dict) -> dict:
        request = self._consultations.compile(payload)
        return self._consultations.report(self.prepare(request.to_dict()))

    def consultation_status(self, run_id: str, view: str = "full") -> dict:
        self._consultations.require_run(run_id)
        if views.compact(view):
            return views.consultation_summary(self._consultations.report(self.store.get(run_id)))
        return self._consultations.report(self.status(run_id))

    def execute_consultation(self, run_id: str) -> dict:
        self._consultations.require_run(run_id)
        return self._consultations.report(self.execute(run_id))

    def reconcile_consultation(self, run_id: str) -> dict:
        self._consultations.require_run(run_id)
        return self._consultations.report(self.reconcile(run_id))

    def verify_consultation_citations(self, run_id: str, proposals: dict) -> dict:
        return self._consultations.verify(run_id, proposals)

    @_writer
    def prepare_task(self, payload: dict) -> dict:
        return self._tasks.prepare(payload)

    @_writer
    def approve_task(self, task_id: str, proposal_revision: int, expected_digest: str) -> dict:
        return self._tasks.approve(task_id, proposal_revision, expected_digest)

    @_writer
    def execute_task(self, task_id: str, proposal_revision: int) -> dict:
        return self._tasks.execute(task_id, proposal_revision)

    def task_status(self, task_id: str, proposal_revision: int, view: str = "full") -> dict:
        compact = views.compact(view)
        report = self._tasks.status(task_id, proposal_revision)
        return views.task_summary(report) if compact else report

    @_writer
    def reconcile_task(self, task_id: str, proposal_revision: int) -> dict:
        return self._tasks.reconcile(task_id, proposal_revision)

    @_writer
    def register_plan(self, plan: dict) -> dict:
        return self._plans.register(plan)

    def import_plan(self, plan: dict) -> dict:
        return self._plans.register(plan, imported=True)

    @_writer
    def record_plan(self, record: dict) -> dict:
        return self._plans.record(record)

    def checkout_reference(self):
        from aag.adapters.worktrees import inspect_checkout

        try:
            current = inspect_checkout(self.workspace, include_dirty=False)
        except GovernanceError as exc:
            if exc.code == "not_git_checkout":
                return None
            raise
        return {k: current[k] for k in ("workspace_id", "branch", "head")}

    def _validate_submission(self, context, result):
        record = self.delegation().validate_submission(context, result)
        self.authorize_write("record_plan", {"record": record})
        return record

    def delegation(self):
        from aag.application.delegation import Delegation
        from aag.packs import load_manifest, read_pack_file

        def route():
            if self.work_guard:
                self.work_guard("delegation_read", {})
            return self.delegation_route

        def skill(key):
            paths = {s["id"]: s["path"] for s in load_manifest()["skills"]}
            require(key in paths, "delegation_reference", "Use a canonical skill ID")
            return read_pack_file(paths[key])

        return Delegation(identity=self.store.evidence_scope, route=route, observe=self._plans.delegation_scope,
                          checkout=self.checkout_reference, skill=skill, status=self.plan_status,
                          submit=self._plans.record_result,
                          lock=self.workspace_lock)

    def modules(self, scope=None, *, ecosystem=None, expected_settings=None):
        # Compare and compose from the same snapshot. A later TOML edit cannot
        # add groups to a connection whose tool catalog was already published.
        settings = operator_settings(self.paths, self.workspace)
        require(expected_settings is None or settings == expected_settings, "module_settings_changed",
                "Reconnect with current operator settings")
        return module_library(self.workspace, self.paths, scope, service=self, ecosystem=ecosystem,
                              settings=settings)

    def plan_list(self, query: str = "", limit: int = 10, after: str | None = None) -> dict:
        return self._plans.list_plans(query, limit, after)

    def plan_status(self, plan_id: str, plan_revision: int | None = None, task_id: str | None = None,
                    record_id: str | None = None, export: str | None = None, view: str = "full",
                    handoff: dict | None = None, document_refs: list[dict] | None = None) -> dict:
        return self._plans.status(plan_id, plan_revision, task_id, record_id, export,
                                  view, handoff, document_refs)


class Ecosystem:
    """Resolve one explicit local destination per call, never an active project."""

    def __init__(self, ecosystem_id: str, runtime_dir: Path | None = None,
                 config_file: Path | None = None):
        self.ecosystem_id = ecosystem_id
        self.registry = Registry(ecosystem_id, runtime_dir, config_file)
        self._services: dict[str, GovernanceService] = {}

    def parallel(self, window: str):
        return parallel_runtime(window, ecosystem=self)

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

    def project_resolve(self, workspace: str, *, windows=None) -> dict:
        """Only compare absolute roots. Never probe an arbitrary client-supplied path."""
        if (not isinstance(workspace, str) or not 1 <= len(workspace) <= 4096
                or "\x00" in workspace or not Path(workspace).is_absolute()):
            raise GovernanceError("invalid_project_path", "Supply one absolute registered workspace root")
        if windows is not None:
            for row in self.projects(windows=windows)["projects"]:
                if self.registry.roots[row["alias"]] == Path(workspace):
                    return validate("project_resolution", {
                        "schema_version": "1", "ecosystem_id": self.ecosystem_id, **row})
            raise GovernanceError("project_not_in_window", "Select a project from this window")
        matches = [alias for alias, root in self.registry.roots.items() if root == Path(workspace)]
        if len(matches) != 1:
            raise GovernanceError("unknown_project", "Select one registered root or inspect projects")
        alias = matches[0]
        ref = self._reference(alias)
        root = self.resolve(ref)
        project_id = _registered_project(root)
        return validate("project_resolution", {
            "schema_version": "1", "ecosystem_id": self.ecosystem_id, "alias": alias,
            "project_ref": ref, "project_id": project_id, "available": True, "initialized": True,
        })

    def projects(self, *, windows=None) -> dict:
        if windows is not None:
            rows = windows.inventory(windows.selected())["projects"]
            return {"ecosystem_id": self.ecosystem_id, "projects": [
                {**{k: row[k] for k in ("alias", "project_ref", "project_id")},
                 "available": True, "initialized": True} for row in rows]}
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

    def plan_status(self, plan: dict, *, windows=None) -> dict:
        from aag.application.ecosystem_plans import ecosystem_plan_status

        if windows is not None:
            current = windows.selected()
            aliases = {p["alias"]: ref for ref, p in current["projects"].items()}
            routes = {}

            def authorize(refs):
                for ref in refs:
                    alias = ref.partition("@")[0]
                    target = aliases.get(alias)
                    require(target and alias in self.registry.roots
                            and ref in (target, self._reference(alias)),
                            "project_not_in_window", "Select a project from this window")
                    try:
                        windows.project(current, target)
                    except (GovernanceError, OSError):
                        raise GovernanceError("project_not_in_window", "Select an available project") from None
                    routes[ref] = target
                windows.confirm(current)

            def local(ref):
                windows.confirm(current)
                return windows.local(current, routes[ref])

            return ecosystem_plan_status(self.ecosystem_id, plan, local, authorize=authorize)

        def initialized(project_ref: str) -> GovernanceService:
            service = self.service(project_ref)
            _registered_project(service.workspace)
            return service

        return ecosystem_plan_status(self.ecosystem_id, plan, initialized)

    def render(self, target: str, output: Path, host_version: str, skills: list[str] | None = None,
               executable: Path | None = None, verify: bool = False,
               destination: Path | None = None, register: bool = False, base: str | None = None) -> dict:
        from aag.adapters.hosts import ecosystem_bundle
        from aag.adapters.hosts.inventory import ProjectionHistory, check_staging

        self.registry.check()
        output = output.expanduser().absolute()
        self.registry.require_external(output)
        paths = self.registry.paths
        check_staging(paths, output)
        history = ProjectionHistory(paths, None, self.ecosystem_id, base, register) if register or base is not None else None
        snapshot = (verify or destination is not None) and not register
        selection = _selected_skills(paths, output, skills, snapshot=snapshot) if skills else nullcontext()
        with selection as selected:
            return ecosystem_bundle(
                self.ecosystem_id, target, output, host_version=host_version, **paths.launch_options(),
                external=selected, executable=executable, verify=verify, destination=destination, history=history,
                tools=tool_names(True, self.registry.settings),
            )


def repositories(root, start, size):
    from aag.adapters.lab.fixtures import repositories as create

    return create(root, start, size)


def lab_inputs():
    from aag.domain import lab
    from aag.domain.lab_evidence import review_evidence
    from aag.packs.lab import corpus

    return lab, corpus(), review_evidence


def lab_transport(*args):
    from aag.adapters.lab.transport import connect

    return connect(*args)


def lab_git(directory, *args):
    from aag.adapters.lab.fixtures import git

    return git(directory, *args)


def lab_provider(provider, root, *, private_profile=None):
    if provider == "copilot":
        from aag.adapters.lab.copilot import Copilot

        return Copilot(root)
    if provider == "codex":
        from aag.adapters.lab.codex import Codex

        return Codex(root, private_profile=private_profile)
    if provider == "claude":
        from aag.adapters.lab.claude import Claude

        return Claude(root)
    if provider == "simulator":
        from aag.adapters.lab.simulator import Simulator

        return Simulator(root)
    raise ValueError("provider_required")


def lab_channel():
    from aag.adapters.lab import private

    return private


def lab_judge(args, cancelled):
    if args.get("judge") == "shadow":
        from aag.adapters.lab.judge import LocalJudge

        return LocalJudge(args, cancelled)
    return None


def lab_calibrate(args):
    from functools import partial

    from aag.adapters.lab.storage import read_labels
    from aag.adapters.lab.terminal import review
    from aag.application.lab_calibration import calibrate
    from aag.packs.lab_calibration import samples

    batches = {
        k: read_labels(args[k].absolute()) if args.get(k) else None
        for k in ("reference", "second", "resolution", "candidate")
    }
    return calibrate(
        samples(),
        split=args["split"],
        repeats=args["repeats"],
        human=partial(review, timeout=args["review_timeout"]) if args.get("label") else None,
        shadow=lab_judge(args, lambda: False),
        **batches,
    )


def laboratory(runtime_dir):
    from aag.adapters.lab import process, storage
    from aag.adapters.lab.terminal import review
    from aag.adapters.storage.paths import runtime_paths
    from aag.application.lab import Laboratory
    from aag.packs.lab import corpus, skill

    paths = runtime_paths(runtime_dir, Path(), None, {}, config_selected=False)
    return Laboratory(
        storage.Store(paths.state),
        corpus(),
        process,
        storage.read_report,
        skill,
        reviewer=review,
        judge_factory=lab_judge,
    )
