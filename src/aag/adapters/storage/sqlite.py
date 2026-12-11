"""Local transactional run storage with revision checks and command idempotency."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.lifecycle import transition
from aag.domain.serialization import json_copy


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    """One database per canonical workspace; not a remote or shared-network service."""

    def __init__(self, database: Path):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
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
                conn.execute("PRAGMA user_version = 1")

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

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict:
        result = {"schema_version": "1", **dict(row)}
        for name in ("request", "policy", "host", "authorization", "result"):
            value = result.pop(name + "_json")
            result[name] = None if value is None else json.loads(value)
        return result

    def get(self, run_id: str) -> dict:
        try:
            with sqlite3.connect(self.database, timeout=5) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        except sqlite3.Error as exc:
            raise GovernanceError("storage_unavailable", str(exc)) from exc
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
                if (existing["request_digest"] != request_digest
                        or existing["policy_digest"] != policy_digest
                        or existing["project_digest"] != project_digest):
                    raise GovernanceError(
                        "idempotency_conflict", "request_id was already used for different content"
                    )
                return self._decode(existing)
            run_id, now = str(uuid.uuid4()), _now()
            conn.execute(
                """INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, ?, ?)""",
                (run_id, request["request_id"], request_digest, policy_digest, project_digest,
                 _json(request), _json(policy), _json(host), status, now, now),
            )
            conn.execute("INSERT INTO events VALUES (NULL, ?, 0, ?, ?, ?)",
                         (run_id, "prepared", _json({"status": status}), now))
        return self.get(run_id)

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
                unresolved = conn.execute(
                    "SELECT run_id FROM runs WHERE status IN ('running', 'needs_reconciliation') "
                    "AND run_id <> ? LIMIT 1", (run_id,),
                ).fetchone()
                if unresolved is not None:
                    raise GovernanceError("workspace_busy", unresolved["run_id"])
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
        with sqlite3.connect(self.database, timeout=5) as conn:
            conn.row_factory = sqlite3.Row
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

        The caller validates the phase and remaining budget before reserving a
        send or poll. Persist the checkpoint before the remote call. A retry with
        an old revision must inspect the stored progress rather than repeat it.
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
