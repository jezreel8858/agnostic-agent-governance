"""One local, separately versioned locator. No workspace history or effect results."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from aag.adapters.storage.ecosystems import direct_entry
from aag.adapters.storage.paths import portable_path
from aag.adapters.storage.schema import initialize_coordination
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.work import change_lease, check_writer, participation, require, transition

_EMPTY = {"generation": 0, "holder": None, "task_id": None, "expires": 0}


def _one(cursor, error: str) -> dict:
    row = cursor.fetchone()
    require(row is not None, error, "Select an exact reference in this workspace")
    return dict(row)


class Coordination:
    def __init__(self, state: Path, namespace: str = "", window: str = ""):
        self.database = state / "coordination.sqlite3"
        self.namespace = namespace
        self.window = window

    @contextmanager
    def transaction(self, write=False):
        connection = None
        try:
            direct_entry(self.database.parent)
            if direct_entry(self.database) is None:
                require(write, "window_missing", "Run workspace setup and sync first")
                self.database.parent.mkdir(parents=True, exist_ok=True)
            mode = "rwc" if write else "ro"
            connection = sqlite3.connect(self.database.as_uri() + "?mode=" + mode, uri=True,
                                         timeout=3, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and write:
                require(not connection.execute("SELECT 1 FROM sqlite_master").fetchone(),
                        "coordination_unknown", "Use an empty coordination database")
                initialize_coordination(connection)
            else:
                require(version == 1, "coordination_version", "Check the installed AAG version")
            yield connection
            connection.commit()
        except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
            raise GovernanceError("coordination_unavailable", "Check the local coordination index") from exc
        finally:
            if connection is not None:
                connection.close()

    def _snapshot(self, conn):
        row = conn.execute("SELECT generation,data FROM windows WHERE namespace=? AND window=?",
                           (self.namespace, self.window)).fetchone()
        return {"generation": row[0], **json.loads(row[1])} if row else {"generation": 0}

    def snapshot(self) -> dict:
        if direct_entry(self.database) is None:
            return {"generation": 0}
        with self.transaction() as conn:
            return self._snapshot(conn)

    def anchor_windows(self, anchor: Path, directory: str) -> list[str]:
        """Names only, scoped to this configuration, ecosystem and physical anchor."""
        if direct_entry(self.database) is None:
            return []
        with self.transaction() as conn:
            rows = conn.execute("SELECT window, data FROM windows WHERE namespace=? ORDER BY window",
                                (self.namespace,))
            result = []
            for name, data in rows:
                item = json.loads(data)
                if Path(item["anchor"]) == anchor and item["directory"] == directory:
                    result.append(name)
            return result

    def publish(self, expected: int, data: dict, *, baseline=None, managed_from=None) -> int:
        with self.transaction(True) as conn:
            current = self._snapshot(conn)
            # Another writer can update modules without changing the access generation.
            require(baseline is None or canonical_digest(current) == baseline,
                    "inventory_conflict", "Review the latest window before syncing")
            version = current.pop("generation")
            require(version == expected, "inventory_conflict", "Refresh the window before syncing")
            if current == data:
                return version
            if managed_from is not None:
                require(baseline and current["source"] == data["source"] == "inventory"
                        and current["inventory"] == managed_from and data["inventory"],
                        "inventory_conflict", "Review the selected private inventory")
                current["inventory"] = data["inventory"]
            # Modules are a comparison baseline, never part of an access binding.
            updated = version + int({k: v for k, v in current.items() if k != "modules"} !=
                                    {k: v for k, v in data.items() if k != "modules"})
            require(managed_from is None or updated == version, "inventory_conflict",
                    "Review changes to the project bindings separately")
            conn.execute("INSERT OR REPLACE INTO windows VALUES(?,?,?,?)",
                         (self.namespace, self.window, updated, canonical_json(data)))
            return updated

    @contextmanager
    def selected(self, snapshot, write=False):
        with self.transaction(write) as conn:
            row = conn.execute("SELECT generation FROM windows WHERE namespace=? AND window=?",
                               (self.namespace, self.window)).fetchone()
            require(row and row[0] == snapshot["generation"], "inventory_conflict",
                    "Refresh the window before continuing")
            yield conn

    def create(self, snapshot, reference, request_id):
        with self.selected(snapshot, True) as conn:
            scope = snapshot["scope"]
            conn.execute("INSERT INTO works VALUES(?,?,?,?, 'active') ON CONFLICT(scope,request_id) DO NOTHING",
                         ("work-" + uuid4().hex, scope, reference, request_id))
            work = _one(conn.execute("SELECT work_id,reference,status FROM works WHERE scope=? AND request_id=?",
                                    (scope, request_id)), "unknown_work")
            require(work["reference"] == reference, "request_conflict", "Use a new request_id")
            return work

    def page(self, snapshot, reference, limit, after):
        with self.selected(snapshot) as conn:
            rows = conn.execute("""SELECT work_id,reference,status FROM works WHERE scope=?
                AND (? IS NULL OR reference=?) AND work_id>? ORDER BY work_id LIMIT ?""",
                                (snapshot["scope"], reference, reference, after or "", limit + 1)).fetchall()
            return {"items": [dict(r) for r in rows[:limit]], "has_more": len(rows) > limit}

    @staticmethod
    def _work(conn, snapshot, work_id):
        return _one(conn.execute("SELECT work_id,reference,status FROM works WHERE work_id=? AND scope=?",
                                 (work_id, snapshot["scope"])), "unknown_work")

    @staticmethod
    def _role(conn, work_id, session_ref):
        return _one(conn.execute("SELECT role FROM sessions WHERE work_id=? AND session_ref=?",
                                 (work_id, session_ref)), "session_mismatch")["role"]

    def join(self, snapshot, work_id, role, correlation, request_id):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, work_id)
            require(work["status"] != "closed", "work_closed", "Select open work")
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?) ON CONFLICT(work_id,request_id) DO NOTHING",
                         ("session-" + uuid4().hex, work_id, role, correlation, request_id))
            session = _one(conn.execute("SELECT session_ref,role,correlation FROM sessions "
                                        "WHERE work_id=? AND request_id=?", (work_id, request_id)),
                           "session_mismatch")
            require((role, correlation) == (session["role"], session["correlation"]),
                    "request_conflict", "Use a new request_id")
            return {**work, **session}

    def sessions(self, snapshot, work_id):
        """Operator lookup when a chat loses its opaque handle."""
        with self.selected(snapshot) as conn:
            work = self._work(conn, snapshot, work_id)
            people = [dict(row) for row in conn.execute(
                "SELECT session_ref,role,correlation FROM sessions WHERE work_id=?", (work_id,))]
            writers = []
            for row in conn.execute("SELECT project_ref,worktree_ref,lease FROM trees WHERE work_id=?", (work_id,)):
                if row["project_ref"] not in snapshot["projects"]:
                    continue
                lease = json.loads(row["lease"])
                if lease["holder"]:
                    writers.append({"worktree_ref": row["worktree_ref"], "session_ref": lease["holder"],
                                    "generation": lease["generation"]})
            return {**work, "participants": people, "writers": writers}

    def lifecycle(self, snapshot, work_id, action):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, work_id)
            occupied = any(json.loads(row[0])["holder"] for row in conn.execute(
                "SELECT lease FROM trees WHERE work_id=?", (work_id,)))
            state = transition(work["status"], action, occupied)
            conn.execute("UPDATE works SET status=? WHERE work_id=?", (state, work_id))
            return {**work, "status": state}

    @staticmethod
    def _tree(row):
        return {**json.loads(row["data"]), "lease": json.loads(row["lease"])}

    def detail(self, snapshot, work_id, session_ref=None):
        with self.selected(snapshot) as conn:
            work = self._work(conn, snapshot, work_id)
            if session_ref:
                work["role"] = self._role(conn, work_id, session_ref)
            work["trees"] = [self._tree(row) for row in conn.execute(
                "SELECT data,lease FROM trees WHERE work_id=?", (work_id,))]
            work["links"] = [json.loads(r[0]) for r in conn.execute(
                "SELECT data FROM links WHERE work_id=?", (work_id,))]
            return work

    def observed_trees(self, snapshot, paths):
        """Use the existing unique path index. Do not enumerate other sessions or leases."""
        result = {}
        with self.selected(snapshot) as conn:
            for path in paths:
                row = conn.execute(
                    "SELECT trees.data FROM trees JOIN works ON works.work_id=trees.work_id "
                    "WHERE trees.path=? AND works.scope=?",
                    (str(portable_path(path)), snapshot["scope"])).fetchone()
                if row:
                    tree = json.loads(row[0])
                    if Path(tree["path"]) == path:
                        result[path] = tree
        return result

    def link(self, snapshot, work_id, data):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, work_id)
            require(work["status"] == "active", "work_inactive", "Select active work")
            conn.execute("INSERT OR IGNORE INTO links VALUES(?,?,?,?)",
                         (work_id, data["project_ref"], data.get("worktree_ref", ""), canonical_json(data)))

    def intent(self, snapshot, tree):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, tree["work_id"])
            require(work["status"] == "active", "work_inactive", "Select active work")
            try:
                conn.execute("INSERT INTO trees VALUES(?,?,?,?,?,NULL,?,?)",
                             (tree["worktree_ref"], tree["work_id"], tree["project_ref"],
                              tree["repository"], str(portable_path(Path(tree["path"]))),
                              canonical_json(tree), canonical_json(_EMPTY)))
            except sqlite3.IntegrityError as exc:
                raise GovernanceError("worktree_conflict", "Inspect the current worktree binding") from exc

    def pin_recovery(self, snapshot, before, binding):
        """Upgrade only a pending legacy adoption. It remains unbound."""
        with self.selected(snapshot, True) as conn:
            self._work(conn, snapshot, before["work_id"])
            actual = self._target(conn, before)
            require("candidate" in actual and "checkout" not in actual and "database" not in actual
                    and actual["lease"] == _EMPTY, "worktree_conflict", "Inspect the adoption")
            data = {**before, **binding, "recovery": True}
            conn.execute("UPDATE trees SET data=? WHERE worktree_ref=?",
                         (canonical_json(data), before["worktree_ref"]))

    def bind(self, snapshot, before, after):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, before["work_id"])
            require(work["status"] == "active", "work_inactive", "Resume before binding")
            actual = self._target(conn, before)
            require(not actual["lease"]["holder"], "work_reserved", "Release before rebinding")
            try:
                conn.execute("UPDATE trees SET physical=?,data=? WHERE worktree_ref=?",
                             (after["checkout"]["workspace_id"], canonical_json(after), before["worktree_ref"]))
            except sqlite3.IntegrityError as exc:
                raise GovernanceError("worktree_conflict", "Checkout already assigned") from exc

    def _target(self, conn, expected):
        row = _one(conn.execute("SELECT data,lease FROM trees WHERE worktree_ref=?",
                                (expected["worktree_ref"],)), "unknown_worktree")
        require(json.loads(row["data"]) == {k: v for k, v in expected.items() if k != "lease"},
                "worktree_changed", "Read the worktree again")
        return self._tree(row)

    def current_lease(self, snapshot, tree):
        with self.selected(snapshot) as conn:
            return self._target(conn, tree)["lease"]

    def reserve(self, snapshot, tree, action, request, now, ttl, *, identity=None):
        with self.selected(snapshot, True) as conn:
            work = self._work(conn, snapshot, tree["work_id"])
            participation(work, self._role(conn, work["work_id"], request["session_ref"]))
            if action == "transfer":
                participation(work, self._role(conn, work["work_id"], request["to_session"]))
            actual = self._target(conn, tree)
            lease = change_lease(actual["lease"], action, request, now, ttl, identity=identity)
            if lease != actual["lease"]:
                conn.execute("UPDATE trees SET lease=? WHERE worktree_ref=?",
                             (canonical_json(lease), tree["worktree_ref"]))
            return lease

    def verify(self, snapshot, tree, context, now, *, recovery=False, reading=False):
        with self.selected(snapshot) as conn:
            work = self._work(conn, snapshot, tree["work_id"])
            role = self._role(conn, work["work_id"], context["session_ref"])
            lease = self._target(conn, tree)["lease"]
            if reading:
                require(lease["generation"] == context["generation"],
                        "reservation_stale", "Refresh the work context")
                return lease
            participation(work, role)
            check_writer(lease, context["session_ref"], context.get("generation"), now, recovery=recovery)
            return lease

    def require_unmanaged(self, workspace: Path, *, recovery=False, physical=None):
        if direct_entry(self.database) is not None:
            with self.transaction() as conn:
                # A managed target includes its internal project directories, even if
                # the Git marker was removed. Match whole path components via the index.
                path = portable_path(workspace)
                ancestors = tuple(map(str, (path, *path.parents)))
                marks = ",".join("?" for _ in ancestors)
                managed = conn.execute(
                    f"SELECT data,lease,physical FROM trees WHERE path IN ({marks}) OR physical=?",
                    (*ancestors, physical)).fetchone()
                if managed and recovery and managed["physical"] is None:
                    pending = self._tree(managed)
                    if (pending.get("recovery") is True and pending["lease"] == _EMPTY
                            and "checkout" not in pending and "candidate" in pending
                            and Path(pending["candidate"]["root"]) == workspace):
                        return pending
                require(not managed, "work_context_required",
                        "Use the exact work, project, checkout, session and generation")
