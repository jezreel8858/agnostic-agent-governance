"""Work selection, checkout preparation and short cooperative edit reservations."""

from __future__ import annotations

import time
from pathlib import Path
from uuid import uuid4

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.plans import plan_reference
from aag.domain.work import require

_KEYS = ("work_id", "project_ref", "worktree_ref")
_LEASE = {"claim", "renew", "transfer", "recover", "release"}


def _public(tree):
    return {k: tree[k] for k in _KEYS} | {
        "path": tree["path"], "branch": tree["branch"], "base": tree["base"],
        "head": tree.get("checkout", {}).get("head"), "revision": tree.get("revision", 0),
    }


def _tree(work, request):
    found = next((row for row in work["trees"]
                  if all(row[k] == request[k] for k in _KEYS)), None)
    require(found and "checkout" in found, "worktree_mismatch", "Select the original worktree")
    return found


class Parallel:
    def __init__(self, windows, git, portability):
        self.windows = windows
        self.index = windows.index
        self.git = git
        self.portability = portability
        self.clock = time.time

    def worktree(self, action, work_id, project_ref, *, branch=None, path=None, allow_dirty=False,
                 worktree_ref=None):
        snapshot = self.windows.selected()
        project = self.windows.project(snapshot, project_ref)
        work = self.index.detail(snapshot, work_id)
        require(work["status"] == "active", "work_inactive", "Select active work")
        source = self.git.inspect_checkout(Path(project["path"]), include_dirty=False)
        require(project["repository_id"] == source["repository_id"]
                and Path(source["root"]) == Path(project["path"]), "repository_changed",
                "Restore the registered repository")
        saved = next((t for t in work["trees"] if t["repository"] == source["repository_id"]), None)
        if action == "revalidate":
            require(saved and saved["project_ref"] == project_ref and "checkout" in saved
                    and worktree_ref == saved["worktree_ref"], "worktree_mismatch", "Check the destination")
            service = self.windows.open_project(Path(saved["path"]), saved)
            with service.workspace_lock:
                checkout = self.git.validate_checkout(saved["checkout"], allow_head_change=True,
                                                      include_dirty=True)
                if checkout["head"] != saved["checkout"]["head"]:
                    self._idle(service)
                    updated = {**saved, "checkout": checkout, "revision": saved["revision"] + 1}
                    updated.pop("lease")
                    self.index.bind(snapshot, saved, updated)
                    saved = updated
            return _public(saved)
        if action == "create":
            root = self.windows.settings.get("worktree_dir")
            require(root, "worktree_dir_missing", "Set parallel.worktree_dir outside checkouts")
            token = saved["worktree_ref"] if saved else "wt-" + uuid4().hex
            path = Path(root) / token
        else:
            require(action == "adopt" and path and path.is_absolute(),
                    "invalid_worktree_path", "Use an absolute worktree path")
            token = saved["worktree_ref"] if saved else "wt-" + uuid4().hex
        self.windows.check(path)
        if saved:
            require(saved["project_ref"] == project_ref and saved["path"] == str(path)
                    and (action != "create" or saved["branch"] == branch),
                    "worktree_conflict", "Do not replace an existing worktree")
            if "checkout" in saved:
                self._open(snapshot, saved)
                return _public(saved)
            saved.pop("lease")
        candidate = None
        if not saved:
            base = self.git.base_commit(source)
            if action == "adopt":
                candidate = self.git.adopt_worktree(source, path, allow_dirty=allow_dirty)
                branch = candidate["branch"]
            else:
                self.git.check_creation(source, path, branch, base)
            saved = {"work_id": work_id, "project_ref": project_ref, "worktree_ref": token,
                     "repository": source["repository_id"], "path": str(path),
                     "branch": branch, "base": base}
            if candidate:
                saved["candidate"] = candidate
            self.index.intent(snapshot, saved)
        if "candidate" in saved:
            require(action == "adopt", "worktree_conflict", "Resume the original adoption")
            checkout = candidate or self.git.validate_checkout(saved["candidate"], include_dirty=True)
            require(not checkout["dirty"] or allow_dirty, "dirty_worktree",
                    "Inspect and explicitly admit local changes")
        elif action == "create" and not path.exists():
            checkout = self.git.create_worktree(source, path, branch, authorized=True, base=saved["base"])
        else:
            checkout = self.git.adopt_worktree(source, path, allow_dirty=allow_dirty)
            require(checkout["branch"] == saved["branch"] and checkout["head"] == saved["base"],
                    "worktree_changed", "Inspect the incomplete operation before adopting")
        self.windows.check(path)
        manifest = self.windows.initialize(path, project["project_id"])
        require(manifest["project"]["project_id"] == project["project_id"],
                "project_id_mismatch", "Review the worktree manifest")
        service = self.windows.open_project(path)
        with service.workspace_lock:
            self._idle(service)
            self.git.validate_checkout(checkout)
            updated = {**saved, "checkout": checkout, "revision": 1,
                       "directory": self.windows.identity(path), "project_id": project["project_id"],
                       "database": service.store.evidence_scope()}
            updated.pop("candidate", None)
            self.index.bind(snapshot, saved, updated)
        return _public(updated)

    @staticmethod
    def _idle(service):
        require(not service.store.active_runs(), "needs_reconciliation",
                "Inspect pending runs and reconcile at the original checkout")

    def _visible(self, snapshot, tree):
        self.windows.project(snapshot, tree["project_ref"])
        # A managed tree can be opened separately without explicit publication.
        # If the window also admitted it directly, respect any later removal.
        for ref, project in snapshot["admitted"].items():
            if Path(project["path"]) == Path(tree["path"]):
                require(ref in snapshot["projects"], "worktree_not_in_window",
                        "Restore this checkout in the selected window")

    def _open(self, snapshot, tree, *, validate_git=True):
        self._visible(snapshot, tree)
        if validate_git:
            self.git.validate_checkout(tree["checkout"])
        return self.windows.open_project(Path(tree["path"]), tree)

    def _context(self, snapshot, tree, session_ref, generation):
        return validate("work_context", {
            "schema_version": "1", "window": self.index.window, "session_ref": session_ref,
            "generation": generation, "inventory_generation": snapshot["generation"],
            "revision": tree["revision"], **{k: tree[k] for k in _KEYS},
        })

    def route(self, context):
        """No cached service or implicit checkout fallback. Bind each request once."""
        validate("work_context" if "work_id" in context else "workspace_context", context)
        snapshot = self.windows.selected()
        require(context["window"] == self.index.window
                and context["inventory_generation"] == snapshot["generation"],
                "inventory_conflict", "Request current work status")
        if "work_id" not in context:
            service = self.windows.local(snapshot, context["project_ref"])

            def planning_only(method, args, kwargs):
                require(method in {"record_plan", "register_plan"}, "worktree_required",
                        "Select a dedicated worktree for effects")
                self.index.require_unmanaged(service.workspace)
                self.windows.check_config()
                with self.index.selected(snapshot):
                    pass

            service.work_guard = planning_only
            return service
        work = self.index.detail(snapshot, context["work_id"], context["session_ref"])
        tree = _tree(work, context)
        require(context["revision"] == tree["revision"], "worktree_changed",
                "Review the new commit and refresh work status")
        service = self._open(snapshot, tree)

        def guard(method, args, kwargs):
            self.windows.check_config()
            self.git.validate_checkout(tree["checkout"])
            require(service.store.evidence_scope() == tree["database"],
                    "database_changed", "Restore the bound database")
            recovery = method in {"resolve", "reconcile", "reconcile_task"}
            lease = self.index.verify(snapshot, tree, context, int(self.clock()), recovery=recovery)
            if lease["task_id"] and method in {"prepare_task", "execute_task", "approve_task"}:
                value = args[0] if args else kwargs.get("payload", kwargs.get("task_id"))
                task_id = value.get("task_id") if isinstance(value, dict) else value
                require(task_id == (lease.get("proposal") or lease["task_id"]), "reservation_task_mismatch",
                        "Claim the selected task")

        service.work_guard = guard
        return service

    def _status(self, snapshot, work, session):
        targets = []
        for tree in work.pop("trees"):
            lease = tree["lease"]
            target = _public(tree)
            target.update(generation=lease["generation"], occupied=bool(lease["holder"]),
                          expired=bool(lease["holder"] and lease["expires"] <= int(self.clock())),
                          task_id=lease["task_id"], expires=lease["expires"])
            try:
                require("checkout" in tree, "registration_pending", "Repeat worktree preparation")
                self._visible(snapshot, tree)
                self.windows.check_binding(Path(tree["path"]), tree)
                self.git.validate_checkout(tree["checkout"])
                mine = session and session == lease["holder"]
                target["next"] = ("reconcile_or_recover" if target["expired"] else
                                  "continue" if mine else "read_only" if target["occupied"]
                                  or work.get("role") != "implementation" or work["status"] != "active"
                                  else "claim")
                if session:
                    target["context"] = self._context(snapshot, tree, session, lease["generation"])
                if target["expired"]:
                    target["reason"] = "reservation_expired"
                elif target["occupied"] and not mine:
                    target["reason"] = "checkout_reserved"
                elif work.get("role") != "implementation":
                    target["reason"] = "implementation_session_required"
                elif work["status"] != "active":
                    target["reason"] = "work_inactive"
            except (OSError, GovernanceError) as exc:
                target.update(next="inspect", reason=getattr(exc, "code", "workspace_unavailable"))
            targets.append(target)
        return {**work, "targets": targets, "window": self.index.window}

    def _lease(self, snapshot, tree, request):
        action = request["action"]
        service = self._open(snapshot, tree, validate_git=False)
        with service.workspace_lock:
            self.windows.check_config()
            self.git.validate_checkout(tree["checkout"], allow_head_change=action == "release")
            if action != "renew":
                self._idle(service)
            if action == "claim" and "plan_id" in request:
                advice = service.plan_status(request["plan_id"], request["revision"],
                                             request["task_id"], view="guidance")
                require(advice["is_current"] and request["task_id"] in advice["available_task_ids"],
                        "task_not_eligible", "Refresh plan guidance")
                service.store.check_plan_version(request["plan_id"], request["revision"],
                                                 request["expected_version"])
                plan = service.plan_status(request["plan_id"], request["revision"], export="json")
                logical = next(t for t in plan["tasks"] if t["task_id"] == request["task_id"])
                request = {**request, "proposal": logical.get("bounded_change", {}).get("task_id")}
            lease = self.index.reserve(snapshot, tree, action, request, int(self.clock()),
                                       self.windows.settings.get("lease_seconds", 1800))
            result = {**_public(tree), "generation": lease["generation"], "expires": lease["expires"],
                      "occupied": bool(lease["holder"]), "task_id": lease["task_id"]}
            if lease["holder"]:
                result["context"] = self._context(snapshot, tree, lease["holder"], lease["generation"])
            return result

    def _integration(self, snapshot, work, compare):
        targets = []
        for item in [work, *(self.index.detail(snapshot, other) for other in compare)]:
            for tree in item["trees"]:
                target = {key: tree[key] for key in _KEYS}
                try:
                    service = self._open(snapshot, tree, validate_git=False)
                    scopes, resources, dependencies = set(), set(), set()
                    for link in item["links"]:
                        if link["project_ref"] != tree["project_ref"]:
                            continue
                        if link.get("worktree_ref", tree["worktree_ref"]) != tree["worktree_ref"]:
                            continue
                        resources.update(link.get("resources", []))
                        dependencies.update(link.get("dependencies", []))
                        if not ({"plan_id", "task_id"} & link.keys()):
                            continue
                        origin = service if "worktree_ref" in link else self.windows.local(
                            snapshot, link["project_ref"])
                        require(origin.store.evidence_scope() == link["project_binding"],
                                "project_binding_changed", "Revalidate the scope at its origin")
                        if "plan_id" in link:
                            plan = origin.plan_status(link["plan_id"], link["plan_revision"], export="json")
                            require(plan_reference(plan)["plan_digest"] == link["plan_digest"],
                                    "plan_binding_changed", "Review the linked plan")
                            scopes.update(plan["scope"])
                        if "task_id" in link:
                            task = origin.task_status(link["task_id"], link["proposal_revision"])
                            require(task["proposal_digest"] == link["proposal_digest"],
                                    "proposal_changed", "Review the linked proposal")
                            for operation in task["proposal"]["operations"]:
                                if operation["role"] == "apply":
                                    scopes.update(operation["request"]["targets"])
                    target.update(checkout=tree["checkout"], base=tree["base"], scopes=sorted(scopes),
                                  resources=sorted(resources), dependencies=sorted(dependencies))
                except (OSError, GovernanceError, KeyError) as exc:
                    target.update(error=getattr(exc, "code", "workspace_unavailable"),
                                  scopes=[], resources=[], dependencies=[])
                targets.append(target)
        return self.portability.integration(targets, validate_checkout=self.git.validate_checkout,
                                            changed_files=self.git.changed_files,
                                            base_commit=self.git.base_commit, merge_base=self.git.merge_base)

    def request(self, request):
        r = validate("work_request", request)
        require(r["window"] == self.index.window, "window_mismatch", "Confirm the selected window")
        snapshot = self.windows.selected()
        action = r["action"]
        if action == "create":
            return self.index.create(snapshot, r.get("reference"), r["request_id"])
        if action == "list":
            return self.index.page(snapshot, r.get("reference"), r.get("limit", 10), r.get("after"))
        key = r["work_id"]
        if action == "join":
            return self.index.join(snapshot, key, r["role"], r.get("correlation"), r["request_id"])
        if action == "sessions":
            return self.index.sessions(snapshot, key)
        if action in {"pause", "resume", "close"}:
            return self.index.lifecycle(snapshot, key, action)
        work = self.index.detail(snapshot, key, r.get("session_ref"))
        if action == "status":
            return self._status(snapshot, work, r.get("session_ref"))
        if action == "integration":
            return self._integration(snapshot, work, r.get("compare", []))
        if action == "link" and "worktree_ref" not in r:
            return self._link(snapshot, r, self.windows.local(snapshot, r["project_ref"]))
        tree = _tree(work, r)
        if action in _LEASE:
            return self._lease(snapshot, tree, r)
        destination = self._open(snapshot, tree)
        if action == "link":
            return self._link(snapshot, r, destination)
        if action == "handoff":
            binding = {**{k: tree[k] for k in _KEYS}, "branch": tree["branch"],
                       "head": tree["checkout"]["head"]}
            return self.portability.work_handoff(
                destination, binding, r["plan_id"], revision=r.get("revision"),
                task_id=r.get("task_id"), previous=r.get("previous"), document_refs=r.get("document_refs"))
        require(action == "import" and work["status"] == "active", "work_inactive", "Select active work")
        source = self.windows.local(snapshot, tree["project_ref"])
        with destination.workspace_lock:
            self._idle(destination)
            current = _tree(self.index.detail(snapshot, key), r)
            require(current == tree and not current["lease"]["holder"],
                    "work_reserved", "Import before claiming")
            result = self.portability.transfer_plan(source, destination, r["plan_id"], r["revision"],
                                                    remap=r.get("remap"))
            if result["destination"]:
                self.index.link(snapshot, key, {**{k: tree[k] for k in _KEYS},
                                               **result["destination"], "source": result["source"]})
            return result

    def _link(self, snapshot, request, service):
        data = {k: request[k] for k in (*_KEYS, "resources", "dependencies") if k in request}
        for ref in data.get("dependencies", []):
            self.windows.project(snapshot, ref)
        if "plan_id" in request:
            plan = service.plan_status(request["plan_id"], request["revision"], export="json")
            data.update(plan_reference(plan))
        if "task_id" in request:
            task = service.task_status(request["task_id"], request["proposal_revision"])
            data.update({k: task[k] for k in ("task_id", "proposal_revision", "proposal_digest")})
        data["project_binding"] = service.store.evidence_scope()
        self.index.link(snapshot, request["work_id"], data)
        return data
