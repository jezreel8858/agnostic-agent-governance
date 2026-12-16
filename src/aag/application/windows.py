"""Operator admission and per-window snapshots. Inventory never grants access."""

from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.domain.work import require


class Windows:
    def __init__(self, index, discovery, *, settings, registered, check, identity, check_binding,
                 open_project, initialize, load_project, check_config, anchor=None, check_registered=None):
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
        if self._bound_scope is not None:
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

    def inventory(self, current):
        projects, suspended = [], []
        for ref, project in current["projects"].items():
            if not self._in_registry(project):
                continue
            try:
                self.project(current, ref)
                item = {k: project[k] for k in ("project_ref", "project_id", "alias", "linked")}
                item["context"] = {"schema_version": "1", "window": self.index.window,
                                   "inventory_generation": current["generation"], "project_ref": ref}
                projects.append(item)
            except (OSError, GovernanceError) as exc:
                suspended.append({"alias": project["alias"], "reason": getattr(exc, "code", "workspace_unavailable")})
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

    def refresh(self, *, folders=None):
        """Publish authorized projects and describe any remaining operator decisions."""
        report = self.sync(source="roots" if folders is not None else None, folders=folders)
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
            if item["status"] == "needs_admission":
                result["candidates"].append({k: item[k] for k in ("alias", "path", "status")})
            elif item["status"] != "ready":
                reason = item.get("reason", item["status"])
                group = "outside_policy" if reason == "outside_discovery_policy" else "pending"
                result[group].append({"folder": Path(item["path"]).name[:64], "reason": reason})
        if result["candidates"]:
            roots = " --source roots --root PATH [--root PATH ...]" if folders is not None else ""
            result["operator_action"] = (
                "Operator only. With the same configuration and ecosystem, run "
                f"aag workspace sync --window={self.index.window}{roots} --dry-run, "
                "review paths, removals and diffs, then replace --dry-run with --admit DIGEST from that preview.")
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

    def sync(self, *, source=None, inventory=None, folders=None, dry_run=False, admit=None,
             preview_snapshot=None, preview_inventory=None, expected_batch=None):
        current = preview_snapshot if dry_run and preview_snapshot else self.selected()
        # A roots/list round trip can overlap an operator switching to a restricted inventory.
        if folders is not None:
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
        known = current["admitted"]
        paths = {Path(v["path"]): v for v in known.values()}
        admitted = {v["alias"]: p for p, v in paths.items()}
        for entry in known.values():
            self._registration(entry)
        admitted.update(self.registered)
        if self.bound and self.check_registered:
            admitted = {p["alias"]: Path(p["path"]) for p in current["projects"].values()
                        if self._in_registry(p)}

        def check_root(path):
            self.check(path)
            if path in paths:
                require(self.identity(path) == paths[path]["directory"],
                        "project_redirected", "Restore the admitted directory")
                self.check_binding(path, paths[path])

        report = self.discovery.discover(
            anchor, descriptor=Path(descriptor) if descriptor else None, source=source,
            inventory=inventory, folders=folders, jetbrains=self.settings.get("jetbrains"),
            admitted=admitted, allowed=[Path(p) for p in self.settings.get("allowed", [])],
            admit=admit, dry_run=dry_run, initialize=self.initialize, load_project=self.load_project,
            check_root=check_root, preview_workspace=preview_snapshot, preview_inventory=preview_inventory,
            expected_batch=expected_batch, context={"window": self.index.window, "scope": current["scope"],
                                            "generation": current["generation"],
                                            "active": sorted(current["projects"])})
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
            except (GovernanceError, OSError) as exc:
                item["status"] = getattr(exc, "code", "workspace_unavailable")
                report["complete"] = False
        generation = current.pop("generation")
        if report["complete"]:
            current["projects"] = {}
        current["projects"].update(ready)
        current["admitted"].update(ready)
        require(len(current["admitted"]) <= 256, "inventory_limit", "Limit each window to 256 admissions")
        if source != "roots":
            current.update(source=source, inventory=str(inventory.absolute()) if inventory else None)
        self.check_config()
        report["generation"] = self.index.publish(generation, current)
        if admit is None and report["generation"] != generation:
            # The just-published snapshot supersedes any digest based on the previous generation.
            report["admission_digest"] = None
        return report

    def project(self, snapshot, ref):
        entry = snapshot["projects"].get(ref)
        require(entry and self._in_registry(entry), "project_not_in_window", "Select a project from this window")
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
