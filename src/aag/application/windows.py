"""Operator admission and per-window snapshots. Inventory never grants access."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from threading import Lock

from aag.contracts.validation import validate
from aag.domain.discovery import discrepancy, reconcile
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.domain.work import require


class Windows:
    def __init__(self, index, discovery, *, settings, registered, check, identity, check_binding,
                 open_project, initialize, load_project, check_config, validate_tree, check_read,
                 anchor=None, check_registered=None):
        self.index = index
        self.discovery = discovery
        self.settings = settings
        self.registered = registered
        self.check = check
        self.identity = identity
        self.check_binding = check_binding
        self.open_project = open_project
        self.initialize = initialize
        self.load_project = load_project
        self.check_config = check_config
        self.anchor = anchor
        self.check_registered = check_registered
        self.validate_tree = validate_tree
        self.check_read = check_read
        self._bound_scope = None

    def bind_scope(self):
        """Pin the configured anchor and descriptor, while allowing new generations."""
        self._bound_scope = self.selected()["scope"]

    @property
    def bound(self):
        return self._bound_scope is not None

    def confirm(self, snapshot):
        require(self.selected()["generation"] == snapshot["generation"], "inventory_conflict",
                "Refresh the window before continuing")

    def _in_registry(self, entry):
        return (not self.bound or not self.check_registered
                or self.registered.get(entry["alias"]) == Path(entry["path"]))

    def check_roots(self, current=None):
        require((current or self.selected())["source"] != "inventory",
                "inventory_restricted", "Use the operator-selected inventory")

    def setup(self, anchor, *, descriptor=None, dry_run=False, preview_id=None):
        self.check_config()
        anchor = Path(anchor).absolute()
        require(self.anchor is None or anchor == self.anchor, "window_mismatch",
                "Choose a single anchor")
        self.check(anchor)
        anchor = anchor.resolve(strict=True)
        if descriptor:
            descriptor = descriptor.absolute()
            require(not descriptor.is_relative_to(anchor), "descriptor_inside_workspace",
                    "Omit --descriptor for local storage")
        current = self.index.snapshot()
        expected = {"anchor": str(anchor), "descriptor": str(descriptor) if descriptor else None,
                    "directory": self.identity(anchor)}
        if current["generation"]:
            require(all(current[k] == v for k, v in expected.items()), "window_conflict",
                    "Choose a distinct window for a different anchor")
            # Do not silently recreate a lost descriptor with another workspace identity.
            self.selected()
        report = self.discovery.setup(anchor, descriptor=descriptor, dry_run=dry_run, preview_id=preview_id)
        if not dry_run:
            scope = canonical_digest({**expected, "namespace": self.index.namespace,
                                      "workspace_id": report["workspace_id"]})
            if current["generation"]:
                require(current["scope"] == scope, "window_conflict", "Restore the descriptor")
            else:
                self.index.publish(0, {**expected, "scope": scope, "workspace_id": report["workspace_id"],
                                       "admitted": {}, "projects": {}, "source": "registry",
                                       "inventory": None})
        return {"window": self.index.window, **report}

    def selected(self):
        self.check_config()
        current = self.index.snapshot()
        require(current["generation"], "window_missing", "Choose a configured window")
        require(self._bound_scope is None or current["scope"] == self._bound_scope,
                "window_mismatch", "Restart after changing the window scope")
        anchor = Path(current["anchor"])
        require(self.anchor is None or self.anchor == anchor, "window_mismatch",
                "Select a window of this server's anchor")
        self.check(anchor)
        require(self.identity(anchor) == current["directory"], "anchor_changed", "Restore the anchor")
        descriptor = current["descriptor"]
        info = self.discovery.read_workspace(anchor, descriptor=Path(descriptor) if descriptor else None)
        require(info["workspace_id"] == current["workspace_id"], "window_conflict",
                "Restore the selected workspace descriptor")
        return current

    def inventory(self, current, *, observing=False):
        def verify(ref):
            self.check_read()
            project = current["projects"][ref]
            try:
                self.project(current, ref)
                item = {k: project[k] for k in ("project_ref", "project_id", "alias", "linked")}
                item["context"] = {"schema_version": "1", "window": self.index.window,
                                   "inventory_generation": current["generation"], "project_ref": ref}
                return item
            except (OSError, GovernanceError) as exc:
                return {"alias": project["alias"], "reason": getattr(exc, "code", "workspace_unavailable")}

        refs = [ref for ref, project in current["projects"].items() if self._in_registry(project)]
        # Each returned context requires live Git and database identity checks. Overlap
        # independent reads within this call without caching their results or changing order.
        if observing and len(refs) >= 4:
            pending = iter(enumerate(refs))
            admission = Lock()
            rows = [None] * len(refs)

            def worker():
                while True:
                    with admission:
                        self.check_read()
                        item = next(pending, None)
                    if item is None:
                        return
                    index, ref = item
                    rows[index] = verify(ref)

            with ThreadPoolExecutor(max_workers=4) as pool:
                # Unlike to_thread, a pool does not propagate the caller's context.
                workers = [pool.submit(copy_context().run, worker) for _ in range(4)]
                for future in workers:
                    future.result()
        else:
            rows = [verify(ref) for ref in refs]
        self.check_read()
        projects = [row for row in rows if "context" in row]
        suspended = [row for row in rows if "reason" in row]
        if self.bound:
            self.confirm(current)
        return {"schema_version": "1", "window": self.index.window, "generation": current["generation"],
                "workspace_id": current["workspace_id"], "source": current["source"],
                "projects": projects, "suspended": suspended}

    def _registration(self, entry):
        root, alias = Path(entry["path"]), entry["alias"]
        if entry["registered"]:
            require(self.registered.get(alias) == root, "project_remapped",
                    "Restore the registered project for this window")
        for name, path in self.registered.items():
            if name.casefold() == alias.casefold() or root == path:
                require(name == alias and root == path, "project_remapped",
                        "Review the changed static registry")

    def observation_key(self, current):
        digest = None
        if current["inventory"]:
            try:
                digest = self.discovery.source_digest(Path(current["inventory"]))
            except (OSError, GovernanceError):
                return None
        return (self.index.window, current["scope"], current["generation"], current["source"],
                current["inventory"], digest, canonical_digest(self.settings))

    def unknown_target(self, current, target):
        if target is None:
            return False
        try:
            path = self.discovery.local_path(target)
        except GovernanceError:
            return True
        return not any(path.is_relative_to(item["path"]) for item in current["projects"].values())

    def capture(self, current, folders=None):
        """Bounded input only. No project content, admission, initialization or index writes."""
        source = current["source"]
        if folders is not None:
            require(source in {"roots", "registry"}, "inventory_restricted", "Use the configured source")
            source = "roots"
        if source == "registry":
            return {"source": source, "entries": [], "issues": []}
        try:
            file = Path(current["inventory"]) if current["inventory"] else None
            entries, issues = self.discovery.collect(Path(current["anchor"]), source, {}, file, folders,
                                                     self.settings.get("jetbrains"))
            require(len(entries) <= 128, "discovery_limit", "Limit the observation to 128 folders")
            if source == "jetbrains" and not entries and issues:
                entries = None
        except (OSError, GovernanceError) as error:
            entries, issues = None, [getattr(error, "code", "source_unavailable")]
        return {"source": source, "entries": entries, "issues": issues}

    def _trees(self, current, paths, active):
        # Matching the path index does not grant a project or access to a hidden worktree.
        if not paths:
            return {}
        trees = self.index.observed_trees(current, paths)
        retired = {Path(item["path"]) for ref, item in current["admitted"].items()
                   if ref not in current["projects"]}
        result = {}
        for path, tree in trees.items():
            self.check_read()
            try:
                ref = tree["project_ref"]
                require(ref in active and path not in retired, "project_not_in_window", "Select a visible project")
                require("checkout" in tree, "registration_pending", "Complete the original binding")
                self.check(path)
                self.check_binding(path, tree)
                self.validate_tree(tree["checkout"])
                result[path] = {"status": "worktree", "alias": active[ref], "work_id": tree["work_id"],
                                "worktree_ref": tree["worktree_ref"]}
            except (OSError, GovernanceError) as error:
                result[path] = discrepancy(getattr(error, "code", "workspace_unavailable"))
        return result

    def _target(self, target, valid, trees):
        try:
            # Never inspect a location for which only a hidden or invalid binding exists.
            supplied = self.discovery.local_path(target)
            for path, status in trees.items():
                if supplied.is_relative_to(path) and status["status"] != "worktree":
                    return status
            path = self.discovery.target_root(target, set(valid) | set(trees))
            if path in trees:
                return trees[path]
            return {"status": "resolved", "alias": valid[path]}
        except (OSError, GovernanceError) as error:
            return discrepancy(getattr(error, "code", "workspace_unavailable"))

    def _observed(self, current, entries, active, trees, issues):
        scoped = self.bound and self.check_registered
        admitted = current["projects"] if scoped else current["admitted"]
        known = {Path(p["path"]): p for p in admitted.values() if self._in_registry(p)}
        names = {p["alias"]: path for path, p in known.items()}
        allowed = [] if scoped else [Path(p) for p in self.settings.get("allowed", [])]
        changes = list(trees.values())
        folders = [item for item in entries if item["path"] not in trees]
        observed = {}
        try:
            pending, roots, aliases = self.discovery.group(Path(current["anchor"]), folders, names, allowed, issues)
        except (OSError, GovernanceError) as error:
            code = getattr(error, "code", "workspace_unavailable")
            issues.append(code)
            return {}, changes + [discrepancy(code)]
        changes.extend(discrepancy(row["reason"]) for row in pending)
        for root, modules in sorted(roots.items()):
            self.check_read()
            alias = aliases[str(root)]
            try:
                if root in known:
                    entry = known[root]
                    ref = entry["project_ref"]
                    if ref in active:
                        observed[alias] = sorted(modules)
                    elif ref not in current["projects"]:
                        self._verify(current, entry)
                        changes.append({"status": "previously_admitted", "alias": alias})
                    continue
                require(not scoped, "project_not_in_window", "Review the ecosystem selection")
                self.check(root)
                self.index.require_unmanaged(root)
                info = self.discovery.observed_checkout(root, (*known, *allowed), set(known))
                require(not info["linked"], "work_context_required", "Review the worktree binding")
                changes.append({"status": "new_candidate", "alias": alias})
            except (OSError, GovernanceError) as error:
                changes.append(discrepancy(getattr(error, "code", "workspace_unavailable"),
                                           alias if root in known else None))
        return observed, changes

    def observe(self, current, evidence, *, cached=False, modules=False, target=None):
        """Only presentation data may come from a cached host response."""
        inventory = self.inventory(current, observing=True)
        active = {p["project_ref"]: p["alias"] for p in inventory["projects"]}
        valid = {Path(current["projects"][ref]["path"]): alias for ref, alias in active.items()}
        source, entries = evidence["source"], evidence["entries"]
        issues = list(evidence["issues"])
        observed, changes, trees = {}, [], {}
        paths = {Path(current["projects"][ref]["path"]) for ref in active if current["projects"][ref]["linked"]}
        if source != "inventory":
            paths.update(item["path"] for item in entries or [] if item["path"] not in valid)
            if target is not None and self.unknown_target(current, target):
                try:
                    path = self.discovery.local_path(target)
                    require(len(path.parts) <= 128, "discovery_limit", "Use a shallower target")
                    paths.update((path, *path.parents))
                except GovernanceError:
                    pass
        trees = self._trees(current, paths, active)
        if entries is not None and source != "registry":
            reported = {item["path"] for item in entries}
            observed, changes = self._observed(current, entries, active,
                                               {p: t for p, t in trees.items() if p in reported}, issues)
        hint = None if target is None else self._target(target, valid, trees)
        summary = reconcile(source=source, available=entries is not None, cached=cached, issues=issues,
                            inventory=inventory, baseline=current.get("modules", {}), observed=observed,
                            changes=changes, modules=modules, target=hint)
        inventory["observation"] = validate("workspace_observation", summary)
        self.confirm(current)
        return inventory

    def refresh(self, *, folders=None):
        """Publish authorized projects and describe any remaining operator decisions."""
        report = self.sync(source="roots" if folders is not None else None, folders=folders, refreshing=True)
        current = self.selected()
        require(current["generation"] == report["generation"], "inventory_conflict",
                "Refresh the window again")
        result = self.inventory(current)
        if self.bound and self.check_registered:
            # Only the operator may discover or admit other registry entries.
            return result
        result.update(discovery_source=report["source"], complete=report["complete"], issues=report["issues"],
                      candidates=[], pending=[], outside_policy=[])
        for item in report["projects"]:
            if item["status"] in {"needs_admission", "previously_admitted"}:
                result["candidates"].append({k: item[k] for k in ("alias", "path", "status")})
            elif item["status"] != "ready":
                reason = item.get("reason", item["status"])
                group = "outside_policy" if reason == "outside_discovery_policy" else "pending"
                result[group].append({"folder": Path(item["path"]).name[:64], "reason": reason})
        if result["candidates"]:
            roots = " --source roots --root PATH [--root PATH ...]" if folders is not None else ""
            new = any(row["status"] == "needs_admission" for row in result["candidates"])
            option = "--admit" if new else "--confirm"
            result["operator_action"] = (
                "Operator only. With the same configuration and ecosystem, run "
                f"aag workspace sync --window={self.index.window}{roots} --dry-run, "
                f"review paths, removals and diffs, then replace --dry-run with {option} DIGEST from that preview.")
        return result

    def preview_setup(self, anchor):
        """Model the exact first publication without opening a writable database."""
        current = self.index.snapshot()
        if current["generation"]:
            return self.selected(), None
        expected = {"anchor": str(anchor), "descriptor": None, "directory": self.identity(anchor)}
        preview_id = "wsp-" + canonical_digest(expected)[:32]
        report = self.setup(anchor, dry_run=True, preview_id=preview_id)
        scope = canonical_digest({**expected, "namespace": self.index.namespace,
                                  "workspace_id": report["workspace_id"]})
        return {**expected, "scope": scope, "workspace_id": report["workspace_id"], "generation": 1,
                "admitted": {}, "projects": {}, "source": "registry", "inventory": None}, report

    def sync(self, *, source=None, inventory=None, folders=None, dry_run=False, admit=None, confirm=None,
             preview_snapshot=None, preview_inventory=None, expected_batch=None, refreshing=False,
             managed_from=None):
        current = preview_snapshot if dry_run and preview_snapshot else self.selected()
        baseline = canonical_digest(current)
        # A roots/list round trip can overlap an operator switching to a restricted inventory.
        if folders is not None and (self.bound or refreshing):
            self.check_roots(current)
        anchor = Path(current["anchor"])
        source = source or current["source"]
        require(folders is None or source == "roots", "invalid_discovery_source",
                "Use --root only with --source roots")
        if source == current["source"] and inventory is None and current["inventory"]:
            inventory = Path(current["inventory"])
        require(inventory is None or source in {"inventory", "code-workspace", "jetbrains"},
                "invalid_discovery_source", "Choose an inventory source explicitly")
        descriptor = current["descriptor"]
        # History reserves aliases and physical identities. Only projects in the
        # current selection may reuse that binding without a reviewed digest.
        paths = {Path(v["path"]): v for v in current["admitted"].values()}
        admitted = {v["alias"]: p for p, v in paths.items()}
        for entry in paths.values():
            self._registration(entry)
        admitted.update(self.registered)
        if self.bound and self.check_registered:
            admitted = {p["alias"]: Path(p["path"]) for p in current["projects"].values()
                        if self._in_registry(p)}

        def check_root(path):
            self.check(path)
            if path not in paths:
                self.index.require_unmanaged(path)
            if path in paths:
                require(self.identity(path) == paths[path]["directory"],
                        "project_redirected", "Restore the admitted directory")
                self.check_binding(path, paths[path])

        def returning(path, checkout):
            previous = paths.get(path)
            if previous is None:
                return False
            require((checkout["workspace_id"], checkout["repository_id"]) ==
                    (previous["checkout_id"], previous["repository_id"]),
                    "checkout_changed", "Restore the admitted checkout")
            return previous["project_ref"] not in current["projects"]

        report = self.discovery.discover(
            anchor, descriptor=Path(descriptor) if descriptor else None, source=source,
            inventory=inventory, folders=folders, jetbrains=self.settings.get("jetbrains"),
            active_paths=[Path(item["path"]) for item in current["projects"].values()],
            admitted=admitted, allowed=[Path(p) for p in self.settings.get("allowed", [])],
            admit=admit, confirm=confirm, dry_run=dry_run, initialize=self.initialize, load_project=self.load_project,
            check_root=check_root, returning=returning, preview_workspace=preview_snapshot,
            preview_inventory=preview_inventory,
            expected_batch=expected_batch, context={"window": self.index.window, "snapshot": baseline})
        require(report["workspace_id"] == current["workspace_id"],
                "window_conflict", "Check the workspace descriptor")
        report.update(window=self.index.window, generation=current["generation"])
        if dry_run:
            observed = {item["path"] for item in report["projects"]}
            if not report["issues"] and all(item["status"] != "pending" for item in report["projects"]):
                report["removals"] = sorted(item["alias"] for item in current["projects"].values()
                                            if item["path"] not in observed)
            else:
                report["removals"] = []
            return report
        ready = {}
        modules = current.get("modules", {}).copy()
        for item in report["projects"]:
            if item["status"] != "ready":
                continue
            path = Path(item["path"])
            if self.bound and self.check_registered and admitted.get(item["alias"]) != path:
                continue
            try:
                alias = item["alias"]
                old = paths.get(path)
                # Existing bindings were checked by check_root. No SQLite open for unchanged rows.
                database = old["database"] if old else self.open_project(path).store.evidence_scope()
                entry = {k: item[k] for k in ("path", "alias", "project_id", "repository_id", "linked")}
                entry.update(directory=self.identity(path), database=database, checkout_id=item["workspace_id"])
                ref = alias + "@" + canonical_digest({"scope": current["scope"], **entry})
                require(old is None or old["project_ref"] == ref, "project_remapped",
                        "A previous project binding cannot move")
                item["project_ref"] = ref
                ready[ref] = {**entry, "project_ref": ref, "registered": alias in self.registered}
                names = set(item["modules"])
                if not report["complete"] or source in {"registry", "jetbrains"}:
                    names.update(modules.get(ref, ()))
                if names:
                    modules[ref] = sorted(names)[:128]
                else:
                    modules.pop(ref, None)
            except (GovernanceError, OSError) as exc:
                item["status"] = getattr(exc, "code", "workspace_unavailable")
                report["complete"] = False
        generation = current.pop("generation")
        if report["complete"]:
            current["projects"] = {}
        current["projects"].update(ready)
        current["admitted"].update(ready)
        if modules or "modules" in current:
            current["modules"] = {ref: names for ref, names in modules.items() if ref in current["projects"]}
        require(len(current["admitted"]) <= 256, "inventory_limit", "Limit each window to 256 admissions")
        if source != "roots":
            current.update(source=source, inventory=str(inventory.absolute()) if inventory else None)
        self.check_config()
        report["generation"] = self.index.publish(generation, current, baseline=baseline, managed_from=managed_from)
        if report["admission_digest"] and admit is None and (
                report["generation"] != generation or canonical_digest({**current, "generation": generation}) != baseline):
            # The reviewed input also includes the module baseline.
            report["admission_digest"] = None
        return report

    def admitted(self, snapshot, ref):
        entry = snapshot["projects"].get(ref)
        require(entry and self._in_registry(entry), "project_not_in_window", "Select a project from this window")
        return entry

    def project(self, snapshot, ref):
        return self._verify(snapshot, self.admitted(snapshot, ref))

    def _verify(self, snapshot, entry):
        path = Path(entry["path"])
        self._registration(entry)
        if self.bound and self.check_registered:
            self.check_registered(entry["alias"], path)
        self.check(path)
        require(self.identity(path) == entry["directory"], "project_redirected", "Restore the project")
        self.check_binding(path, entry)
        allowed = [Path(p) for p in self.settings.get("allowed", [])]
        allowed.extend(self.registered.values())
        allowed.extend(Path(v["path"]) for v in snapshot["admitted"].values())
        require(self.discovery.checkout_identity(path, allowed) ==
                (entry["checkout_id"], entry["repository_id"]),
                "checkout_changed", "Restore the recorded Git directory and worktree association")
        return entry

    def local(self, snapshot, ref):
        project = self.project(snapshot, ref)
        return self.open_project(Path(project["path"]), project)
