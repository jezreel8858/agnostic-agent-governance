"""Operator selection and on-demand reads share a resolver, never a tool dispatcher."""

import json
import re
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.modules import PROFILES, closure, render_prompt, resolve, select
from aag.domain.serialization import canonical_digest, canonical_json, json_copy
from aag.domain.work import require

_GUIDES = {"off": (), "read": ("jira-reading",),
           "draft": ("jira-reading", "jira-writing-patterns"),
           "publish": ("jira-reading", "jira-writing-patterns", "jira-writing")}


def _mode(selected, enabled):
    # A module, alias or projection cannot activate a connection. Retain the
    # operator's explicit ceiling only with the original official resources.
    return selected if selected in _GUIDES and all(
        enabled.get(key) == "aag-jira/" + key for key in _GUIDES[selected]) else "off"


def work_item_mode(report):
    if report.get("source") != "project" or "next_offset" in report:
        return "off"
    return _mode(report.get("work_item_mode"), {row["id"]: row["reference"] for row in report["enabled"]})


def _select_jira(state, mode, agents, indexes):
    require(mode in _GUIDES and set(agents) <= {"reader", "publisher"}
            and (not agents or mode != "off") and ("publisher" not in agents or mode == "publish"),
            "module_profile", "Choose a compatible Jira mode and optional specialists")
    state["selected"] = [r for r in state["selected"] if not r.startswith("aag-jira/")]
    targets = ["aag-jira/" + key for key in _GUIDES[mode]]
    targets += ["aag-jira/aag-jira-" + name for name in agents]
    state["selected"] = select(state["selected"], "enable", None, targets, indexes)
    state["work_item_mode"] = mode
    return targets


def _empty():
    return dict(schema_version="1", profile="essential", imports={}, selected=[], replacements={}, hosts=[])


def _selection_digest(state):
    # Native pointers remember the selection at publication. Their receipts are
    # derived from that selection and do not change the choices themselves.
    return canonical_digest({k: v for k, v in state.items() if k != "agent_selections"})


class Modules:
    def __init__(self, *, workspace, scope, files, paths, official, installed, acquire,
                 project, capabilities, capability_scope, allowed, refresh, preview_work_items=None,
                 agent_server=None):
        self.workspace = workspace
        self.scope = scope
        self.files = files
        self.paths = paths
        self.official = official
        self.installed = installed
        self.acquire = acquire
        self.project = project
        self.agent_server = agent_server
        self.capabilities = capabilities
        self.capability_scope = capability_scope
        self.allowed = allowed
        self.refresh = refresh
        self.preview_work_items = preview_work_items
        self.libraries = {}
        self.failures = {}
        self.checked = []
        self.inspected = set()

    def _state(self, restored=None):
        for level in (("project", "user") if self.scope != "user" else ("user",)):
            path = self.paths[level]
            data = restored[path] if restored and path in restored else self.files.read(path)
            if data:
                return json.loads(data), level
        return _empty(), "default"

    def _catalog(self, state, names=None):
        for name in sorted(names if names is not None else set(self.official) | state["imports"].keys()):
            try:
                self.libraries[name] = self.installed(name, state["imports"])
            except (GovernanceError, OSError) as exc:
                self.failures[name] = getattr(exc, "code", "module_missing")
        return {name: lib.resources for name, lib in self.libraries.items()}

    def _approved(self, state, name):
        if self.allowed is not None and name not in self.allowed:
            return False
        if name in self.official:
            return True
        entry = state["imports"][name]
        if entry.get("inherited"):
            personal = self.files.read(self.paths["user"])
            parent = json.loads(personal)["imports"].get(name) if personal else None
            return bool(parent and parent["approved"] and parent["digest"] == entry["digest"]
                        and parent["root"] == entry["root"])
        return entry["approved"]

    def _load(self, state, ref):
        name, key = ref.split("/")
        require(self._approved(state, name), "module_not_approved", "Review and approve this exact digest")
        library = self.libraries[name]
        body = None
        for dep in closure(library.resources, [key]):
            checked = library.body(dep)
            if dep == key:
                body = checked
        self.checked.append((name, key, library.digest))
        return body

    def recheck(self):
        self.refresh()
        verified = {}
        for name, key, digest in self.checked:
            if name not in verified:
                library = self.libraries[name]
                verified[name] = self.acquire(library.root, name=name, expected=digest)
            fresh = verified[name]
            if name in self.inspected:
                if fresh is not None:
                    fresh.inspect()
                    verified[name] = None
                continue
            for dep in closure(fresh.resources, [key]):
                fresh.body(dep)

    def read(self, resource=None, values=None, *, doctor=False, binding=None, expected=None, offset=0):
        state, source = self._state()
        # MCP rechecks the selected indexes for the same catalog on pages and
        # body reads. Only the requested resource and its dependencies load bodies.
        names = None
        if binding:
            names = set(state.get("pins", {}))
        elif resource in state.get("resolved", {}):
            token = state["resolved"][resource]
            name = token.partition("/")[0]
            names = {name} | {dest.partition("/")[0] for ref, dest in state["replacements"].items()
                              if ref.partition("/")[0] == name}
        indexes = self._catalog(state, names)
        enabled = {}
        for token in state["selected"]:
            name = token.partition("/")[0]
            if name not in indexes:
                continue
            try:
                require(state["pins"][name] == self.libraries[name].digest,
                        "module_changed", "Review and refresh the installed version")
                require(self._approved(state, name), "module_not_approved", "Review the module")
                entries, missing = resolve(state["selected"], indexes, state["replacements"],
                                           self.allowed, self.capabilities, roots=[token])
                for target in {state["replacements"][r] for r in entries.values() if r in state["replacements"]}:
                    dest = target.partition("/")[0]
                    require(state["pins"][dest] == self.libraries[dest].digest,
                            "module_changed", "Refresh the replacement target")
                require(all(state["resolved"].get(k) == v for k, v in entries.items()),
                        "module_collision", "Refresh the approved selection")
                require(not missing, "module_capability_missing", "Check operator capabilities")
                require(all(enabled.get(k, v) == v for k, v in entries.items()),
                        "module_collision", "Disable conflicting entries")
                enabled.update(entries)
            except GovernanceError as exc:
                self.failures[name] = exc.code
        digest = _selection_digest(state)
        # Inherited approvals can change the ordered catalog without changing
        # the project's persisted selection or its native projection stamps.
        selection = digest
        if binding:
            selection = canonical_digest({"selection": digest, "binding": binding, "enabled": enabled})
        if expected is not None:
            require(expected == selection, "module_selection_changed", "Refresh the selection in this connection")
        report = dict(schema_version="1", authority="guidance_only", profile=state["profile"],
                      source=source, selection_digest=digest, selection=selection,
                      failures=self.failures, loaded=[], host_loading="unknown")
        if not binding:
            report["capability_scope"] = self.capability_scope
            report["work_item_mode"] = _mode(state.get("work_item_mode"), enabled) if source == "project" else "off"
        if resource in self.libraries and not binding:
            return dict(report, manifest=self.libraries[resource].manifest)
        if resource:
            require(resource in enabled, "module_disabled", "List enabled resources for this scope")
            ref = enabled[resource]
            name, key = ref.split("/")
            body = self._load(state, ref)
            report.update(resource=resource, reference=ref, body=body,
                          metadata=indexes[name][key], loaded=[ref])
            if resource in state.get("agent_selections", {}):
                report["projection_digest"] = state["agent_selections"][resource]
            if values is not None:
                require(body["kind"] == "prompt", "module_parameters", "Select a prompt")
                report["text"] = render_prompt(body, values)
            self.files.recheck()
            self.refresh()
            return report
        require(values is None, "module_parameters", "Select a prompt")
        report["enabled"] = [
            dict(id=alias, reference=ref, **{k: indexes[ref.split("/")[0]][ref.split("/")[1]][k]
                                          for k in ("kind", "responsibility", "version")})
            for alias, ref in sorted(enabled.items())]
        report["installed"] = [
            {"id": name, "digest": lib.digest, "approved": self._approved(state, name),
             **{k: lib.manifest[k] for k in ("origin", "version", "revision")}}
            for name, lib in self.libraries.items()]
        if binding:
            require(0 <= offset <= len(enabled) and (not offset or expected),
                    "module_page", "Use the returned selection and next_offset")
            report["total"] = len(enabled)
            report["next_offset"] = offset + 32 if offset + 32 < len(enabled) else None
            report["enabled"] = report["enabled"][offset:offset + 32]
            report["installed"] = [v for v in report["installed"] if any(
                ref.startswith(v["id"] + "/") for ref in enabled.values())]
        if not binding:
            report["available"] = {k: sorted(v) for k, v in indexes.items()}
            report["profiles"] = PROFILES
            report["hosts"] = self._profiles(state, state, enabled, stage=False)
        if doctor:
            pending = self.files.pending(self.paths[self.scope or "project"])
            if pending:
                report.update(status="incomplete", pending=pending, remediation=self._guidance())
            for name, lib in self.libraries.items():
                try:
                    lib.inspect()
                except (GovernanceError, OSError) as exc:
                    self.failures[name] = getattr(exc, "code", "module_missing")
        return report

    def _projection(self, state, host, key, ref, stamp):
        name, resource = ref.split("/")
        library = self.libraries[name]
        role = None
        if (self.official.get(name) == library.digest and resource == key
                and state["pins"].get(name) == library.digest):
            role = library.resources[resource]["responsibility"]
        binding = state.get("agent_server", {})
        server = binding.get("server") if binding.get("host") == host else None
        return self.project(self.workspace, host, key, ref, library.manifest["version"],
                            stamp, role=role, resource_version=library.resources[resource]["version"],
                            server=server)

    def _profiles(self, before, state, enabled, *, stage, retained=()):
        rows, desired = [], {}
        previous = set(before.get("native", []))
        stamps = state.get("agent_selections", {})
        digest = _selection_digest(state)
        for host in state["hosts"]:
            for key, ref in sorted(enabled.items()):
                if key in retained:
                    continue  # Do not repair or regenerate an unrelated projection.
                name, resource = ref.split("/")
                library = self.libraries[name]
                if library.resources[resource]["kind"] != "agent":
                    continue
                stamp = stamps.get(key, digest)
                path, data = self._projection(state, host, key, ref, stamp)
                if path in desired and data != desired[path]:
                    require(not stage, "module_host_conflict", "Select compatible hosts or use --portable")
                    # A formerly shared profile can now have different filters. Keep doctor usable.
                    self.failures.setdefault(name, "module_host_conflict")
                binding = state.get("agent_server", {})
                desired[path] = data
                current = self.files.read(path)
                rows.append(dict(host=host, id=key, path=str(path), generated=True, projection_digest=stamp,
                                 installed=current == data, discovered="unknown", invoked="unknown",
                                 tools="unknown", permissions="unknown", skills="unknown", mcp="unknown",
                                 delegation="unknown", host_version="unknown"))
                rows[-1]["mcp_binding"] = binding if binding.get("host") == host else {"status": "unbound"}
        if stage:
            for old in sorted(previous - set(state["native"])):
                desired[self.workspace / old] = None
            for path, data in desired.items():
                existing = self.files.read(path)
                require(existing is None or self.files.owned(path, kind="agent"),
                        "module_file_conflict", f"Keep local edits or reconcile the installed profile at {path}")
                self.files.add(path, data, "agent")
        return rows

    def _same_projection(self, before, host, key, ref, previous):
        # Compare the actual publication, not a second rendering with today's adapter.
        if before.get("resolved", {}).get(key) != ref:
            return False
        stamp = before.get("agent_selections", {}).get(key, previous)
        path, expected = self._projection(before, host, key, ref, stamp)
        return (str(path.relative_to(self.workspace)) in before.get("native", ())
                and self.files.read(path) == expected)

    def _resolve_change(self, before, state, indexes, requested, *, select_hosts):
        # Dependencies are local. Carry untouched groups from the approved snapshot
        # so even a missing manifest cannot block withdrawal of another library.
        selected = state["selected"]
        changed = set(before["selected"]) ^ set(selected)
        groups = {r.partition("/")[0] for r in changed | requested}
        prior = before.get("resolved", {})
        retained = {k: v for k, v in prior.items() if v.partition("/")[0] not in groups}
        roots = [r for r in selected if r.partition("/")[0] in groups]
        # Compute names before checking capabilities. Removing a root can expose
        # a dependency under a new alias, which must pass the activation checks.
        rebuilt, _ = resolve(selected, indexes, state["replacements"], None, set(), roots=roots)
        require(not (rebuilt.keys() & retained.keys()), "module_collision", "Resolve conflicting IDs")
        enabled = dict(sorted((retained | rebuilt).items()))
        require(len(enabled) <= 256, "module_limit", "Choose a smaller selection")
        require(not enabled.keys() & (self.official.keys() | state["imports"].keys()), "module_collision",
                "Module names cannot shadow individual resources")
        requested.update(v for k, v in rebuilt.items() if prior.get(k) != v)
        # Explicit reselection also migrates obsolete filters for the same host and path.
        rebind = state.get("agent_server") != before.get("agent_server")
        if state["hosts"] and (select_hosts or rebind):
            previous = _selection_digest(before)
            for key, ref in enabled.items():
                name, resource = ref.split("/")
                if name in indexes and indexes[name][resource]["kind"] != "agent":
                    continue
                require(name in indexes, "module_unavailable", "Restore the index to identify native agents")
                if rebind or any(not self._same_projection(before, host, key, ref, previous)
                                 for host in state["hosts"]):
                    requested.add(ref)
        active, missing = resolve(selected, indexes, state["replacements"], self.allowed, self.capabilities,
                                  roots=sorted(requested))
        for ref in sorted(requested):
            self._load(state, ref)
        retained = {k: v for k, v in enabled.items() if k not in active}
        pins = {}
        for key, ref in enabled.items():
            for token in {ref, state["replacements"].get(ref, ref)}:
                name = token.partition("/")[0]
                pin = before["pins"][name] if key in retained else self.libraries[name].digest
                require(pins.setdefault(name, pin) == pin, "module_changed", "Review the shared dependency")
        state.update(resolved=enabled, pins=pins)
        return retained, missing

    def _native(self, before, state, retained, *, activating):
        paths, stamps, templates = set(), {}, {}
        prior = before.get("native", [])
        previous = _selection_digest(before)
        for host in state["hosts"]:
            for key, ref in state["resolved"].items():
                path, template = self.project(self.workspace, host, key, ref, "", "")
                relative = str(path.relative_to(self.workspace))
                if key in retained:
                    if relative not in prior:
                        continue
                    if activating:
                        require(templates.setdefault(path, template) == template, "module_host_conflict",
                                "Select compatible hosts or use --portable")
                    stamps[key] = before.get("agent_selections", {}).get(key, previous)
                else:
                    name, resource = ref.split("/")
                    if self.libraries[name].resources[resource]["kind"] != "agent":
                        continue
                    if (relative in prior and before.get("agent_server") == state.get("agent_server")
                            and before["pins"].get(name) == state["pins"][name]
                            and self._same_projection(before, host, key, ref, previous)):
                        stamps[key] = before.get("agent_selections", {}).get(key, previous)
                paths.add(relative)
        state["native"] = sorted(paths)
        # Keep pre-existing files byte-for-byte when a different library changes.
        state.pop("agent_selections", None)
        digest = _selection_digest(state)
        older = {k: v for k, v in stamps.items() if v != digest}
        if older:
            state["agent_selections"] = older
        return self._profiles(before, state, state["resolved"], stage=True, retained=retained)

    def stage(self, action, *, profile=None, selectors=(), replace=None, host=None,
               source=None, module=None, digest=None, jira_mode=None, jira_agent=None, mcp_run=None):
        before, origin = self._state()
        state = json_copy(before)
        # Approval and installation are local decisions. A project starts with a
        # snapshot of the current personal selection on first explicit override.
        if origin != self.scope:
            state.update(hosts=[], native=[])
            state.pop("work_item_mode", None)
            for entry in state["imports"].values():
                entry["inherited"] = True
        imports = state["imports"]
        inspection = None
        if action in {"import", "update"}:
            require(source and Path(source).is_absolute(), "module_source", "Choose a local absolute directory")
            lib = self.acquire(Path(source))
            inspection = {"manifest": lib.manifest, "bodies": lib.inspect(), "digest": lib.digest}
            module = lib.name
            require((action == "update") == (module in imports), "module_collision",
                    "Use update for installed identities")
            require(len(imports) < 16 or module in imports, "module_limit", "Remove unused libraries")
            imports[module] = dict(root=str(lib.root), digest=lib.digest, approved=False)
            self.libraries[module] = lib
            self.checked.extend((module, key, lib.digest) for key in lib.resources)
        if action in {"approve", "revoke", "remove"}:
            require(module in imports, "module_unavailable", "Select a private installation")
            if action == "approve":
                require(imports[module]["digest"] == digest, "module_digest", "Approve the exact inspected digest")
                imports[module].pop("inherited", None)
                imports[module]["approved"] = True
            elif action == "revoke":
                imports[module].pop("inherited", None)
                imports[module]["approved"] = False
            else:
                del imports[module]
        if action in {"revoke", "remove", "update"}:
            state["selected"] = [r for r in state["selected"] if r.split("/")[0] != module]
        indexes = self._catalog(state)
        if action in {"import", "update", "approve"}:
            self.inspected.add(module)
            others = {key for name, rows in indexes.items() if name != module for key in rows}
            if module in indexes:
                require(module not in others and not set(indexes[module]).intersection(others | set(indexes))
                        and all(not key.startswith("aag-") for key in indexes[module]),
                        "module_collision", "Use distinct private IDs and an explicit replacement")
        if action == "approve":
            require(module in indexes, "module_changed", "Inspect the changed source")
            lib = self.libraries[module]
            inspection = {"manifest": lib.manifest, "bodies": lib.inspect(), "digest": lib.digest}
            self.checked.extend((module, key, lib.digest) for key in lib.resources)
        if action in {"enable", "disable"}:
            if profile:
                require(profile in PROFILES and action == "enable" and (profile == "custom" or not selectors),
                        "module_profile", "Use custom for individual choices")
                state["replacements"] = {}
                state.pop("work_item_mode", None)
            for key in selectors:
                if action == "disable" and key.split("/")[0] not in indexes:
                    require(any(r == key or r.startswith(key + "/") for r in state["selected"]),
                            "module_reference", "Disable an installed module or existing selection")
                    state["selected"] = [r for r in state["selected"] if not (r == key or r.startswith(key + "/"))]
            state["selected"] = select(state["selected"], action, profile,
                                       [k for k in selectors if action != "disable" or k.split("/")[0] in indexes],
                                       indexes)
            state["profile"] = profile or "custom"
            if replace:
                require(action == "enable" and len(selectors) == 1 and selectors[0].count("/") == 1
                        and replace.count("/") == 1, "module_replacement", "Use one source and one target")
                if replace in state["selected"]:
                    state["selected"].remove(replace)
                state["replacements"][selectors[0]] = replace
        if jira_mode is not None or jira_agent:
            require(action == "enable" and not replace and not any(
                r.partition("/")[0] == "aag-jira" for r in selectors), "module_profile",
                "Use one Jira mode instead of manual Jira selectors")
            selectors = [*selectors, *_select_jira(state, jira_mode, jira_agent or (), indexes)]
        state["replacements"] = {k: v for k, v in state["replacements"].items() if k in state["selected"]}
        if host is not None:
            require(self.scope == "project", "module_scope", "Install native profiles in the selected project")
            state["hosts"] = sorted(set(host))
        if mcp_run is not None:
            require(action == "enable" and self.scope == "project" and state["hosts"],
                    "module_mcp_binding", "Select the matching host and project or use --portable")
            state["agent_server"] = self.agent_server(state["hosts"], mcp_run)
        if state.get("agent_server", {}).get("host") not in state["hosts"]:
            state.pop("agent_server", None)
        activating = action in {"enable", "approve"}
        if "agent_server" in state and activating:
            self._check_server(state)
        requested = set()
        if action == "enable":
            requested = {r for r in state["selected"] if profile or r in selectors or r.partition("/")[0] in selectors}
        if action == "approve":
            requested.update(r for r in state["selected"] if r.partition("/")[0] == module)
        retained, missing = self._resolve_change(before, state, indexes, requested, select_hosts=host is not None)
        # Personal guidance is portable. A connection must be selected in
        # this project, including after copying a user's initial selection.
        mode = _mode(state.get("work_item_mode"), state["resolved"]) if self.scope == "project" else "off"
        if mode == "off":
            state.pop("work_item_mode", None)
        hosts = self._native(before if origin == self.scope else {}, state, retained, activating=activating)
        # Removing an override can publish a dependency under its original name.
        # Check its binding too, without blocking a withdrawal-only change.
        if not activating and hosts and "agent_server" in state:
            self._check_server(state)
        self.files.add(self.paths[self.scope], canonical_json(state).encode(), "selection")
        conflicts = ["module_capability_missing"] if missing else []
        pending = self.files.pending(self.paths[self.scope], touched=self.files.targets)
        if pending:
            conflicts.append("module_recovery_required")
        preview = {}
        if jira_mode is not None and self.preview_work_items:
            preview["work_items"] = self.preview_work_items(mode)
            if self.scope == "user" and jira_mode != "off":
                preview["work_items"]["limitation"] = (
                    "O escopo pessoal só seleciona orientações. Ative a conexão com --scope project."
                )
        return dict(profile=state["profile"], source=self.scope, previous=origin, enabled=state["resolved"],
                    work_item_mode=mode, **preview,
                    capabilities=sorted(self.capabilities), capability_scope=self.capability_scope, allowed=self.allowed,
                    selection_digest=_selection_digest(state), missing=missing, hosts=hosts,
                    retained=sorted(retained), failures=self.failures,
                    conflicts=conflicts, inspection=inspection,
                    **({"pending": pending, "remediation": self._guidance()} if pending else {}),
                    modules={name: dict(version=lib.manifest["version"], origin=lib.manifest["origin"],
                                        digest=lib.digest) for name, lib in self.libraries.items()},
                    affected=sorted(set(before["selected"]) ^ set(state["selected"])))

    def rollback_preview(self, run_id):
        snapshot, report = {}, {"run_id": run_id}

        def describe(selections, agents):
            if self.paths[self.scope] in selections or agents:
                state, source = self._state(selections)
                report["effective"] = dict(source=source, profile=state["profile"],
                                           work_item_mode=(_mode(state.get("work_item_mode"),
                                                                 state.get("resolved", {}))
                                                           if source == "project" else "off"),
                                           identity=self.paths[source].stem if source != "default" else None,
                                           selection_digest=_selection_digest(state),
                                           enabled=state.get("resolved", {}))

        _, conflicts = self.files.rollback(run_id, preview=snapshot, validate_restore=describe)
        pending = self.files.pending(self.paths[self.scope], touched=snapshot, rollback=True)
        if pending:
            conflicts.append("module_recovery_required")
            report.update(pending=pending, remediation=self._guidance())
        report.update(conflicts=conflicts, restore={str(k): v[0] for k, v in snapshot.items()})
        return report

    def _check_server(self, state):
        binding = state["agent_server"]
        require({"parallel", "modules"} <= self.capabilities, "module_capability_missing",
                "Confirm workspace_inventory and module_read or use --portable")
        require(self.agent_server(state["hosts"], binding["run_id"]) == binding, "module_mcp_binding",
                "Review the host installation or use --portable")

    def validate_restore(self, selections, agents):
        """Recheck only approvals, resources and native files that would become active again."""
        path = self.paths[self.scope]
        if path not in selections and not agents:
            return
        touched = {Path(row["path"]) for row in self.files.record["files"] if not row.get("restored")}
        require(not self.files.pending(path, touched=touched, rollback=True),
                "module_recovery_required", self._guidance())
        current, origin = self._state()
        state, source = self._state(selections)
        if agents and "agent_server" in state:
            self._check_server(state)
        changed = set()
        for key, ref in state.get("resolved", {}).items():
            name = ref.partition("/")[0]
            if (origin != source or current.get("resolved", {}).get(key) != ref
                    or current.get("pins", {}).get(name) != state["pins"][name]
                    or current["imports"].get(name) != state["imports"].get(name)
                    or any(self.project(self.workspace, host, key, ref, "", "")[0] in agents
                           for host in state["hosts"])):
                changed.add(ref)
        # Inheritance does not grant any new approval. An explicit undo of a
        # revocation does, so inspect that whole library before restoring it.
        approvals = {name for name, entry in state["imports"].items()
                     if selections.get(path) and entry["approved"] and not entry.get("inherited")
                     and entry != current["imports"].get(name)}
        self.libraries.clear()
        indexes = self._catalog(state, approvals | state.get("pins", {}).keys())
        for name in approvals:
            require(name in indexes, "module_changed", "Restore the approved library before rollback")
            self.libraries[name].inspect()
        entries, missing = resolve(state["selected"], indexes, state["replacements"],
                                   self.allowed, self.capabilities, roots=sorted(changed))
        require(not missing, "module_capability_missing", "Check operator capabilities")
        for alias, ref in entries.items():
            name = ref.partition("/")[0]
            target = state["replacements"].get(ref, ref).partition("/")[0]
            require(state["resolved"].get(alias) == ref and self.libraries[name].digest == state["pins"][name]
                    and self.libraries[target].digest == state["pins"][target],
                    "module_changed", "Restore the exact selected revision")
            self._load(state, ref)
        self.files.recheck()
        self.refresh()

    def check_pending(self):
        require(not self.files.pending(self.paths[self.scope], touched=self.files.targets),
                "module_recovery_required", self._guidance())

    @staticmethod
    def _guidance():
        return ("Inspect modules doctor and preserve external edits. Use the original run_id and scope "
                "with the indicated rollback. In a managed checkout use the current general writer.")

    def recovery(self, error):
        return dict(error=error, recovery=self.files.recovery(self.files.record, self.paths[self.scope]),
                    remediation=self._guidance())

    def change(self, action, *, confirm=None, run_id=None, **kwargs):
        require(self.scope in {"user", "project"}, "module_scope", "Select user or project")
        with self.files.lock():
            if action == "rollback":
                require(re.fullmatch("[0-9a-f]{32}", run_id or ""), "invalid_run_id", "Use the module receipt")
                report = self.rollback_preview(run_id)
            else:
                report = self.stage(action, **kwargs)
                report["changes"] = self.files.changes()
            report["plan_digest"] = canonical_digest({"action": action, "preview": report,
                                                       "binding": self.files.binding})
            if not confirm:
                return dict(report, status="preview")
            require(confirm == report["plan_digest"] and not report["conflicts"],
                    "module_preview_changed", "Resolve conflicts and confirm a fresh preview")
            if action == "rollback":
                restored, conflicts = self.files.rollback(run_id, validate_restore=self.validate_restore)
                if conflicts:
                    report.update(self.recovery(self.files.rollback_error or "rollback_conflict"))
                return dict(report, status="incomplete" if conflicts else "rolled_back",
                            restored=restored, conflicts=conflicts)
            if not report["changes"]:
                return dict(report, status="unchanged")
            self.recheck()
            self.files.recheck()
            with self.files.publication(report["changes"]):
                run = self.files.start(report["plan_digest"])
                try:
                    for change in report["changes"]:
                        self.files.write(change)
                    self.files.verify_targets()
                    self.files.finish("applied")
                except (OSError, ValueError, RuntimeError) as exc:
                    error = getattr(exc, "code", "write_failed")
                    try:
                        restored, conflicts = self.files.rollback(run, validate_restore=self.validate_restore)
                    except (OSError, ValueError, RuntimeError) as undo:
                        # Authorization may already have expired. Preserve the original
                        # failure and receipt, without attempting an unguarded undo.
                        restored, conflicts = [], [getattr(undo, "code", "rollback_failed")]
                    report.update(error=error, run_id=run, restored=restored, conflicts=conflicts)
                    if conflicts:
                        report.update(self.recovery(error))
                    return dict(report, status="incomplete")
                return dict(report, status="applied", run_id=run)
