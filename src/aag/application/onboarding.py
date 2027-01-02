"""Prepare one profile, with separate operator decisions for files and admission."""

import json
import re
from pathlib import Path

from aag.contracts.capabilities import GROUPS, groups
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.onboarding import remediation, selection_summary
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.work import require


def _result(action, status, run_id, paths, conflicts, **details):
    return validate("onboarding_result", {
        "schema_version": "1", "action": action, "status": status, "run_id": run_id,
        "changed": paths, "conflicts": conflicts, **details,
    })


class Onboarding:
    def __init__(self, options, *, files, paths, windows, selection, inspect, project, modules=None,
                 inventory, template, probe, raw, settings, readiness, configured_checks):
        self.modules = modules
        self.options = options
        self.files = files
        self.paths = paths
        self.windows = windows
        self.selection = selection
        self.inspect = inspect
        self.readiness = readiness
        self.configured_checks = configured_checks
        self.project = project
        self.inventory = inventory
        self.template = template
        self.probe = probe
        self.raw = raw
        self.settings = settings
        self.anchor = options["anchor"]
        self.action = options["action"]

    def run(self):
        o = self.options
        require(re.fullmatch("[a-z][a-z0-9_-]{0,47}", o["profile"]), "invalid_profile",
                "Use a short portable profile")
        if self.action == "windows":
            windows = self.windows(True, [])
            return validate("onboarding_windows", {
                "schema_version": "1", "action": "windows",
                "anchor_windows": windows.index.anchor_windows(self.anchor, windows.identity(self.anchor)),
            })
        if self.action in {"apply", "rollback"}:
            require(o.get("authorize"), "operator_authorization_required", "Obtain a separate operator decision")
        # Enabling modules would check the receipt being renewed. Keep the
        # current selection untouched until a separate, confirmed rebind.
        if o.get("renew_mcp_receipt"):
            require(self.modules is None, "mcp_renewal_selectors",
                    "Omit --module-profile, --module, --jira-mode and --jira-agent during renewal")
        if self.action == "rollback":
            with self.files.lock():
                require(self.files.read(self.paths.config_file) == self.raw,
                        "onboarding_changed", "Refresh settings")
                restored, conflicts = self.files.rollback(
                    o["run_id"], validate_restore=self.modules.validate_restore if self.modules else None,
                    native_only=bool(o.get("work_context")))
            details = {}
            if conflicts and self.files.has_module_changes():
                error = self.files.rollback_error or "rollback_conflict"
                if self.files.record["status"] == "applied":
                    details = dict(error=error, remediation="Preserve external edits and check the original receipt.")
                else:
                    details = self.modules.recovery(error)
                if error == "rollback_conflict":
                    details["remediation"] = ("Undo the most recent operation on these paths first. "
                                              "Preserve external edits and retry with the original run_id.")
            return _result("rollback", "incomplete" if conflicts else "rolled_back", o["run_id"],
                           restored, conflicts, **details)
        selection_path = self.paths.state / "onboarding-selections" / (self.files.binding + ".json")
        stored = self.files.read(selection_path)
        prior = json.loads(stored)["skills"] if stored else []
        selectors = sorted(o.get("skill") or prior)
        require(not prior or prior == selectors, "skill_selection_changed",
                "Audit and roll back the previous external selection before replacing it")
        if selectors:
            require(o["scope"] == "project", "skill_scope_conflict", "Select exact approvals for a project")
            self.files.add(selection_path, canonical_json({"skills": selectors}).encode(), "selection")
        with self.selection(selectors, snapshot=self.action != "apply") as external:
            plan = self._plan(external)
            if self.action == "inspect":
                return validate("onboarding_inspection", plan)
            if self.action == "verify":
                return self._verify(plan)
            unchanged = not plan["changes"] and not plan["admission_required"] and not self.replace_inventory
            if o.get("renew_mcp_receipt"):
                require(unchanged and not plan["conflicts"] and o["scope"] == "project"
                        and plan["mcp_check"]["status"] == "match"
                        and any(kind == "mcp" and data is not None for _, data, kind in self.projection.targets),
                        "mcp_renewal_blocked", "Review a normal project plan and verify the observed MCP entry")
                plan["renew_mcp_receipt"] = True
            plan["plan_digest"] = canonical_digest(plan)
            validate("onboarding_plan", plan)
            if self.action == "plan":
                return plan
            require(o["plan_digest"] == plan["plan_digest"], "onboarding_changed", "Review a new plan")
            require(not plan["conflicts"], "onboarding_blocked", "Resolve all reported conflicts")
            require(not plan["admission_required"] or o.get("admit"), "admission_required",
                    "Review the entire composition and authorize admission separately")
            if unchanged and not plan.get("renew_mcp_receipt"):
                return _result("apply", "unchanged", None, [], [], generation=plan["generation"])
            with self.files.lock(), self.files.publication(plan["changes"]):
                return self._apply(plan)

    def _preview(self):
        o = self.options
        source, inventory, roots = o["source"], o["inventory"], o["root"]
        require(not (roots and inventory) and (roots or not o["aliases"]), "ambiguous_inventory",
                "Use one explicit project selection")
        self.inspections = list(o["allow"])
        require(all(p.is_absolute() and ".." not in p.parts for p in self.inspections),
                "invalid_discovery_source", "Choose explicit absolute inspection limits")
        if roots and source != "roots":
            require(source in (None, "inventory"), "ambiguous_inventory", "Select an explicit inventory")
            roots = self.files.inventory_roots(roots)
            self.inspections.extend(roots)
        windows = self.windows(True, self.inspections)
        current, setup = windows.preview_setup(self.anchor)
        self.new_window = setup is not None
        self.anchor_windows = windows.index.anchor_windows(self.anchor, current["directory"])
        self.snapshot = current
        self.present = windows.inventory(current)
        if setup and setup["status"] == "would_create":
            data = "".join(line[1:] for line in setup["diff"].splitlines(keepends=True))
            self.files.add(Path(setup["descriptor"]), data.encode(), "descriptor")
        else:
            descriptor = current["descriptor"]
            self.files.read(Path(descriptor) if descriptor else self.anchor / ".aag" / "workspace.yaml")
        preview = None
        managed = False
        if roots and source != "roots":
            source = "inventory"
            previous = Path(current["inventory"]) if current["source"] == "inventory" else None
            inventory, preview, managed = self.inventory(roots, o["aliases"], self.paths.state, o["window"],
                                                         previous=previous, read=self.files.read)
            require(self.files.read(inventory) in (None, preview), "inventory_conflict",
                    "Restore the private inventory file")
            self.files.add(inventory, preview, "inventory")
        elif inventory:
            source = source or ("code-workspace" if inventory.suffix == ".code-workspace" else "inventory")
        elif source is None:
            source = current["source"]
        if inventory is None and source == current["source"] and current["inventory"]:
            inventory = Path(current["inventory"])
        if inventory and preview is None:
            self.files.read(inventory)
        self.sync = dict(source=source, inventory=inventory, folders=roots if source == "roots" else None)
        report = windows.sync(**self.sync, dry_run=True, preview_snapshot=current, preview_inventory=preview)
        self.report = report
        self.candidates = [Path(row["path"]) for row in report["projects"] if row["status"] != "pending"]
        if o.get("ecosystem"):
            require(all(windows.registered.get(row["alias"]) == Path(row["path"])
                        for row in report["projects"] if row["status"] != "pending"),
                    "project_not_in_window", "Select only projects registered in this ecosystem")
        self.manifests = []
        for row in report["projects"]:
            if row["status"] != "pending" and not row["manifest_digest"]:
                path = Path(row["path"]) / ".aag" / "project.yaml"
                self.files.add(path, self.template(row["alias"]), "project")
                self.manifests.append(path)
        changed_file = (str(inventory) if inventory else None) != current["inventory"]
        admission = bool(setup or self.manifests or report["removals"] or report["admission_digest"]
                         or source != current["source"] or (changed_file and not managed)
                         or set(self.candidates) != {Path(e["path"]) for e in current["projects"].values()})
        # A previous module selection can already exist on disk. It still has
        # to become the selected inventory under the reviewed plan.
        self.replace_inventory = changed_file and not admission
        return admission

    def _plan(self, external):
        o = self.options
        env, config, updated, args, tools, conflicts = self.inspect()
        self.command = env["executable"]
        self.args = args
        self.tools = tools
        require(self.files.read(self.paths.config_file) == self.raw, "onboarding_changed", "Refresh settings")
        self.files.add(self.paths.config_file, config, "configuration")
        admission = self._preview()
        report = self.report
        readiness = self.readiness([self.anchor, *self.candidates], proposed=o.get("worktree_dir"))
        if o.get("worktree_dir") and readiness["worktree_check"]["write_access"] != "estimated":
            conflicts.append("worktree_destination_blocked")
        diagnostics = []
        if readiness["worktree_dir"] != "configured":
            diagnostics.append("worktree_dir_" + readiness["worktree_dir"])
        if not readiness["git_available"]:
            diagnostics.append("git_unavailable")
        if not env["path_matches"]:
            diagnostics.append("shell_path_differs")
        if not env["mcp"]:
            diagnostics.append("mcp_extra_missing")
        if self.raw is None:
            diagnostics.append("configuration_missing")
        if groups(self.settings) != groups(updated):
            diagnostics.append("mcp_capabilities_missing")
        if self.new_window:
            diagnostics.append("window_missing")
        if self.replace_inventory:
            diagnostics.append("inventory_update")
        if self.present["suspended"]:
            conflicts.append("project_suspended")
        if report["issues"] or any(p["status"] == "pending" for p in report["projects"]):
            conflicts.append("inventory_incomplete")
        home = o.get("user_home") or Path.home()
        self.projection = self.project(
            host=o["host"], scope=o["scope"], workspace=self.anchor, home=home,
            skills_dir=o["skills_dir"], instructions_file=o["instructions_file"], mcp_file=o["mcp_file"],
            saved_instructions=self.files.profile_instructions,
            owned_instructions=self.files.owned_instructions,
            tracks_instructions=self.files.tracks,
            command=self.command, args=args, read=self.files.read, owned=self.files.owned,
            profile=o["profile"], external=external, tools=tools, mcp_surface=o.get("mcp_surface"))
        host = self.projection
        host.assisted.update(host.instruction_check)
        conflicts.extend(host.conflicts)
        diagnostics.extend(host.diagnostics)
        for path, content, kind in host.targets:
            require(not path.is_relative_to(self.paths.state), "onboarding_collision",
                    "Keep host files separate from runtime state")
            if o["scope"] == "user" or kind == "mcp":
                require(not any(path.is_relative_to(p) for p in self.candidates + [self.anchor]),
                        "private_path_in_workspace", "Choose a personal location outside all projects")
            else:
                require(path.is_relative_to(self.anchor), "invalid_project_destination",
                        "Keep project projections in the selected checkout")
            self.files.add(path, content, kind)
        module_info = {}
        if intent := o.get("intent"):
            module_info["intent"] = intent
            if intent == "parallel":
                if self.raw is None or "tasks" not in groups(self.settings):
                    diagnostics.append("tasks_missing")
                name = o.get("check")
                checks = self.configured_checks()
                module_info["focal_check"] = {"name": name, "configured": name in checks}
                if not name or name not in checks:
                    diagnostics.append("focal_check_missing")
        if self.modules:
            profile = o.get("module_profile") or ("custom" if o.get("module") else None)
            preview = self.modules.stage("enable", profile=profile, selectors=o.get("module") or [],
                                         jira_mode=o.get("jira_mode"), jira_agent=o.get("jira_agent"))
            conflicts.extend(preview["conflicts"])
            module_info["modules"] = {k: preview[k] for k in
                                      ("source", "profile", "selection_digest", "enabled", "missing",
                                       "work_item_mode")}
            if "work_items" in preview:
                module_info["modules"]["work_items"] = preview["work_items"]
        self.files.track_profile(unobserved_mcp=not any(kind == "mcp" for _, _, kind in host.targets),
                                 instructions_home=host.instructions_home,
                                 instructions_confirmed=o["instructions_file"] is not None,
                                 mcp_entry=host.mcp_check["entry"])
        changes = self.files.changes()
        basic = env["available"] and self.raw is not None and not conflicts and config == self.raw
        inventory = bool(not admission and not self.replace_inventory and self.present["projects"] and not conflicts)
        capabilities = groups(self.settings)
        readiness.update(
            initialization="verified" if basic else "not_verified",
            mcp="not_verified", project_selection="verified" if inventory else "not_verified",
            planning="configured" if basic and inventory and "collaboration" in capabilities else "not_verified",
            worktree_implementation=("blocked" if readiness["worktree_dir"] != "configured"
                                     or not readiness["git_available"] else
                                     "configured" if basic and inventory else "not_verified"),
            parallel_coordination=("configured" if inventory and readiness["coordination_index"]
                                   and "parallel" in capabilities else "not_verified"),
        )
        for row in changes:
            if row["kind"] in {"skill", "reference", "instructions", "mcp", "agent", "selection"}:
                missing = row["before"] is None and row["kind"] != "selection"
                diagnostics.append(row["kind"] + ("_missing" if missing else "_update"))
        return {
            "schema_version": "1", "action": "inspect" if self.action == "inspect" else "plan",
            "host": o["host"], "profile": o["profile"], "scope": o["scope"],
            "anchor": str(self.anchor), "window": o["window"], "ecosystem": o.get("ecosystem"),
            "environment": env, "configuration": self.paths.to_dict(), "capabilities": groups(updated),
            "current_capabilities": groups(self.settings), "skills": host.skills, "assisted": host.assisted,
            "parallel_tools": list(GROUPS["parallel"]), "mcp_check": host.mcp_check,
            "mcp_proposal": host.mcp_proposal if env["executable_digest"] else None,
            "selection": selection_summary(report, {p["path"] for p in self.snapshot["projects"].values()},
                                           self.anchor_windows, not self.new_window),
            "source": report["source"], "generation": 0 if self.new_window else self.snapshot["generation"],
            "projects": report["projects"], "suspended": self.present["suspended"],
            "issues": report["issues"], "removals": report["removals"], "admission_required": admission,
            "admission_digest": report["admission_digest"], "changes": changes,
            "conflicts": sorted(set(conflicts)), "diagnostics": sorted(set(diagnostics)),
            "readiness": readiness,
            "remediation": remediation(conflicts + diagnostics + report["issues"]),
            "inputs_digest": self.files.fingerprint(self.snapshot, self.inspections),
            "files_read": len(self.files.reads), **module_info,
        }

    def _publish(self):
        windows = self.windows(False, self.inspections)
        if self.new_window:
            require(not windows.index.snapshot()["generation"], "inventory_conflict", "Review the new window")
            windows.setup(self.anchor)
        require(windows.selected() == self.snapshot, "inventory_conflict", "Review a new inventory")
        batch = (self.report["projects"], self.report["issues"])
        synced = windows.sync(**self.sync, admit=self.report["admission_digest"],
                              confirm=self.report["selection_digest"], expected_batch=batch,
                              managed_from=self.snapshot["inventory"] if self.replace_inventory else None)
        current = windows.selected()
        inventory = windows.inventory(current)
        require(synced["complete"] and not inventory["suspended"]
                and synced["generation"] == inventory["generation"]
                and set(self.candidates) == {Path(e["path"]) for e in current["projects"].values()},
                "inventory_incomplete", "Inspect workspace status and preview remaining changes")
        return inventory["generation"]

    def _apply(self, plan):
        if self.modules:
            self.modules.check_pending()
            self.modules.recheck()
        self.files.recheck()
        run_id = self.files.start(plan["plan_digest"], mcp_surface=plan["mcp_check"].get("surface"),
                                  mcp_tools=self.tools)
        changed = []
        generation = plan["generation"]
        try:
            for row in plan["changes"]:
                if row["kind"] == "project":
                    continue  # Only workspace sync may initialize an admitted project.
                self.files.write(row)
                changed.append(row["path"])
            if plan["admission_required"] or self.replace_inventory:
                generation = self._publish()
                changed.extend(map(str, self.manifests))
            self.files.verify_targets()
            self.files.finish("applied")
        except (OSError, ValueError, RuntimeError) as exc:
            error = getattr(exc, "code", "write_failed")
            details = self.modules.recovery(error) if self.modules else {}
            return _result("apply", "incomplete", run_id, changed, [error], generation=generation, **details)
        return _result("apply", "applied", run_id, changed, [], generation=generation)

    def _verify(self, plan):
        env = plan["environment"]
        changes = {row["kind"] for row in plan["changes"]}
        host = self.projection
        diagnostics = plan["diagnostics"]
        conflicts = plan["conflicts"]
        raw = self.options.get("client_tools")
        client = [name.strip() for name in raw.split(",")] if raw else []
        require(all(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name) for name in client)
                and len(client) == len(set(client)) and len(client) <= 256,
                "invalid_client_catalog", "List distinct tool names from only the selected server")
        catalog = {
            "expected": sorted(self.tools), "probed": None, "server_version": None,
            "client": sorted(client) if raw is not None else None,
            "client_version": self.options.get("client_version"), "source": "not_verified",
            "missing": None, "unexpected": None, "comparison": "NOT_VERIFIED",
        }
        if raw is not None:
            missing = sorted(set(self.tools) - set(client))
            unexpected = sorted(set(client) - set(self.tools))
            catalog.update(source="operator_report", missing=missing, unexpected=unexpected,
                           comparison="mismatch" if missing or unexpected else "match")
            if missing or unexpected:
                diagnostics.append("client_catalog_mismatch")
        kinds = {kind for _, _, kind in host.targets}
        collisions = any(code.startswith(("skill_", "reference_", "external_skill_")) for code in host.conflicts)
        verified = "skill" in kinds and not changes.intersection({"skill", "reference"}) and not collisions
        inventory = not (plan["admission_required"] or self.replace_inventory or plan["suspended"] or plan["issues"])
        evidence = {
            "executable": env["available"] and "executable_mismatch" not in conflicts,
            "configuration": "configuration" not in changes,
            "skills": "verified" if verified else "conflict" if collisions else "not_verified",
            "discovery": "configured" if verified else "not_verified", "load_observed": "not_verified",
            "instructions": "instructions" in kinds - changes,
            "mcp_configured": host.mcp_check["status"] == "match",
            "client_discovery": "not_verified", "provenance": "not_verified",
            "native_skills": {name: "not_verified" for name in host.skills},
            "inventory": bool(inventory and self.present["projects"]),
            "transport": "not_verified", "host_call": "not_verified", "new_chat": "not_verified",
        }
        if (self.probe and not conflicts and evidence["executable"] and env["mcp"]
                and evidence["inventory"] and evidence["configuration"]):
            try:
                reply = self.probe(self.command, self.args)
                catalog.update(probed=sorted(reply["tools"]), server_version=reply.get("server_version"))
                actual = reply["inventory"]
                require(set(reply["tools"]) == set(self.tools)
                        and actual["window"] == plan["window"] and actual["generation"] == plan["generation"]
                        and actual["workspace_id"] == self.present["workspace_id"]
                        and actual["projects"] == self.present["projects"] and not actual["suspended"],
                        "inventory_conflict", "Refresh once and confirm the selected identity")
                evidence.update(transport="verified", calls=reply["calls"], duration_ns=reply["duration_ns"])
            except (GovernanceError, ImportError, OSError, KeyError) as exc:
                conflicts.append(getattr(exc, "code", "mcp_probe_failed"))
        complete = all((evidence["executable"], evidence["configuration"], evidence["inventory"],
                        evidence["instructions"], evidence["mcp_configured"], verified, env["mcp"],
                        not changes.intersection({"selection", "agent"}),
                        not self.probe or evidence["transport"] == "verified", not conflicts,
                        catalog["comparison"] != "mismatch"))
        readiness = {**plan["readiness"], "mcp": evidence["transport"]}
        return validate("onboarding_verification", {
            "schema_version": "1", "action": "verify", "status": "verified" if complete else "incomplete",
            "evidence": evidence, "diagnostics": diagnostics, "conflicts": conflicts, "readiness": readiness,
            "catalog": catalog,
            "remediation": remediation(conflicts + diagnostics + plan["issues"]),
            "changes": plan["changes"], "assisted": host.assisted, "mcp_check": host.mcp_check,
        })
