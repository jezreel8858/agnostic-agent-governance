"""Operator selection and on-demand reads share a resolver, never a tool dispatcher."""

import json
import re
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.modules import PROFILES, closure, render_prompt, resolve, select
from aag.domain.serialization import canonical_digest, canonical_json, json_copy
from aag.domain.work import require


def _empty():
    return dict(schema_version="1", profile="essential", imports={}, selected=[], replacements={}, hosts=[])


class Modules:
    def __init__(self, *, workspace, scope, files, paths, official, installed, acquire,
                 project, capabilities, allowed, refresh):
        self.workspace = workspace
        self.scope = scope
        self.files = files
        self.paths = paths
        self.official = official
        self.installed = installed
        self.acquire = acquire
        self.project = project
        self.capabilities = capabilities
        self.allowed = allowed
        self.refresh = refresh
        self.libraries = {}
        self.failures = {}
        self.checked = []
        self.inspected = set()

    def _state(self):
        for level in (("project", "user") if self.scope != "user" else ("user",)):
            data = self.files.read(self.paths[level])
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
        # Only the CLI inventory needs disabled indexes. A lookup never reads
        # unrelated bodies or requires the other optional libraries to work.
        names = None
        if binding or resource in state.get("resolved", {}):
            names = set(state.get("pins", {}))
            if resource in state.get("resolved", {}):
                token = state["resolved"][resource]
                names = {token.split("/")[0], state["replacements"].get(token, token).split("/")[0]}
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
                replacement = {token: state["replacements"][token]} if token in state["replacements"] else {}
                entries, missing = resolve([token], indexes, replacement, self.allowed, self.capabilities)
                require(not missing, "module_capability_missing", "Check operator capabilities")
                require(all(enabled.get(k, v) == v for k, v in entries.items()),
                        "module_collision", "Disable conflicting entries")
                enabled.update(entries)
            except GovernanceError as exc:
                self.failures[name] = exc.code
        digest = canonical_digest(state)
        selection = canonical_digest({"selection": digest, "binding": binding}) if binding else digest
        if expected is not None:
            require(expected == selection, "module_selection_changed", "Refresh the selection in this connection")
        report = dict(schema_version="1", authority="guidance_only", profile=state["profile"],
                      source=source, selection_digest=digest, selection=selection,
                      failures=self.failures, loaded=[], host_loading="unknown")
        if resource in self.libraries and not binding:
            return dict(report, manifest=self.libraries[resource].manifest)
        if resource:
            require(resource in enabled, "module_disabled", "List enabled resources for this scope")
            ref = enabled[resource]
            name, key = ref.split("/")
            body = self._load(state, ref)
            report.update(resource=resource, reference=ref, body=body,
                          metadata=indexes[name][key], loaded=[ref])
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
            for name, lib in self.libraries.items():
                try:
                    lib.inspect()
                except (GovernanceError, OSError) as exc:
                    self.failures[name] = getattr(exc, "code", "module_missing")
        return report

    def _profiles(self, before, state, enabled, *, stage):
        rows = []
        desired = {}
        for host in state["hosts"]:
            for key, ref in sorted(enabled.items()):
                name, resource = ref.split("/")
                library = self.libraries[name]
                if library.resources[resource]["kind"] != "agent":
                    continue
                path, data = self.project(self.workspace, host, key, ref, library.manifest["version"],
                                          canonical_digest(state))
                desired[path] = data
                current = self.files.read(path)
                rows.append(dict(host=host, id=key, path=str(path), generated=True,
                                 installed=current == data, discovered="unknown", invoked="unknown",
                                 tools="unknown", permissions="unknown", skills="unknown", mcp="unknown",
                                 delegation="unknown", host_version="unknown"))
        if stage:
            for old in before.get("native", []):
                path = self.workspace / old
                if path not in desired:
                    desired[path] = None
            for path, data in desired.items():
                existing = self.files.read(path)
                require(existing is None or self.files.owned(path),
                        "module_file_conflict", f"Keep local edits or reconcile the installed profile at {path}")
                self.files.add(path, data, "agent")
        return rows

    def stage(self, action, *, profile=None, selectors=(), replace=None, host=None,
              source=None, module=None, digest=None):
        before, origin = self._state()
        state = json_copy(before)
        # Approval and installation are local decisions. A project starts with a
        # snapshot of the current personal selection on first explicit override.
        if origin != self.scope:
            state.update(hosts=[], native=[])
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
        state["replacements"] = {k: v for k, v in state["replacements"].items() if k in state["selected"]}
        if host is not None:
            require(self.scope == "project", "module_scope", "Install native profiles in the selected project")
            state["hosts"] = sorted(set(host))
        enabled, missing = resolve(state["selected"], indexes, state["replacements"],
                                   self.allowed, self.capabilities)
        require(len(enabled) <= 256, "module_limit", "Choose a smaller selection")
        require(not (set(enabled) & set(indexes)), "module_collision",
                "Module names cannot shadow individual resources")
        for ref in enabled.values():
            self._load(state, ref)
        state["resolved"] = enabled
        state["pins"] = {r.split("/")[0]: self.libraries[r.split("/")[0]].digest
                         for r in (*enabled.values(), *state["replacements"].values())}
        state["native"] = sorted({str(self.project(self.workspace, h, key, ref, "", "")[0]
                                      .relative_to(self.workspace))
                                  for h in state["hosts"] for key, ref in enabled.items()
                                  if indexes[ref.split("/")[0]][ref.split("/")[1]]["kind"] == "agent"})
        hosts = self._profiles(before if origin == self.scope else {}, state, enabled, stage=True)
        self.files.add(self.paths[self.scope], canonical_json(state).encode(), "selection")
        return dict(profile=state["profile"], source=self.scope, previous=origin, enabled=enabled,
                    capabilities=sorted(self.capabilities), allowed=self.allowed,
                    selection_digest=canonical_digest(state), missing=missing, hosts=hosts,
                    conflicts=["module_capability_missing"] if missing else [], inspection=inspection,
                    modules={name: dict(version=lib.manifest["version"], origin=lib.manifest["origin"],
                                        digest=lib.digest) for name, lib in self.libraries.items()},
                    affected=sorted(set(before["selected"]) ^ set(state["selected"])))

    def change(self, action, *, confirm=None, run_id=None, **kwargs):
        require(self.scope in {"user", "project"}, "module_scope", "Select user or project")
        with self.files.lock():
            if action == "rollback":
                require(re.fullmatch("[0-9a-f]{32}", run_id or ""), "invalid_run_id", "Use the module receipt")
                snapshot = {}
                _, conflicts = self.files.rollback(run_id, preview=snapshot)
                report = dict(run_id=run_id, conflicts=conflicts,
                              restore={str(k): v[0] for k,v in snapshot.items()})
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
                restored, conflicts = self.files.rollback(run_id)
                return dict(report, status="incomplete" if conflicts else "rolled_back",
                            restored=restored, conflicts=conflicts)
            if not report["changes"]:
                return dict(report, status="unchanged")
            self.recheck()
            self.files.recheck()
            run = self.files.start(report["plan_digest"])
            try:
                for change in report["changes"]:
                    self.files.write(change)
                self.files.verify_targets()
                self.files.finish("applied")
            except (OSError, ValueError, RuntimeError):
                restored, conflicts = self.files.rollback(run)
                return dict(report, status="incomplete", run_id=run, restored=restored, conflicts=conflicts)
            return dict(report, status="applied", run_id=run)
