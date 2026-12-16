"""Transactional runs, task proposals and collaboration artifacts per workspace."""

from __future__ import annotations

import json
import re
import sqlite3
import stat
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from aag.adapters.storage.discovery import pending_items
from aag.adapters.storage.documents import DocumentStore
from aag.adapters.storage.paths import directory_id
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_EFFECT
from aag.domain.lifecycle import transition
from aag.domain.models import Authorization
from aag.domain.serialization import canonical_digest, canonical_json, json_copy
from aag.domain.tasks import task_identity as _task_identity

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_TASK_OPERATION_FIELDS = frozenset({
    "role", "request", "request_digest", "policy", "policy_digest",
    "project_digest", "host", "status",
})


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(value: str) -> None:
    if type(value) is not str or not _DIGEST.fullmatch(value):
        raise GovernanceError("invalid_task_digest", "Expected a lowercase SHA-256 digest")


def _workspace_identity(workspace: Path) -> str:
    try:
        info = workspace.lstat()
    except OSError as exc:
        raise GovernanceError("workspace_identity_unavailable", "Cannot inspect workspace directory") from exc
    identity = directory_id(info)
    if (identity is None or not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise GovernanceError("workspace_identity_unavailable", "No usable workspace directory ID")
    # Birth time can distinguish recycled IDs on filesystems exposing it. Directory
    # modification and metadata-change times vary during ordinary work.
    return f"{identity}:{getattr(info, 'st_birthtime_ns', '')}"


def workspace_evidence_scope(database: Path, workspace: Path, expected: str | None = None) -> str:
    """Observe physical binding before opening or initializing any SQLite file."""
    try:
        info = database.lstat()
        identity = directory_id(info)
        if (not identity or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or database.resolve() != database):
            raise GovernanceError("storage_unavailable", "Expected the direct workspace database")
        actual = _workspace_identity(workspace)
        if expected is not None and actual != expected:
            raise GovernanceError("workspace_identity_mismatch", "Workspace directory has changed")
        return canonical_digest({"directory": actual, "file": identity,
                                 "created": getattr(info, "st_birthtime_ns", None),
                                 "database": str(database)})
    except OSError as exc:
        raise GovernanceError("storage_unavailable", "Cannot identify the workspace database") from exc


def _check_binding(conn: sqlite3.Connection, workspace: Path, identity: str) -> int:
    row = conn.execute("SELECT directory_id, legacy_version FROM workspace_binding WHERE id=1").fetchone()
    if (row is None or row["directory_id"] != identity
            or _workspace_identity(workspace) != identity):
        raise GovernanceError("workspace_identity_mismatch",
                              "Workspace differs from stored state. Restore the original directory "
                              "or use a distinct path for the new checkout")
    return row["legacy_version"]


def inspect_database(database: Path, workspace: Path) -> int | None:
    """Inspect the v4 binding without creating, migrating or recovering a database."""
    identity = _workspace_identity(workspace)
    try:
        try:
            info = database.lstat()
        except FileNotFoundError:
            return None
        if (not stat.S_ISREG(info.st_mode) or database.resolve() != database or info.st_nlink != 1):
            raise GovernanceError("project_redirected", "Use a direct workspace database")
        # This store uses rollback journals. Do not open a live WAL in read-only
        # mode as SQLite can still create -shm files on a writable volume.
        with database.open("rb") as stream:
            header = stream.read(20)
        if header[18:20] == b"\x02\x02" or Path(str(database) + "-wal").exists():
            raise GovernanceError("storage_unavailable", "Inspect WAL state with the operator")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version in (1, 2, 3):
                raise GovernanceError("workspace_identity_required",
                                      "Verify the original workspace before using bind-legacy-state")
            if version != 4:
                raise GovernanceError("unsupported_database_version", str(version))
            _check_binding(conn, workspace, identity)
            return version
    except (sqlite3.Error, OSError) as exc:
        raise GovernanceError("storage_unavailable", "Cannot inspect workspace state") from exc


class RunStore:
    """One database per canonical workspace; not a remote or shared-network service."""

    def __init__(self, database: Path, *, workspace: Path, bind_legacy: bool = False):
        self.database = database
        self.workspace = workspace
        self.workspace_identity = _workspace_identity(workspace)
        if bind_legacy and not database.is_file():
            raise GovernanceError("legacy_state_missing", "Expected an existing legacy workspace database")
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction(opening=True) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4):
                raise GovernanceError("unsupported_database_version", str(version))
            if 1 <= version <= 3 and not bind_legacy:
                raise GovernanceError("workspace_identity_required",
                                      "Verify the original workspace before using bind-legacy-state")
            if version == 0 and bind_legacy:
                raise GovernanceError("legacy_state_missing", "Expected a v1, v2 or v3 database")
            if version == 0:
                conn.execute("""CREATE TABLE runs (
                    run_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
                    request_digest TEXT NOT NULL, policy_digest TEXT NOT NULL,
                    project_digest TEXT NOT NULL, request_json TEXT NOT NULL,
                    policy_json TEXT NOT NULL, host_json TEXT NOT NULL,
                    status TEXT NOT NULL, revision INTEGER NOT NULL,
                    authorization_json TEXT, result_json TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                )""")
                conn.execute("""CREATE TABLE events (
                    event_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES runs(run_id),
                    UNIQUE(run_id, revision)
                )""")
                conn.execute(
                    "CREATE UNIQUE INDEX one_running ON runs((1)) WHERE status = 'running'"
                )
            if version < 2:
                # Additive migration: existing v1 rows, events and run identities survive.
                conn.execute("""CREATE TABLE tasks (
                    schema_version TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    proposal_revision INTEGER NOT NULL CHECK(proposal_revision >= 1),
                    input_digest TEXT NOT NULL, proposal_digest TEXT NOT NULL,
                    proposal_json TEXT NOT NULL, operations_digest TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK(revision >= 0),
                    approval_json TEXT, completion_json TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY(task_id, proposal_revision)
                )""")
                conn.execute("""CREATE TABLE task_runs (
                    task_id TEXT NOT NULL, proposal_revision INTEGER NOT NULL,
                    position INTEGER NOT NULL CHECK(position >= 0), role TEXT NOT NULL,
                    run_id TEXT NOT NULL UNIQUE,
                    PRIMARY KEY(task_id, proposal_revision, position),
                    FOREIGN KEY(task_id, proposal_revision)
                        REFERENCES tasks(task_id, proposal_revision),
                    FOREIGN KEY(run_id) REFERENCES runs(run_id)
                )""")
                conn.execute("PRAGMA user_version = 2")
            if version < 3:
                # Collaboration is append-only. No operational snapshot is rewritten.
                conn.execute("""CREATE TABLE plans (
                    plan_id TEXT NOT NULL, plan_revision INTEGER NOT NULL CHECK(plan_revision >= 1),
                    plan_digest TEXT NOT NULL, plan_json TEXT NOT NULL,
                    PRIMARY KEY(plan_id, plan_revision)
                )""")
                conn.execute("""CREATE TABLE plan_bindings (
                    task_id TEXT NOT NULL, proposal_revision INTEGER NOT NULL,
                    plan_id TEXT NOT NULL, plan_revision INTEGER NOT NULL, plan_task_id TEXT NOT NULL,
                    PRIMARY KEY(task_id, proposal_revision),
                    FOREIGN KEY(task_id, proposal_revision) REFERENCES tasks(task_id, proposal_revision),
                    FOREIGN KEY(plan_id, plan_revision) REFERENCES plans(plan_id, plan_revision)
                )""")
                conn.execute("""CREATE TABLE plan_records (
                    plan_id TEXT NOT NULL, plan_revision INTEGER NOT NULL,
                    position INTEGER NOT NULL CHECK(position >= 1), record_id TEXT NOT NULL,
                    task_id TEXT NOT NULL, record_json TEXT NOT NULL, observation_json TEXT,
                    PRIMARY KEY(plan_id, plan_revision, position),
                    UNIQUE(plan_id, plan_revision, record_id),
                    FOREIGN KEY(plan_id, plan_revision) REFERENCES plans(plan_id, plan_revision)
                )""")
                conn.execute("""CREATE INDEX records_by_plan_task
                    ON plan_records(plan_id, plan_revision, task_id, position)""")
                conn.execute("PRAGMA user_version = 3")
            if version < 4:
                conn.execute("""CREATE TABLE workspace_binding (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    directory_id TEXT NOT NULL,
                    legacy_version INTEGER NOT NULL CHECK(legacy_version BETWEEN 0 AND 3)
                )""")
                conn.execute("INSERT INTO workspace_binding VALUES (1, ?, ?)", (self.workspace_identity, version))
                conn.execute("PRAGMA user_version = 4")
            self.legacy_version = self._check_workspace(conn)
            if version == 4 and bind_legacy:
                raise GovernanceError("workspace_already_bound", "This database already has a workspace binding")

    def document_store(self) -> DocumentStore:
        return DocumentStore(self._read_connection, self._transaction, self.evidence_scope)

    def _check_workspace(self, conn: sqlite3.Connection) -> int:
        return _check_binding(conn, self.workspace, self.workspace_identity)

    def evidence_scope(self) -> str:
        """Bind optional continuity references to this physical workspace and store."""
        return workspace_evidence_scope(self.database, self.workspace, self.workspace_identity)

    @contextmanager
    def _transaction(self, *, opening: bool = False):
        conn = None
        try:
            conn = sqlite3.connect(self.database, timeout=5, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE")
            if not opening:
                self._check_workspace(conn)
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            raise GovernanceError("storage_conflict", str(exc)) from exc
        except BaseException:
            if conn is not None:
                conn.rollback()
            raise
        finally:
            if conn is not None:
                conn.close()

    @contextmanager
    def _read_connection(self):
        try:
            with closing(sqlite3.connect(self.database, timeout=5)) as conn, conn:
                conn.row_factory = sqlite3.Row
                # Check the binding and read operational data in the same snapshot.
                conn.execute("BEGIN")
                self._check_workspace(conn)
                yield conn
        except sqlite3.Error as exc:
            raise GovernanceError("storage_unavailable", str(exc)) from exc

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict:
        result = {"schema_version": "1", **dict(row)}
        for name in ("request", "policy", "host", "authorization", "result"):
            value = result.pop(name + "_json")
            result[name] = None if value is None else json.loads(value)
        return result

    @staticmethod
    def _task_row(conn: sqlite3.Connection, task_id: str,
                  proposal_revision: int) -> sqlite3.Row:
        row = conn.execute(
            """SELECT tasks.*, proposal_revision = (
                SELECT MAX(current.proposal_revision) FROM tasks AS current
                WHERE current.task_id = tasks.task_id
            ) AS is_current FROM tasks WHERE task_id=? AND proposal_revision=?""",
            (task_id, proposal_revision),
        ).fetchone()
        if row is None:
            raise GovernanceError("task_not_found", f"{task_id}@{proposal_revision}")
        return row

    @staticmethod
    def _decode_task(row: sqlite3.Row) -> dict:
        result = dict(row)
        result.pop("operations_digest")
        result["is_current"] = bool(result["is_current"])
        for name in ("proposal", "approval", "completion"):
            value = result.pop(name + "_json")
            result[name] = None if value is None else json.loads(value)
        return result

    @staticmethod
    def _insert_run(conn: sqlite3.Connection, *, request: dict, request_digest: str,
                    policy: dict, policy_digest: str, project_digest: str,
                    host: dict, status: str, task: dict | None = None) -> str:
        run_id, now = str(uuid.uuid4()), _now()
        conn.execute(
            """INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, ?, ?)""",
            (run_id, request["request_id"], request_digest, policy_digest, project_digest,
             _json(request), _json(policy), _json(host), status, now, now),
        )
        conn.execute("INSERT INTO events VALUES (NULL, ?, 0, ?, ?, ?)",
                     (run_id, "prepared", _json({"status": status, **(task or {})}), now))
        return run_id

    def get(self, run_id: str) -> dict:
        with self._read_connection() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise GovernanceError("run_not_found", run_id)
        return self._decode(row)

    def prepare(self, *, request: dict, request_digest: str, policy: dict,
                policy_digest: str, project_digest: str, host: dict, status: str) -> dict:
        with self._transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM runs WHERE request_id = ?", (request["request_id"],)
            ).fetchone()
            if existing is not None:
                if conn.execute("SELECT 1 FROM task_runs WHERE run_id=?",
                                (existing["run_id"],)).fetchone():
                    raise GovernanceError("task_run_conflict", "The request belongs to a task")
                if (existing["request_digest"] != request_digest
                        or existing["policy_digest"] != policy_digest
                        or existing["project_digest"] != project_digest):
                    raise GovernanceError(
                        "idempotency_conflict", "request_id was already used for different content"
                    )
                return self._decode(existing)
            run_id = self._insert_run(
                conn, request=request, request_digest=request_digest, policy=policy,
                policy_digest=policy_digest, project_digest=project_digest,
                host=host, status=status,
            )
        return self.get(run_id)

    @staticmethod
    def _blocking_run(conn: sqlite3.Connection, *, local: bool) -> str | None:
        """Only an uncertain, exclusively remote effect can coexist with local work."""
        rows = conn.execute(
            "SELECT run_id,status,request_json,request_digest FROM runs "
            "WHERE status IN ('running','needs_reconciliation') ORDER BY created_at,run_id"
        )
        for row in rows:
            if local and row["status"] == "needs_reconciliation":
                request = json.loads(row["request_json"])
                if (request.get("capability") == KNOWLEDGE_CAPABILITY
                        and request.get("effect") == KNOWLEDGE_EFFECT
                        and request.get("targets") == []
                        and isinstance(request.get("remote"), dict) and request["remote"]
                        and canonical_digest(request) == row["request_digest"]):
                    continue
            return row["run_id"]
        return None

    def local_blocker(self) -> str | None:
        with self._read_connection() as conn:
            return self._blocking_run(conn, local=True)

    def advance(self, run_id: str, expected_revision: int, next_state: str, *,
                authorization: dict | None = None, result: dict | None = None,
                evidence: dict | None = None) -> dict:
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                raise GovernanceError("run_not_found", run_id)
            if row["revision"] != expected_revision:
                raise GovernanceError("revision_conflict", "Execution changed concurrently")
            transition(row["status"], next_state, evidence=evidence)
            if next_state == "running":
                bound = conn.execute(
                    "SELECT task_id,proposal_revision FROM task_runs WHERE run_id=?", (run_id,),
                ).fetchone()
                if bound is not None:
                    task = self._task_row(conn, bound["task_id"], bound["proposal_revision"])
                    if not task["is_current"]:
                        raise GovernanceError("task_superseded", "Prepare or use the current task revision")
                request = json.loads(row["request_json"])
                local = request.get("effect") in ("read", "write", "execute") and "remote" not in request
                unresolved = self._blocking_run(conn, local=local)
                if unresolved is not None:
                    raise GovernanceError("workspace_busy", unresolved)
            now, revision = _now(), expected_revision + 1
            conn.execute(
                """UPDATE runs SET status=?, revision=?, authorization_json=?, result_json=?,
                updated_at=? WHERE run_id=? AND revision=?""",
                (next_state, revision,
                 row["authorization_json"] if authorization is None else _json(authorization),
                 row["result_json"] if result is None else _json(result), now, run_id,
                 expected_revision),
            )
            conn.execute("INSERT INTO events VALUES (NULL, ?, ?, ?, ?, ?)",
                         (run_id, revision, next_state, _json(evidence or {}), now))
        return self.get(run_id)

    def events(self, run_id: str) -> list[dict]:
        self.get(run_id)
        with self._read_connection() as conn:
            rows = conn.execute(
                "SELECT revision,kind,payload_json,created_at FROM events "
                "WHERE run_id=? ORDER BY revision", (run_id,),
            ).fetchall()
        return [{"revision": row["revision"], "kind": row["kind"],
                 "payload": json.loads(row["payload_json"]), "created_at": row["created_at"]}
                for row in rows]

    def checkpoint(self, run_id: str, expected_revision: int, *,
                   result: dict, evidence: dict) -> dict:
        """Record progress or a reserved attempt without changing the operation state.

        The caller owns the workspace lock and checks the phase and budget.
        A callback on another thread uses only this short SQLite transaction.
        Commit the reservation and its event before returning to the adapter.
        """
        if (type(expected_revision) is not int
                or not 0 <= expected_revision < (1 << 63) - 1):
            raise GovernanceError("invalid_revision", "Expected a supported nonnegative run revision")
        result, evidence = json_copy(result), json_copy(evidence)
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                raise GovernanceError("run_not_found", run_id)
            if row["revision"] != expected_revision:
                raise GovernanceError("revision_conflict", "Execution changed concurrently")
            if row["status"] not in {"running", "needs_reconciliation"}:
                raise GovernanceError("invalid_checkpoint_state", "Only active or uncertain runs accept progress")
            revision, now = expected_revision + 1, _now()
            conn.execute(
                """UPDATE runs SET revision=?,result_json=?,updated_at=?
                WHERE run_id=? AND revision=?""",
                (revision, _json(result), now, run_id, expected_revision),
            )
            conn.execute("INSERT INTO events VALUES (NULL, ?, ?, 'checkpoint', ?, ?)",
                         (run_id, revision, _json(evidence), now))
            return self._decode(conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone())

    def prepare_task(self, *, task_id: str, proposal_revision: int, input_digest: str,
                     proposal_digest: str, proposal: dict, operations: list[dict],
                     schema_version: str = "1") -> dict:
        """Insert a proposal and fresh child runs atomically; never adopt existing runs."""
        _task_identity(task_id, proposal_revision)
        if schema_version != "1":
            raise GovernanceError("unsupported_schema_version", "Task schema_version must be '1'")
        _digest(input_digest)
        _digest(proposal_digest)
        proposal = json_copy(proposal)
        if canonical_digest(proposal) != proposal_digest:
            raise GovernanceError("proposal_digest_mismatch", "The complete proposal digest differs")
        if type(operations) is not list or not operations:
            raise GovernanceError("invalid_task_operations", "A task requires explicit child operations")
        operations = json_copy({"operations": operations})["operations"]
        seen = set()
        for operation in operations:
            if (type(operation) is not dict or set(operation) != _TASK_OPERATION_FIELDS
                    or type(operation["role"]) is not str
                    or operation["role"] not in {"apply", "verify"}
                    or operation["status"] != "pending_approval"
                    or any(type(operation[name]) is not dict for name in ("request", "policy", "host"))):
                raise GovernanceError("invalid_task_operations", "Expected evaluated pending task operations")
            request_id = operation["request"].get("request_id")
            if type(request_id) is not str or not request_id or request_id in seen:
                raise GovernanceError("invalid_task_operations", "Child request identities must be unique")
            seen.add(request_id)
            for name in ("request", "policy"):
                if canonical_digest(operation[name]) != operation[name + "_digest"]:
                    raise GovernanceError("invalid_task_digest", "Child snapshot digest differs")
            _digest(operation["project_digest"])
        operations_digest = canonical_digest({"operations": operations})
        with self._transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM tasks WHERE task_id=? AND proposal_revision=?",
                (task_id, proposal_revision),
            ).fetchone()
            if existing is not None:
                if (existing["input_digest"] != input_digest
                        or existing["proposal_digest"] != proposal_digest
                        or existing["proposal_json"] != _json(proposal)
                        or existing["operations_digest"] != operations_digest):
                    raise GovernanceError("idempotency_conflict", "Task revision already has different content")
                return self._decode_task(self._task_row(conn, task_id, proposal_revision))
            latest = conn.execute(
                "SELECT MAX(proposal_revision) FROM tasks WHERE task_id=?", (task_id,),
            ).fetchone()[0]
            if proposal_revision != (latest or 0) + 1:
                raise GovernanceError("proposal_revision_conflict", "New proposals must use the next revision")
            unresolved = conn.execute(
                """SELECT runs.run_id FROM task_runs JOIN runs USING(run_id)
                WHERE task_runs.task_id=? AND runs.status IN ('running','needs_reconciliation')
                LIMIT 1""", (task_id,),
            ).fetchone()
            if unresolved is not None:
                raise GovernanceError("task_unresolved", unresolved["run_id"])
            now = _now()
            conn.execute(
                """INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, ?, ?)""",
                (schema_version, task_id, proposal_revision, input_digest, proposal_digest,
                 _json(proposal), operations_digest, now, now),
            )
            origin = {"task_id": task_id, "proposal_revision": proposal_revision,
                      "proposal_digest": proposal_digest}
            for position, operation in enumerate(operations):
                if conn.execute("SELECT 1 FROM runs WHERE request_id=?",
                                (operation["request"]["request_id"],)).fetchone():
                    raise GovernanceError("task_run_conflict", "A child request_id already exists")
                run_id = self._insert_run(
                    conn, **{key: value for key, value in operation.items() if key != "role"},
                    task={**origin, "position": position, "role": operation["role"]},
                )
                conn.execute("INSERT INTO task_runs VALUES (?, ?, ?, ?, ?)",
                             (task_id, proposal_revision, position, operation["role"], run_id))
            return self._decode_task(self._task_row(conn, task_id, proposal_revision))

    def get_task(self, task_id: str, proposal_revision: int) -> dict:
        _task_identity(task_id, proposal_revision)
        with self._read_connection() as conn:
            return self._decode_task(self._task_row(conn, task_id, proposal_revision))

    def task_runs(self, task_id: str, proposal_revision: int) -> list[dict]:
        _task_identity(task_id, proposal_revision)
        with self._read_connection() as conn:
            self._task_row(conn, task_id, proposal_revision)
            rows = conn.execute(
                """SELECT runs.*, task_runs.position, task_runs.role
                FROM task_runs JOIN runs USING(run_id)
                WHERE task_id=? AND proposal_revision=? ORDER BY position""",
                (task_id, proposal_revision),
            ).fetchall()
        result = []
        for row in rows:
            run = dict(row)
            position, role = run.pop("position"), run.pop("role")
            result.append({"position": position, "role": role, "run": self._decode(run)})
        return result

    def task_for_run(self, run_id: str) -> dict | None:
        with self._read_connection() as conn:
            row = conn.execute(
                """SELECT task_id,proposal_revision,position,role,
                proposal_revision = (
                    SELECT MAX(tasks.proposal_revision) FROM tasks
                    WHERE tasks.task_id=task_runs.task_id
                ) AS is_current FROM task_runs WHERE run_id=?""", (run_id,),
            ).fetchone()
        if row is None:
            return None
        return {**dict(row), "is_current": bool(row["is_current"])}

    def approve_task(self, task_id: str, proposal_revision: int, expected_revision: int,
                     expected_digest: str, actor: str) -> dict:
        """The trusted operator path approves all child request digests in one transaction."""
        _task_identity(task_id, proposal_revision)
        with self._transaction() as conn:
            task = self._task_row(conn, task_id, proposal_revision)
            if task["proposal_digest"] != expected_digest:
                raise GovernanceError("approval_digest_mismatch", "Review the exact task proposal")
            if not task["is_current"]:
                raise GovernanceError("task_superseded", "Approve the current task revision")
            if task["revision"] != expected_revision:
                raise GovernanceError("revision_conflict", "Task changed concurrently")
            if task["approval_json"] is not None:
                return self._decode_task(task)
            rows = conn.execute(
                """SELECT runs.* FROM task_runs JOIN runs USING(run_id)
                WHERE task_id=? AND proposal_revision=? ORDER BY position""",
                (task_id, proposal_revision),
            ).fetchall()
            if not rows or task["completion_json"] is not None:
                raise GovernanceError("task_not_pending", "Task cannot be approved")
            approval_id, now = str(uuid.uuid4()), _now()
            approval = {"schema_version": "1", "authorization_id": approval_id,
                        "task_id": task_id, "proposal_revision": proposal_revision,
                        "proposal_digest": expected_digest, "actor": actor,
                        "source": "local_operator", "approved_at": now}
            for run in rows:
                transition(run["status"], "ready")
                authorization = Authorization(approval_id, run["request_digest"],
                                              actor, "local_operator").to_dict()
                revision = run["revision"] + 1
                conn.execute(
                    """UPDATE runs SET status='ready',revision=?,authorization_json=?,updated_at=?
                    WHERE run_id=? AND revision=?""",
                    (revision, _json(authorization), now, run["run_id"], run["revision"]),
                )
                conn.execute("INSERT INTO events VALUES (NULL, ?, ?, 'ready', ?, ?)",
                             (run["run_id"], revision, _json(approval), now))
            conn.execute(
                """UPDATE tasks SET approval_json=?,revision=revision+1,updated_at=?
                WHERE task_id=? AND proposal_revision=? AND revision=?""",
                (_json(approval), now, task_id, proposal_revision, expected_revision),
            )
            return self._decode_task(self._task_row(conn, task_id, proposal_revision))

    def record_task_completion(self, task_id: str, proposal_revision: int,
                               expected_revision: int, completion: dict) -> dict:
        """Persist an application-verified completion once, using the task CAS revision."""
        _task_identity(task_id, proposal_revision)
        completion = json_copy(completion)
        with self._transaction() as conn:
            task = self._task_row(conn, task_id, proposal_revision)
            if not task["is_current"]:
                raise GovernanceError("task_superseded", "Complete the current task revision")
            if task["revision"] != expected_revision:
                raise GovernanceError("revision_conflict", "Task changed concurrently")
            if task["completion_json"] is not None:
                if task["completion_json"] != _json(completion):
                    raise GovernanceError("idempotency_conflict", "Task completion is immutable")
                return self._decode_task(task)
            unfinished = conn.execute(
                """SELECT runs.run_id FROM task_runs JOIN runs USING(run_id)
                WHERE task_id=? AND proposal_revision=?
                AND runs.status <> 'succeeded' LIMIT 1""",
                (task_id, proposal_revision),
            ).fetchone()
            if unfinished is not None or task["approval_json"] is None:
                raise GovernanceError("task_incomplete", "All approved child operations must succeed")
            conn.execute(
                """UPDATE tasks SET completion_json=?,revision=revision+1,updated_at=?
                WHERE task_id=? AND proposal_revision=? AND revision=?""",
                (_json(completion), _now(), task_id, proposal_revision, expected_revision),
            )
            return self._decode_task(self._task_row(conn, task_id, proposal_revision))

    def active_runs(self) -> list[dict]:
        with self._read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE status IN ('running','needs_reconciliation') "
                "ORDER BY created_at,run_id",
            ).fetchall()
        return [self._decode(row) for row in rows]

    def pending(self, limit: int) -> list[dict]:
        with self._read_connection() as conn:
            return pending_items(conn, limit)

    @staticmethod
    def _latest_plan_revision(conn: sqlite3.Connection, plan_id: str) -> int:
        return conn.execute(
            "SELECT MAX(plan_revision) FROM plans WHERE plan_id=?", (plan_id,),
        ).fetchone()[0] or 0

    def register_plan(self, plan: dict) -> None:
        """Register a validated revision and reserve its governed links atomically."""
        payload = canonical_json(plan)
        plan = json.loads(payload)
        digest = canonical_digest(plan)
        identity = plan["plan_id"], plan["plan_revision"]
        with self._transaction() as conn:
            previous = conn.execute(
                "SELECT plan_digest,plan_json FROM plans WHERE plan_id=? AND plan_revision=?", identity,
            ).fetchone()
            if previous is not None:
                if previous["plan_digest"] != digest or previous["plan_json"] != payload:
                    raise GovernanceError("idempotency_conflict", "Plan revision already has different content")
                return
            if plan["plan_revision"] != self._latest_plan_revision(conn, plan["plan_id"]) + 1:
                raise GovernanceError("plan_revision_conflict", "New plans must use the next revision")
            conn.execute("INSERT INTO plans VALUES (?, ?, ?, ?)", (*identity, digest, payload))
            for task in plan["tasks"]:
                if "bounded_change" not in task:
                    continue
                binding = task["bounded_change"]
                proposal = binding["task_id"], binding["proposal_revision"]
                current = conn.execute(
                    """SELECT proposal_revision,proposal_digest FROM tasks WHERE task_id=?
                    ORDER BY proposal_revision DESC LIMIT 1""", (binding["task_id"],),
                ).fetchone()
                if (current is None or current["proposal_revision"] != binding["proposal_revision"]
                        or current["proposal_digest"] != binding["proposal_digest"]):
                    raise GovernanceError("task_binding_conflict", "Expected the current exact proposal")
                # The first link owns this proposal across revisions of the same plan task.
                owner = conn.execute(
                    "SELECT plan_id,plan_task_id FROM plan_bindings WHERE task_id=? AND proposal_revision=?",
                    proposal,
                ).fetchone()
                if owner is None:
                    conn.execute("INSERT INTO plan_bindings VALUES (?, ?, ?, ?, ?)",
                                 (*proposal, *identity, task["task_id"]))
                elif tuple(owner) != (plan["plan_id"], task["task_id"]):
                    raise GovernanceError("task_binding_conflict", "Proposal belongs to another plan task")

    def get_plan(self, plan_id: str, plan_revision: int | None = None) -> dict:
        with self._read_connection() as conn:
            row = conn.execute(
                """SELECT * FROM plans WHERE plan_id=? AND (? IS NULL OR plan_revision=?)
                ORDER BY plan_revision DESC LIMIT 1""", (plan_id, plan_revision, plan_revision),
            ).fetchone()
        if row is None:
            raise GovernanceError("plan_not_found", plan_id)
        return self._decode_plan(row)

    @staticmethod
    def _decode_plan(row: sqlite3.Row) -> dict:
        plan = json.loads(row["plan_json"])
        if (plan["plan_id"] != row["plan_id"] or plan["plan_revision"] != row["plan_revision"]
                or canonical_digest(plan) != row["plan_digest"]):
            raise GovernanceError("stored_plan_mismatch", "Stored plan identity or digest differs")
        return plan

    def plan_page(self, query: str, limit: int, after: str | None) -> list[dict]:
        """Indexed keyset page of latest revisions. Never read records or observe inputs."""
        needle = query.casefold()

        def matches(plan_id: str, payload: str) -> bool:
            # Unicode literal search, including on SQLite builds without JSON extensions.
            return needle in plan_id.casefold() or needle in json.loads(payload)["objective"].casefold()

        with self._read_connection() as conn:
            conn.create_function("matches_plan", 2, matches, deterministic=True)
            rows = conn.execute("""
                SELECT p.* FROM plans p WHERE p.plan_id > ?
                AND NOT EXISTS (SELECT 1 FROM plans newer WHERE newer.plan_id = p.plan_id
                                AND newer.plan_revision > p.plan_revision)
                AND (? = '' OR matches_plan(p.plan_id, p.plan_json))
                ORDER BY p.plan_id COLLATE BINARY ASC LIMIT ?
            """, (after or "", needle, limit))
            return [{"plan_id": row["plan_id"], "plan_revision": row["plan_revision"],
                     "plan_digest": row["plan_digest"], "objective": self._decode_plan(row)["objective"]}
                    for row in rows]

    @staticmethod
    def _plan_version(conn: sqlite3.Connection, identity: tuple[str, int]) -> int:
        return conn.execute(
            "SELECT COUNT(*) FROM plan_records WHERE plan_id=? AND plan_revision=?", identity,
        ).fetchone()[0]

    def check_plan_version(self, plan_id: str, plan_revision: int, version: int) -> None:
        """Recheck both append-only counters in one read snapshot after observation."""
        with self._read_connection() as conn:
            if (self._latest_plan_revision(conn, plan_id) != plan_revision
                    or self._plan_version(conn, (plan_id, plan_revision)) != version):
                raise GovernanceError("revision_conflict", "Plan revision or progress changed during observation")

    def plan_history(self, plan_id: str, plan_revision: int, task_id: str | None = None,
                     record_id: str | None = None) -> tuple[int, list[dict]]:
        """Read the global CAS version and only the requested task's facts in one snapshot."""
        identity = plan_id, plan_revision
        with self._read_connection() as conn:
            if record_id is not None:
                owner = conn.execute(
                    "SELECT task_id FROM plan_records WHERE plan_id=? AND plan_revision=? AND record_id=?",
                    (*identity, record_id),
                ).fetchone()
                if owner is None or (task_id is not None and task_id != owner["task_id"]):
                    raise GovernanceError("plan_record_not_found", record_id)
                task_id = owner["task_id"]
            query = "SELECT record_json,observation_json FROM plan_records WHERE plan_id=? AND plan_revision=?"
            if task_id is None:
                rows = conn.execute(query + " ORDER BY position", identity).fetchall()
                version = len(rows)
            else:
                rows = conn.execute(query + " AND task_id=? ORDER BY position", (*identity, task_id)).fetchall()
                version = self._plan_version(conn, identity)
        return version, [{**json.loads(record), "observation": json.loads(observed) if observed else None}
                         for record, observed in rows]

    def append_plan_record(self, record: dict, observation: dict | None) -> int:
        """Append a fact by CAS. An exact replay never replaces its original observation."""
        payload = canonical_json(record)
        record = json.loads(payload)
        observed = canonical_json(observation) if observation is not None else None
        identity = record["plan_id"], record["plan_revision"]
        with self._transaction() as conn:
            previous = conn.execute(
                """SELECT position,record_json FROM plan_records
                WHERE plan_id=? AND plan_revision=? AND record_id=?""", (*identity, record["record_id"]),
            ).fetchone()
            if previous is not None:
                if previous["record_json"] != payload:
                    raise GovernanceError("idempotency_conflict", "Record ID already has different content")
                return previous["position"]
            latest = self._latest_plan_revision(conn, record["plan_id"])
            if record["plan_revision"] > latest:
                raise GovernanceError("plan_not_found", record["plan_id"])
            if record["plan_revision"] != latest:
                raise GovernanceError("plan_superseded", "Record against the current plan revision")
            version = self._plan_version(conn, identity)
            if type(record["expected_version"]) is not int or record["expected_version"] != version:
                raise GovernanceError("revision_conflict", "Plan progress changed concurrently")
            if version >= 256:
                raise GovernanceError("plan_record_limit", "At most 256 records per plan revision")
            conn.execute("INSERT INTO plan_records VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (*identity, version + 1, record["record_id"], record["task_id"], payload, observed))
            return version + 1
