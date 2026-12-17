"""Compose local plan observations without storing facts or coordinating effects."""

from collections.abc import Callable

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.plans import (
    check_dependencies,
    check_identity,
    check_size,
    plan_reference,
    satisfied_tasks,
)


def _projects(ecosystem_id: str, plan: dict) -> dict[str, dict]:
    if plan["ecosystem_id"] != ecosystem_id:
        raise GovernanceError("ecosystem_mismatch", "Select the ecosystem named in the plan")
    check_identity(plan["plan_id"], plan["plan_revision"])
    aliases = set()
    projects = {}
    for item in plan["projects"]:
        check_identity(item["plan_id"], item["plan_revision"])
        ref = item["project_ref"]
        alias = ref.partition("@")[0].casefold()
        if alias in aliases:
            raise GovernanceError("duplicate_plan_project", "Use one exact plan per project")
        aliases.add(alias)
        projects[ref] = {**item, "is_current": False, "tasks": []}
    return projects


def _dependencies(plan: dict, projects: dict, resolve: Callable) -> dict:
    # First read immutable plans only. Reject oversize and cyclic compositions
    # before asking any local service to observe files or check evidence.
    dependencies = {}

    def add(node, parents):
        if len(dependencies) >= 128:
            raise GovernanceError("ecosystem_plan_too_large", "At most 128 tasks across projects")
        dependencies[node] = parents

    for ref, project in projects.items():
        try:
            local = resolve(ref).plan_status(project["plan_id"], project["plan_revision"], export="json")
            if any(project[k] != v for k, v in plan_reference(local).items()):
                raise GovernanceError("plan_digest_mismatch", "Expected the exact local plan")
        except GovernanceError as exc:
            project["unavailable"] = exc.code
            continue
        for task in local["tasks"]:
            add((ref, task["task_id"]), {(ref, key) for key in task.get("depends_on", [])})

    def endpoint(item: dict) -> tuple[str, str]:
        ref = item["project_ref"]
        node = (ref, item["task_id"])
        if ref not in projects or projects[ref]["plan_id"] != item["plan_id"]:
            raise GovernanceError("invalid_plan_dependencies", "Expected a linked project and plan")
        if node not in dependencies:
            if "unavailable" not in projects[ref]:
                raise GovernanceError("invalid_plan_dependencies", "Unknown task in the linked plan")
            # Its existence is unverified. Keep the edge for cycle checks and blocking.
            add(node, set())
        return node

    for edge in plan.get("dependencies", []):
        task, parent = endpoint(edge["task"]), endpoint(edge["depends_on"])
        if task[0] == parent[0] or parent in dependencies[task]:
            raise GovernanceError("invalid_plan_dependencies", "Use distinct cross-project links")
        dependencies[task].add(parent)
    check_dependencies(dependencies)
    return dependencies


def _observe(ref: str, project: dict, resolve: Callable) -> None:
    # Recheck routing after reading other plans. Local status independently
    # checks the latest revision, fact version and current implementation.
    try:
        report = resolve(ref).plan_status(project["plan_id"], project["plan_revision"])
        if report["plan_digest"] != project["plan_digest"]:
            raise GovernanceError("plan_digest_mismatch", "Expected the exact local plan")
    except GovernanceError as exc:
        project["unavailable"] = exc.code
        return
    project.update(is_current=report["is_current"], version=report["version"], tasks=report["tasks"])
    if not report["is_current"]:
        project["unavailable"] = "plan_superseded"


def ecosystem_plan_status(ecosystem_id: str, plan: dict, resolve: Callable, *, authorize=None) -> dict:
    check_size(plan, 262_144)
    plan = validate("ecosystem_plan", plan)
    projects = _projects(ecosystem_id, plan)
    if authorize:
        authorize(set(projects) | {edge[key]["project_ref"] for edge in plan.get("dependencies", [])
                                   for key in ("task", "depends_on")})
    dependencies = _dependencies(plan, projects, resolve)
    reported = set()
    partial = False
    for ref, project in projects.items():
        if "unavailable" not in project:
            _observe(ref, project, resolve)
        if "unavailable" in project:
            partial = True
            continue
        for task in project["tasks"]:
            if "unavailable" in task or task["state"] == "stale":
                partial = True
            elif task["state"] == "reported":
                reported.add((ref, task["task_id"]))

    def identify(ref: str, task_id: str) -> dict:
        return {"project_ref": ref, "plan_id": projects[ref]["plan_id"], "task_id": task_id}

    satisfied = satisfied_tasks(dependencies, reported)
    ready = []
    for ref, project in projects.items():
        for task in project["tasks"]:
            node = (ref, task["task_id"])
            blocked = dependencies[node] - satisfied
            task["blocked_by"] = [identify(*parent) for parent in sorted(blocked)]
            if (not blocked and node not in reported and "unavailable" not in project
                    and "unavailable" not in task):
                ready.append(identify(*node))
    if authorize:
        authorize(projects)
    return {
        **plan_reference(plan), "ecosystem_id": ecosystem_id, "objective": plan["objective"],
        "atomic": False, "partial": partial, "projects": list(projects.values()), "ready_tasks": ready,
    }
