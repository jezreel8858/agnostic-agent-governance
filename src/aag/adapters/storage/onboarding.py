"""Private onboarding receipts. File replacement is atomic, the whole run is not."""

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.paths import direct, directory_id, portable_path, private_path
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.work import require


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def checked(path: Path, *, canonical=False):
    require(path.is_absolute() and ".." not in path.parts and not path.drive.startswith("\\\\")
            and not any(p.casefold() == ".git" for p in path.parts)
            and (os.name != "nt" or not any(":" in p or p.endswith((" ", ".")) for p in path.parts[1:])),
            "unsafe_onboarding_path", "Choose a direct absolute path")
    direct(path, missing_ok=True)
    resolved = path.resolve()
    require(resolved == path, "unsafe_onboarding_path", "Choose the canonical location")
    return resolved if canonical else path


def read_file(path: Path):
    checked(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 2**21,
            "unsafe_onboarding_file", "Use a regular file up to 2 MiB")
    with path.open("rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())),
                "onboarding_changed", "File changed during inspection")
        data = stream.read(2**21 + 1)
    require(len(data) == info.st_size and os.path.samestat(info, checked(path).lstat()),
            "onboarding_changed", "File changed during inspection")
    return data


def writable(path):
    parent = checked(path)
    while not parent.exists():
        parent = parent.parent
    return parent.is_dir() and os.access(parent, os.W_OK)


def _write(path, data, before, *, staged=None, private=True):
    if private:
        private_path(path)
    checked(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    checked(path)
    with tempfile.NamedTemporaryFile(prefix=".aag-", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if staged:
            staged(directory_id(temp.stat()))
        if private:
            private_path(path)
        require(digest(read_file(path)) == before and read_file(temp) == data,
                "onboarding_changed", "Review a new preview")
        if before is None:
            # Publish exclusively, never replace a newly created third-party file.
            if os.name == "nt":
                temp.rename(path)
            else:
                os.link(temp, path)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _json(data):
    return canonical_json(data).encode()


def _ownership(run, item, binding):
    return {"run": run, "after": item["after"], "kind": item["kind"], "binding": binding}


class OnboardingFiles:
    def __init__(self, state, binding, *, project=None, private_dirs=(), mcp_undo=None, mcp_restore=None,
                 agent_binding=None, agent_writer=None, onboard=None):
        self.onboard = onboard
        self.rollback_error = None
        self.agent_binding = agent_binding
        self.agent_writer = agent_writer
        self._agent_check = None
        self.root = checked(state / "onboarding")
        self.profile = state / "onboarding-profiles" / (binding + ".json")
        self.project = project
        self.private_dirs = (self.root / "runs", self.root / "owners",
                             state / "onboarding-profiles", state / "onboarding-selections", *private_dirs)
        self.check_destinations()
        self.binding = binding
        self.mcp_undo = mcp_undo
        self.mcp_restore = mcp_restore
        self.reads = {}
        self.targets = {}
        self.keys = set()

    def check_destinations(self):
        for directory in self.private_dirs:
            private_path(checked(directory))

    @staticmethod
    def inventory_roots(roots):
        # Use the checked spelling for both the inspection digest and the private inventory.
        return sorted((checked(root, canonical=True) for root in roots), key=str)

    def _private(self, path, kind):
        if kind in {"project", "descriptor"}:
            return False
        if self.project and kind in {"agent", "skill", "reference", "instructions"}:
            require(path.is_relative_to(self.project), "invalid_project_destination", "Check project scope")
            return False
        private_path(path)
        return True

    def read(self, path):
        if path not in self.reads:
            self.reads[path] = read_file(path)
        return self.reads[path]

    def add(self, path, data, kind):
        self._private(path, kind)
        key = portable_path(path)
        require(key not in self.keys and not key.is_relative_to(portable_path(self.root)),
                "onboarding_collision", "Select separate destinations")
        self.keys.add(key)
        self.read(path)
        self.targets[path] = (data, kind)

    def changes(self):
        return [{"path": str(path), "kind": kind, "before": digest(self.reads[path]), "after": digest(data)}
                for path, (data, kind) in self.targets.items() if data != self.reads[path]]

    def _owner(self, path):
        return self.root / "owners" / digest(str(portable_path(path)).encode())

    def _binding(self, kind):
        return self.agent_binding if kind == "agent" else self.binding

    @contextmanager
    def publication(self, changes):
        """Authorize the entire batch before its first effect. Also cover receipt recovery."""
        if not any(c["kind"] == "agent" for c in changes) or all(c.get("restored") for c in changes):
            yield
            return
        require(self.project and self.agent_writer and self.agent_binding, "work_context_required",
                "Select a project before publishing native agents")
        if self._agent_check:
            self._agent_check()
            yield
            return
        parents = {Path(row["path"]).parent for row in changes if row["kind"] == "agent"}
        with self.agent_writer(parents) as check:
            self._agent_check = check
            try:
                yield
            finally:
                self._agent_check = None

    def _authorize(self, kind):
        if kind == "agent":
            require(self._agent_check, "work_context_required", "Revalidate the selected checkout")
        if self._agent_check:
            self._agent_check()

    def owned(self, path, *, kind=None, expected=None):
        record = read_file(self._owner(path))
        if not record:
            return False
        owner = json.loads(record)
        return bool((expected is None or owner == expected)
                    and (owner["kind"] != "agent" or kind == "agent")
                    and (kind is None or owner["kind"] == kind)
                    and self.read(path) is not None and owner["after"] == digest(self.read(path))
                    and owner["physical"] == directory_id(checked(path).lstat())
                    and (owner["kind"] not in {"agent", "mcp", "profile"}
                         or owner["binding"] == self._binding(owner["kind"])))

    def tracks(self, path):
        """The verified profile lists this path, even if the file itself has changed."""
        return (self.owned(self.profile, kind="profile")
                and self._owner(path).name in json.loads(self.read(self.profile))["files"])

    def owned_instructions(self, path):
        """A personal update needs both the managed file and this profile's own receipt."""
        return self.owned(path, kind="instructions") and (self.project is not None or self.tracks(path))

    def profile_instructions(self, home):
        """Reuse only an intact private binding for the same personal root."""
        raw = self.read(self.profile)
        prior = json.loads(raw) if raw else {}
        if "instructions_file" not in prior:
            return None
        require(self.owned(self.profile, kind="profile") and prior.get("user_home") == str(home)
                and isinstance(prior["instructions_file"], str), "invalid_profile",
                "Confirm the instructions file explicitly for this personal profile")
        path = Path(prior["instructions_file"])
        require(self._owner(path).name in prior["files"], "invalid_profile",
                "Confirm the instructions file explicitly for this personal profile")
        return path

    def track_profile(self, *, retain=False, unobserved_mcp=False, mcp_entry=None, instructions_home=None,
                      instructions_confirmed=False):
        self.mcp_entry = mcp_entry
        # Protect shared personal files when another installation depends on them.
        keys = {self._owner(path).name for path, (data, kind) in self.targets.items()
                if kind not in {"descriptor", "inventory", "project", "selection", "agent"} and data is not None}
        raw = self.read(self.profile)
        prior = json.loads(raw) if raw else {}
        previous = set(prior.get("files", []))
        mcp = next((self._owner(p).name for p, (_, kind) in self.targets.items() if kind == "mcp"), None)
        if retain:
            dropped = {self._owner(path).name for path, (data, _) in self.targets.items() if data is None}
            keys = (keys | previous) - dropped
        elif unobserved_mcp and previous:
            if prior.get("mcp") in previous:
                mcp = prior["mcp"]
                keys.add(mcp)
            else:
                # An already matching MCP file may have no owner. Retain MCP
                # and unclassified legacy hashes until the target is observed.
                # Never turn an ambiguous set into a single inferred MCP key.
                for key in sorted(previous - keys):
                    require(re.fullmatch("[0-9a-f]{64}", key), "invalid_profile", "Check private profile")
                    record = self.read(self.root / "owners" / key)
                    kind = json.loads(record).get("kind") if record else None
                    if kind not in {"skill", "reference", "instructions", "configuration", "agent"}:
                        keys.add(key)
        # An explicit selection can accompany a real upgrade without changing
        # any paths. A matching installation still needs no migration-only write.
        data = {"files": sorted(keys)}
        upgrade = instructions_confirmed and any(
            kind in {"instructions", "skill", "reference"} and proposed != self.reads[path]
            for path, (proposed, kind) in self.targets.items())
        if instructions_home and upgrade and previous == keys:
            require(self.owned(self.profile, kind="profile"), "invalid_profile",
                    "Restore the original private profile before upgrading")
        if instructions_home and ("instructions_file" in prior or previous != keys or upgrade):
            for path, (_, kind) in self.targets.items():
                if kind == "instructions":
                    data.update(instructions_file=str(path), user_home=str(instructions_home))
        if mcp and (prior.get("mcp") or previous != keys):
            data["mcp"] = mcp
        self.add(self.profile, _json(data), "profile")

    def _shared(self):
        directory = checked(self.root.parent / "onboarding-profiles")
        paths = set()
        if directory.exists():
            for profile in directory.iterdir():
                if profile.suffix == ".json" and profile.stem != self.binding:
                    paths.update(json.loads(read_file(profile))["files"])
        return paths

    def lock(self):
        self.check_destinations()
        return WorkspaceLock(checked(self.root / "write.lock"))

    def _receipt(self, run_id):
        require(re.fullmatch("[0-9a-f]{32}", run_id or ""), "invalid_run_id", "Use the onboarding run ID")
        return self.root / "runs" / run_id / "receipt.json"

    def recovery(self, record, selection):
        module = record["binding"] == selection.stem
        scope = "project" if selection.stem == self.agent_binding else "user"
        return dict(run_id=record["run_id"], status=record["status"], scope=scope,
                    action="modules rollback" if module else "onboard rollback") | record.get("onboard", {})

    def has_module_changes(self):
        return any(row["kind"] == "agent" or
                   row["kind"] == "selection" and Path(row["path"]).parent == self.root.parent / "modules"
                   for row in self.record["files"])

    def _restored_agent(self, item):
        path = Path(item["path"])
        self._private(path, "agent")
        previous = item["previous"]
        return (item.get("restored") and previous and item.get("restored_physical")
                and previous["after"] == item["before"] == item.get("restored_digest")
                and self.owned(path, kind="agent", expected=dict(previous, physical=item["restored_physical"])))

    def _undoes_successor(self, older, selection):
        """Allow only B's undo when an old onboarding undo restored agents before finding B."""
        if (older["status"] != "incomplete" or not older.get("onboard") or self.binding != selection.stem
                or len(self.record["files"]) != 1 or len(self.record["intent"]) != 1
                or len(older["intent"]) != len(older["files"])):
            return False
        newer, = self.record["files"]
        *agents, prior = older["files"]
        if (not newer["written"] or not self.record["intent"][0].items() <= newer.items()
                or newer["kind"] != "selection" or Path(newer["path"]) != selection
                or prior["kind"] != "selection" or prior["path"] != newer["path"]
                or prior.get("restoring") or prior.get("restored")
                or not prior["physical"] or newer["before"] != prior["after"]
                or newer["previous"] != dict(_ownership(older["run_id"], prior, older["binding"]),
                                             physical=prior["physical"])):
            return False
        if not all(row["written"] and intent.items() <= row.items()
                   for row, intent in zip(older["files"], older["intent"], strict=True)):
            return False
        return not agents or (older.get("agent_binding") == self.agent_binding == selection.stem
                              and all(row["kind"] == "agent" and row["after"] is None
                                      and self._restored_agent(row) for row in agents))

    def pending(self, selection, *, touched=None, rollback=False):
        """Doctor and publication inspect only receipts. Undo can also verify a legacy predecessor."""
        exclude = self.record["run_id"] if rollback else None
        runs = checked(self.root / "runs")
        if not runs.exists():
            return []
        pending = []
        for directory in sorted(runs.iterdir()):
            if directory.name == exclude or not re.fullmatch("[0-9a-f]{32}", directory.name):
                continue
            raw = read_file(self._receipt(directory.name))
            if not raw:
                continue
            record = json.loads(raw)
            if record["status"] not in {"partial", "incomplete"}:
                continue
            local = selection.stem == self.agent_binding == record.get("agent_binding")
            paths = {Path(row["path"]) for row in record["files"] if not row.get("restored")
                     and (local and row["kind"] == "agent" or
                          row["kind"] == "selection" and Path(row["path"]) == selection)}
            if paths and (touched is None or not paths.isdisjoint(touched)):
                require(record["run_id"] == directory.name, "onboarding_run_mismatch", "Check private receipt")
                if rollback and self._undoes_successor(record, selection):
                    continue
                pending.append(self.recovery(record, selection))
        return pending

    def _save(self, **updates):
        data = _json({**self.record, **updates})
        _write(self.receipt, data, self.last_digest)
        self.last_digest = digest(data)
        self.record.update(updates)

    def start(self, plan_digest, *, mcp_surface=None, mcp_tools=()):
        run_id = uuid4().hex
        self.receipt = self._receipt(run_id)
        self.last_digest = None
        self.record = {"run_id": run_id, "plan_digest": plan_digest, "binding": self.binding,
                       "files": [], "intent": self.changes(), "status": "partial"}
        if self.onboard:
            self.record["onboard"] = self.onboard
            # Bind even a pre-existing, exactly matching entry. Assisted snippets
            # have no observed file and cannot be used to grant native tools.
            if self.project:
                for path, (data, kind) in self.targets.items():
                    if kind == "mcp" and data is not None:
                        self.record["agent_endpoint"] = dict(project=self.agent_binding,
                                                            path=str(path), sha256=digest(data))
                        if mcp_surface:
                            self.record["agent_endpoint"].update(mcp_surface=mcp_surface, mcp_tools=mcp_tools)
        if any(row["kind"] == "agent" for row in self.record["intent"]):
            self.record["agent_binding"] = self.agent_binding
        self._save()
        return run_id

    def agent_endpoint(self, run_id):
        """Read a completed project installation under the same receipt lock."""
        record = json.loads(self.read(self._receipt(run_id)) or b"{}")
        profile = record.get("onboard", {})
        endpoint = record.get("agent_endpoint", {})
        hint = "Confirm the original project onboarding run and MCP file or use --portable"
        require(self.agent_binding and record.get("status") == "applied" and record.get("run_id") == run_id
                and profile.get("scope") == "project"
                and endpoint.get("project") == self.agent_binding,
                "module_mcp_binding", hint)
        path = checked(Path(endpoint["path"]))
        private_path(path)
        require(not path.is_relative_to(self.project) and digest(self.read(path)) == endpoint["sha256"],
                "module_mcp_binding", hint)
        return profile | {key: endpoint[key] for key in ("mcp_surface", "mcp_tools") if key in endpoint}

    def recheck(self):
        self.check_destinations()
        for path, (_, kind) in self.targets.items():
            self._private(path, kind)
        for path, raw in self.reads.items():
            require(read_file(path) == raw, "onboarding_changed", "Review a fresh plan")

    def fingerprint(self, snapshot, roots):
        return canonical_digest({
            "snapshot": snapshot, "binding": self.binding, "inspection": list(map(str, roots)),
            "inputs": {str(k): digest(v) for k, v in self.reads.items()},
            "outputs": {str(k): digest(v) for k, (v, _) in self.targets.items()},
        })

    def verify_targets(self):
        for path, (data, _) in self.targets.items():
            require(read_file(path) == data, "onboarding_changed", "Check changes before retrying")

    def write(self, change):
        path = Path(change["path"])
        self._authorize(change["kind"])
        private = self._private(path, change["kind"])
        original = self.reads[path]
        owner = read_file(self._owner(path))
        item = {**change, "previous": json.loads(owner) if owner else None,
                "backup": str(len(self.record["files"])), "written": False}
        if change["kind"] == "mcp":
            # The shared document can contain credentials. Store a checked inverse
            # edit for this entry only, never a copy of the other servers.
            undo = _json(self.mcp_undo(original, self.targets[path][0], self.mcp_entry))
            item["undo_digest"] = digest(undo)
            _write(self.receipt.parent / item["backup"], undo, None)
        elif original is not None:
            _write(self.receipt.parent / item["backup"], original, None)

        def prepare(physical):
            self._authorize(change["kind"])
            if (self.onboard and not self.project and original is not None
                    and change["kind"] in {"instructions", "skill", "reference"}
                    and item["previous"] and item["previous"]["after"] == item["before"]
                    and self.tracks(path)):
                require(self.owned(path, kind=change["kind"], expected=item["previous"]),
                        "onboarding_changed", "Keep replaced files")
                item["managed_update"] = True
            if change["kind"] == "agent" and original is not None:
                require(self.owned(path, kind="agent"), "module_file_conflict", "Keep local edits")
            require(physical or change["after"] is None, "onboarding_identity_missing", "Use local storage")
            item["physical"] = physical
            self.record["files"].append(item)
            self._save()

        if change["after"] is None:
            prepare(None)
            require(((private and change["kind"] in {"skill", "reference"}) or
                     (not private and change["kind"] == "agent"))
                    and self.owned(path, kind=change["kind"])
                    and json.loads(owner)["binding"] == self._binding(change["kind"])
                    and digest(read_file(path)) == change["before"], "onboarding_changed", "Keep edits")
            (private_path(path) if private else checked(path)).unlink()
        else:
            _write(path, self.targets[path][0], change["before"], staged=prepare, private=private)
        ownership = _ownership(self.record["run_id"], item, self._binding(item["kind"]))
        _write(self._owner(path), _json(dict(ownership, physical=item["physical"])), digest(owner))
        item["written"] = True
        self._save()

    def finish(self, status):
        # Only expose the transition once the receipt has been published.
        self._save(status=status)

    def rollback(self, run_id, *, reconcile=False, preview=None, validate_restore=None, native_only=False):
        self.rollback_error = None
        self.receipt = self._receipt(run_id)
        raw = read_file(self.receipt)
        require(raw, "onboarding_run_missing", "Select the original runtime and run")
        self.last_digest = digest(raw)
        self.record = json.loads(raw)
        require(self.record["binding"] == self.binding and self.record["run_id"] == run_id,
                "onboarding_run_mismatch", "Select the original profile, configuration and workspace")
        if "agent_binding" in self.record:
            require(self.record["agent_binding"] == self.agent_binding, "onboarding_run_mismatch",
                    "Restore the original physical project")
        require(not native_only or "agent_binding" in self.record,
                "onboarding_run_mismatch", "Use a work context only for native agent recovery")
        if self.record["status"] == "rolled_back":
            return [], []
        changes = self.record["intent"] if native_only else self.record["files"]
        with self.publication(changes if preview is None else ()):
            # Unlike the module CLI, onboarding has no separate rollback preview.
            # Rehearse the entire batch under both locks before undoing any agent.
            if self.onboard and preview is None and self.has_module_changes():
                _, conflicts = self._restore(run_id, reconcile, {})
                if conflicts:
                    return [], conflicts
            if validate_restore:
                selections, agents = {}, set()
                for index, item in enumerate(self.record["files"]):
                    if preview is None and Path(item["path"]) in self.targets:
                        # Compensation within the publishing call must observe
                        # the state after the interruption, not its staging cache.
                        self.reads.pop(Path(item["path"]), None)
                    if item.get("restored"):
                        if (self.onboard and item["kind"] == "agent" and item["after"] is None
                                and item.get("restoring")):
                            require(self._restored_agent(item), "module_file_conflict", "Keep external edits")
                        continue
                    if item["kind"] == "agent" and item["before"] is not None:
                        agents.add(Path(item["path"]))
                    if item["kind"] == "selection":
                        # A removal also changes the effective selection via inheritance.
                        data = None
                        if item["before"] is not None:
                            data = read_file(self.receipt.parent / str(index))
                            require(digest(data) == item["before"], "backup_changed", "Check private backup")
                        selections[Path(item["path"])] = data
                if selections or agents:
                    validate_restore(selections, agents)
            return self._restore(run_id, reconcile, preview)

    def _restore(self, run_id, reconcile, preview):
        conflicts, restored = [], []
        shared = self._shared()
        items = reversed(list(enumerate(self.record["files"])))
        # Restore native files before making a previous selection effective. A
        # failed agent undo leaves the selection available for the next attempt.
        native = "agent_binding" in self.record
        for index, item in sorted(items, key=lambda row: (
                native and row[1]["kind"] != "agent", row[1]["kind"] == "profile")):
            if item.get("restored") or item["kind"] in {"descriptor", "inventory"}:
                continue
            if conflicts and native:
                break
            if conflicts and item["kind"] == "profile":
                continue
            path = Path(item["path"])
            try:
                private = self._private(path, item["kind"])
                owner = self._owner(path)
                prior = read_file(owner)
                expected = _ownership(run_id, item, self._binding(item["kind"]))
                ownership = json.loads(prior) if prior else {}
                content = read_file(path)
                current = digest(content)
                physical = directory_id(path.lstat()) if current is not None else None
                if preview is not None and path in preview:
                    current, ownership = preview[path]
                    physical = ownership.get("physical")
                ours = expected.items() <= ownership.items()
                previous = item["previous"]
                restored_owner = (dict(previous, physical=item["restored_physical"])
                                  if previous and item.get("restoring") else None)
                if (item["kind"] in {"agent", "selection"} and not ours
                        and ownership not in (previous or {}, restored_owner)):
                    conflicts.append(str(path))
                    continue
                # A verified upgrade can restore existing shared bytes even
                # when the same profile published both versions. Never remove
                # a resource that another profile still needs.
                upgrade = (item.get("managed_update") and item["kind"] in {"instructions", "skill", "reference"}
                           or reconcile and item["kind"] in {"skill", "reference"})
                restores_shared = (previous and previous["after"] == item["before"]
                                   and (previous["binding"] != self._binding(item["kind"])
                                        or upgrade and previous["kind"] == item["kind"]))
                # Undoing a repair can leave an originally absent file absent
                # again. No deletion is needed, and no foreign owner is removed.
                absent = (current is None and item["kind"] in {"skill", "reference"}
                          and owner.name not in shared and (ours or not prior))
                scoped = (item["kind"] == "mcp" and "undo_digest" in item and ours
                          and content is not None)
                resumed = current == item.get("restored_digest", item["before"]) and (
                    not item["written"] or item.get("restoring") or absent)
                if resumed:
                    if item.get("restoring") and "restored_physical" in item:
                        require(physical == item["restored_physical"], "onboarding_changed", "Keep edits")
                elif ((item["kind"] != "agent" and owner.name in shared and not restores_shared)
                      or (not scoped and current != item["after"]) or ours and physical != ownership["physical"]
                      or not ours and (item["written"] or physical != item["physical"])):
                    conflicts.append(str(path))
                    continue
                backup = None
                if not resumed and item["kind"] == "mcp" and "undo_digest" in item:
                    undo = read_file(self.receipt.parent / str(index))
                    require(undo and digest(undo) == item["undo_digest"], "backup_changed", "Check private backup")
                    backup = self.mcp_restore(content, json.loads(undo))
                    require(current != item["after"] or digest(backup) == item["before"],
                            "backup_changed", "Check private backup")
                elif not resumed and item["before"] is not None:
                    backup = read_file(self.receipt.parent / str(index))
                    require(digest(backup) == item["before"], "backup_changed", "Check private backup")
                if preview is not None:
                    preview[path] = item["before"], previous or {}
                    continue
                if not resumed:
                    item["restored_digest"] = digest(backup)

                    def restoring(identity, item=item):
                        self._authorize(item["kind"])
                        item.update(restoring=True, restored_physical=identity)
                        self.finish("partial")

                    if backup is None:
                        restoring(None)
                        require(digest(read_file(path)) == current and directory_id(path.lstat()) == physical,
                                "onboarding_changed", "Keep edits")
                        path.unlink()
                    else:
                        _write(path, backup, current, private=private, staged=restoring)
                    restored.append(str(path))
                if ours or (previous and ownership == previous and not item["written"] and item.get("restoring")):
                    if previous and (item["before"] is not None or previous["after"] is None):
                        physical = directory_id(checked(path).lstat()) if item["before"] is not None else None
                        restored_owner = {**previous, "physical": physical}
                        _write(owner, _json(restored_owner), digest(prior))
                    else:
                        checked(owner).unlink()
                item["restored"] = True
                self._save()
            except (OSError, ValueError, RuntimeError) as exc:
                self.rollback_error = getattr(exc, "code", "rollback_failed")
                conflicts.append(str(path))
        if preview is None:
            try:
                self.finish("incomplete" if conflicts else "rolled_back")
            except (OSError, ValueError, RuntimeError) as exc:
                if not native:
                    raise
                self.rollback_error = self.rollback_error or getattr(exc, "code", "receipt_update_failed")
                conflicts.append("receipt_update_failed")
        return restored, conflicts
