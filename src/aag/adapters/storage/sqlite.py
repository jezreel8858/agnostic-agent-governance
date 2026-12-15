"""Transactional runs and immutable task proposals in a workspace-local database."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_EFFECT
from aag.domain.lifecycle import transition
from aag.domain.models import Authorization
from aag.domain.serialization import canonical_digest, json_copy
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


class RunStore:
    """One database per canonical workspace; not a remote or shared-network service."""

    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2):
                raise GovernanceError("unsupported_database_version", str(version))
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

    @contextmanager
    def _transaction(self):
        conn = None
        try:
            conn = sqlite3.connect(self.database, timeout=5, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE")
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
            with closing(sqlite3.connect(self.database, timeout=5)) as conn:
                conn.row_factory = sqlite3.Row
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
