"""Work selection, checkout preparation and short cooperative edit reservations."""

from __future__ import annotations

import time
from pathlib import Path
from uuid import uuid4

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.plans import plan_reference
from aag.domain.work import RECOVERY_METHODS, check_scope, claim_identity, known_claim, require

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


def _guidance(target, session, mine, activity):
    """Explain the legacy next step without revealing another session's identity."""
    holder = ("free" if not target["occupied"] else "mine" if mine
              else "other" if session else "unconfirmed")
    if activity == "needs_reconciliation":
        hint = ("Stop. Have the holder reconcile uncertain effects on the original checkout "
                "before changing the reservation. Do not retry.")
    elif activity == "running":
        hint = ("Wait for the running operation. If interrupted, verify it stopped and reconcile "
                "on the original checkout before changing the reservation. Do not retry.")
    elif target["next"] == "reconcile_or_release":
        hint = "Unknown scope. Check pending effects with the operator before the holder releases."
    elif target["expired"] and mine:
        hint = ("To finish, release with the current generation without recovering first. "
                "To continue, ask the operator to recover and refresh the context.")
    elif target["expired"]:
        hint = "Expiry preserves ownership. Stay read-only and ask the operator about recovery."
    elif mine:
        hint = "Use the current context within scope. Check effects before continuing or releasing."
    elif target["next"] == "claim":
        hint = ("Claim with the current generation. For general edits or new proposals omit task_id. "
                "Use the work reference only in list or create.")
    elif target["occupied"]:
        hint = "Stay read-only. Confirm ownership or request a transfer from the operator."
    else:
        hint = "Stay read-only. Editing requires an active work item and an implementation session."
    return {"holder": holder, "activity": activity, "hint": hint}


def _reading(service, method, inputs):
    if method == "work_items":
        payload = inputs["request"]
        return isinstance(payload, dict) and payload.get("action") in (
            "capabilities", "read", "search", "resume", "status",
        )
    if method == "delegation_read":
        return True
    if method == "prepare":
        operation = inputs["request"]
    elif method == "execute":
        try:
            operation = service.store.get(inputs["run_id"])["request"]
        except GovernanceError as exc:
            if exc.code != "run_not_found":
                raise
            return False
    else:
        return False
    return (isinstance(operation, dict) and operation.get("capability") == "workspace.read"
            and operation.get("effect") == "read")


class Parallel:
    def __init__(self, windows, git, portability, prerequisites, activity):
        self.windows = windows
        self.index = windows.index
        self.git = git
        self.portability = portability
        self.prerequisites = prerequisites
        self.activity = activity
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
            else:
                # Creation must survive a lost reply from Git. Adoption has a
                # live target, so wait for its lock before publishing intent.
                self.index.intent(snapshot, saved)
        expected = None
        if "candidate" in saved:
            require(action == "adopt", "worktree_conflict", "Resume the original adoption")
            require(Path(saved["candidate"]["root"]) == path and saved["candidate"]["linked"],
                    "worktree_mismatch", "Restore the original linked checkout")
            if not candidate:
                self.git.validate_checkout(saved["candidate"])
                expected = saved
            self._visible(snapshot, saved)
            for entry in snapshot["admitted"].values():
                if Path(entry["path"]) == path:
                    self.windows.check_binding(path, entry)
        elif action == "create" and not path.exists():
            checkout = self.git.create_worktree(source, path, branch, authorized=True, base=saved["base"])
        else:
            checkout = self.git.adopt_worktree(source, path, allow_dirty=allow_dirty)
            require(checkout["branch"] == saved["branch"] and checkout["head"] == saved["base"],
                    "worktree_changed", "Inspect the incomplete operation before adopting")
        self.windows.check(path)
        service = self.windows.open_project(path, expected)
        with service.workspace_lock:
            binding = {"directory": self.windows.identity(path), "project_id": project["project_id"],
                       "database": service.store.evidence_scope()}
            if "candidate" in saved:
                checkout = self._check_adoption(source, saved, binding, allow_dirty)
                if expected and "database" not in saved and service.store.active_runs():
                    # A legacy intent cannot authorize recovery until the existing
                    # v4 store and manifest have both been verified and pinned.
                    self.windows.check_binding(path, binding)
                    self.index.pin_recovery(snapshot, saved, binding)
            self._idle(service)
            if candidate:
                saved.update(binding)
                self.index.intent(snapshot, saved)
            self.git.validate_checkout(checkout)
            manifest = self.windows.initialize(path, project["project_id"])
            require(manifest["project"]["project_id"] == project["project_id"],
                    "project_id_mismatch", "Review the worktree manifest")
            self.windows.check_binding(path, binding)
            updated = {**saved, **binding, "checkout": checkout, "revision": 1}
            updated.pop("candidate", None)
            updated.pop("recovery", None)
            self.index.bind(snapshot, saved, updated)
        return _public(updated)

    def _check_adoption(self, source, saved, binding, allow_dirty):
        self.git.validate_checkout(source)
        checkout = self.git.validate_checkout(saved["candidate"], include_dirty=True)
        require(checkout["repository_id"] == source["repository_id"]
                and checkout["branch"] == saved["branch"], "repository_changed",
                "Restore the original repository and branch")
        require(not checkout["dirty"] or allow_dirty, "dirty_worktree",
                "Inspect and explicitly admit local changes")
        if "database" in saved:
            require(all(saved[k] == v for k, v in binding.items()), "database_changed",
                    "Restore the original project and database")
        path = Path(saved["path"])
        if (path / ".aag" / "project.yaml").exists():
            self.windows.check_binding(path, binding)
        return checkout

    @staticmethod
    def _idle(service):
        require(not service.store.active_runs(), "needs_reconciliation",
                "Inspect pending runs and reconcile at the original checkout")

    def _visible(self, snapshot, tree):
        self.windows.project(snapshot, tree["project_ref"])
        self._visible_path(snapshot, tree)

    @staticmethod
    def _visible_path(snapshot, tree):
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
        context = validate("work_context" if "work_id" in context else "workspace_context", context)
        snapshot = self.windows.selected()
        require(context["window"] == self.index.window
                and context["inventory_generation"] == snapshot["generation"],
                "inventory_conflict", "Request current work status")
        if "work_id" not in context:
            service = self.windows.local(snapshot, context["project_ref"])
            service.delegation_route = dict(context)

            def planning_only(method, inputs):
                require(method in {"record_plan", "register_plan"} or _reading(service, method, inputs),
                        "worktree_required",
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
        service.delegation_route = {k: v for k, v in context.items() if k != "session_ref"}

        def guard(method, inputs):
            self.windows.check_config()
            self.git.validate_checkout(tree["checkout"])
            require(service.store.evidence_scope() == tree["database"],
                    "database_changed", "Restore the bound database")
            if method == "module_profiles":
                self.windows.check_binding(service.workspace, tree)
            reading = _reading(service, method, inputs)
            lease = self.index.verify(snapshot, tree, context, int(self.clock()),
                                      recovery=method in RECOVERY_METHODS, reading=reading)
            if reading:
                return
            proposal = check_scope(lease, tree, method, inputs)
            if proposal:
                claim = lease["claim"]
                current = service.store.get_plan(claim["plan"]["plan_id"])
                task = service.store.get_task(proposal["task_id"], proposal["proposal_revision"])
                require(claim_identity(tree, claim, current) == claim
                        and task["proposal_digest"] == proposal["proposal_digest"],
                        "reservation_task_mismatch", "Review the current plan and proposal before claiming")

        service.work_guard = guard
        return service

    def _readiness(self, snapshot, ref):
        """Probe one admitted origin. A creation prerequisite never revokes a bound tree."""
        self.windows.admitted(snapshot, ref)
        self.windows.check_read()
        probe = self.prerequisites([Path(p["path"]) for p in snapshot["admitted"].values()])
        info = {
            "schema_version": "1", "window": self.index.window, "inventory_generation": snapshot["generation"],
            "project_ref": ref, "admitted": True, **probe, "repository": "not_verified",
            "git_base": "not_verified", "remote_freshness": "not_verified",
            "proposal_approval": "not_verified", "native_target": "not_verified",
        }
        try:
            project = self.windows.project(snapshot, ref)
            info["project_id"] = project["project_id"]
            require(project["repository_id"], "not_git_checkout", "Select an admitted Git checkout")
            info["repository"] = "verified"
            info.update(base=self.git.base_commit({"root": project["path"]}), git_base="verified")
        except (GovernanceError, OSError) as exc:
            code = getattr(exc, "code", "workspace_unavailable")
            if code == "git_unavailable":
                info["git_available"] = False
            missing = code == "missing_develop"
            return dict(info, reason=code, next="operator_refresh" if missing else "inspect",
                        hint=exc.message if missing else "Ask the operator to check the project and local Git.")
        if info["worktree_dir"] != "configured":
            return dict(info, next="operator_configure", reason="worktree_dir_" + info["worktree_dir"],
                        hint="Ask the operator to configure parallel.worktree_dir outside checkouts.")
        return dict(info, next="select_work")

    def _focal_status(self, snapshot, work, session, ref):
        info = self._readiness(snapshot, ref)
        if "project_id" not in info:
            work.update(links=[], trees=[])
        elif info["repository"] != "verified":
            # A verified non-Git project can carry direct links but no worktrees.
            work["trees"] = []
        else:
            repository = snapshot["projects"][ref]["repository_id"]
            if any(t["repository"] == repository and t["project_ref"] != ref for t in work["trees"]):
                raise GovernanceError("worktree_conflict", "Confirm the original project with the operator")
            work["trees"] = [t for t in work["trees"] if t["project_ref"] == ref]
        status = self._status(snapshot, work, session, focus=ref)
        self.windows.confirm(snapshot)
        # Only the visible projection can establish a match. A hidden binding and
        # a demand with no bindings must be indistinguishable in this project.
        matched = bool(status["targets"] or status["links"])
        status["project_match"] = "confirmed" if matched else "unconfirmed"
        if not matched:
            status["resume_hint"] = (
                "Exclude from project choices. No visible binding here. "
                "Readiness only assesses an explicitly requested new target."
            )
        if status["targets"]:
            info["next"] = status["targets"][0]["next"]
        elif work["status"] != "active":
            info.update(next="read_only", reason="work_inactive")
        elif info["next"] == "select_work":
            info.update(next="operator_prepare",
                        hint="Only for an explicit new target request, the operator can run worktree create "
                             "for this work_id, window and project_ref. Never suggest creation on resume.")
        return {**status, "readiness": info}

    def _status(self, snapshot, work, session, focus=None):
        targets = []
        visible_trees = set()
        for tree in work.pop("trees"):
            target = {"project_ref": tree["project_ref"]}
            try:
                if focus:
                    # The source has already passed live identity verification above.
                    self._visible_path(snapshot, tree)
                else:
                    self._visible(snapshot, tree)
                visible_trees.add(tree["worktree_ref"])
                lease = tree["lease"]
                target = _public(tree)
                target.update(generation=lease["generation"], occupied=bool(lease["holder"]),
                              expired=bool(lease["holder"] and lease["expires"] <= int(self.clock())),
                              task_id=lease["task_id"], expires=lease["expires"])
                require("checkout" in tree, "registration_pending", "Repeat worktree preparation")
                if focus:
                    self.windows.check(Path(tree["path"]))
                self.windows.check_binding(Path(tree["path"]), tree)
                self.git.validate_checkout(tree["checkout"])
                activity = self.activity(Path(tree["path"]), tree)
                # A transfer can commit during either probe. Never hold the index open across them.
                require(lease == self.index.current_lease(snapshot, tree), "reservation_stale",
                        "Read the current holder and generation")
                target["expired"] = bool(lease["holder"] and lease["expires"] <= int(self.clock()))
                mine = session and session == lease["holder"]
                target["next"] = ("reconcile_or_recover" if target["expired"] else
                                  "continue" if mine else "read_only" if target["occupied"]
                                  or work.get("role") != "implementation" or work["status"] != "active"
                                  else "claim")
                if session:
                    target["context"] = self._context(snapshot, tree, session, lease["generation"])
                if target["occupied"] and not known_claim(lease):
                    target.update(next="reconcile_or_release", reason="reservation_scope_unknown")
                elif target["expired"]:
                    target["reason"] = "reservation_expired"
                elif target["occupied"] and not mine:
                    target["reason"] = "checkout_reserved"
                elif work.get("role") != "implementation":
                    target["reason"] = "implementation_session_required"
                elif work["status"] != "active":
                    target["reason"] = "work_inactive"
                target["guidance"] = _guidance(target, session, mine, activity)
                if mine and known_claim(lease) and lease["claim"]["plan"]:
                    target.update(plan=lease["claim"]["plan"], proposal=lease["claim"]["proposal"])
            except (OSError, GovernanceError) as exc:
                if focus and tree["worktree_ref"] not in visible_trees:
                    raise
                if self.windows.bound and tree["worktree_ref"] not in visible_trees:
                    continue
                target.update(next="inspect", reason=getattr(exc, "code", "workspace_unavailable"))
            targets.append(target)
        # A link's resources may describe any of its dependencies. Keep it intact or omit it.
        projects = {focus} if focus else snapshot["projects"]
        if not focus and self.windows.bound and work["links"]:
            projects = {p["project_ref"] for p in self.windows.inventory(snapshot)["projects"]}
        work["links"] = [
            link for link in work["links"]
            if link["project_ref"] in projects
            and ("worktree_ref" not in link or link["worktree_ref"] in visible_trees)
            and all(ref in projects for ref in link.get("dependencies", ()))
        ]
        return {**work, "targets": targets, "window": self.index.window}

    def _lease(self, snapshot, tree, request):
        action = request["action"]
        service = self._open(snapshot, tree, validate_git=False)
        with service.workspace_lock:
            self.windows.check_config()
            self.git.validate_checkout(tree["checkout"], allow_head_change=action == "release")
            self.windows.check_binding(service.workspace, tree)
            identity = None
            if action == "claim":
                # A retry compares the immutable request. It cannot append facts or extend the lease.
                retry = self.index.current_lease(snapshot, tree)["holder"] is not None
                if not retry:
                    self._idle(service)
                plan = None
                if "plan_id" in request:
                    plan = service.store.get_plan(request["plan_id"], request["revision"])
                    if not retry:
                        advice = service.plan_status(request["plan_id"], request["revision"],
                                                     request["task_id"], view="guidance")
                        require(advice["is_current"] and request["task_id"] in advice["available_task_ids"],
                                "task_not_eligible", "Refresh plan guidance")
                        service.store.check_plan_version(request["plan_id"], request["revision"],
                                                         request["expected_version"])
                identity = claim_identity(tree, request, plan)
            elif action != "renew":
                self._idle(service)
            lease = self.index.reserve(snapshot, tree, action, request, int(self.clock()),
                                       self.windows.settings.get("lease_seconds", 1800), identity=identity)
            result = {**_public(tree), "generation": lease["generation"], "expires": lease["expires"],
                      "occupied": bool(lease["holder"]), "task_id": lease["task_id"]}
            if lease["holder"]:
                result["context"] = self._context(snapshot, tree, lease["holder"], lease["generation"])
            return result

    def _integration(self, snapshot, work, compare):
        targets = []
        works = [work, *(self.index.detail(snapshot, other) for other in compare)]
        if self.windows.bound:
            for item in works:
                for tree in item["trees"]:
                    self._visible(snapshot, tree)
                for link in item["links"]:
                    for ref in (link["project_ref"], *link.get("dependencies", ())):
                        self.windows.project(snapshot, ref)
        for item in works:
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
        if action == "readiness":
            info = self._readiness(snapshot, r["project_ref"])
            self.windows.confirm(snapshot)
            return info
        key = r["work_id"]
        if action == "join":
            return self.index.join(snapshot, key, r["role"], r.get("correlation"), r["request_id"])
        if action == "sessions":
            return self.index.sessions(snapshot, key)
        if action in {"pause", "resume", "close"}:
            return self.index.lifecycle(snapshot, key, action)
        work = self.index.detail(snapshot, key, r.get("session_ref"))
        if action == "status":
            if "project_ref" in r:
                return self._focal_status(snapshot, work, r.get("session_ref"), r["project_ref"])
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
