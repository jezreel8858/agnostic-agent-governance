"""Canonical storage DDL, also used on an in-memory reference for installer preflight."""

import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from aag.domain.errors import GovernanceError

_TABLES = (
    """CREATE TABLE windows (namespace TEXT, window TEXT, generation INTEGER, data TEXT,
       PRIMARY KEY(namespace,window))""",
    """CREATE TABLE works (work_id TEXT PRIMARY KEY, scope TEXT, reference TEXT,
       request_id TEXT, status TEXT, UNIQUE(scope,request_id))""",
    """CREATE TABLE sessions (session_ref TEXT PRIMARY KEY, work_id TEXT, role TEXT,
       correlation TEXT, request_id TEXT, UNIQUE(work_id,request_id))""",
    """CREATE TABLE trees (worktree_ref TEXT PRIMARY KEY, work_id TEXT, project_ref TEXT,
       repository TEXT, path TEXT UNIQUE, physical TEXT UNIQUE, data TEXT, lease TEXT,
       UNIQUE(work_id,repository))""",
    """CREATE TABLE links (work_id TEXT, project_ref TEXT, worktree_ref TEXT,
       data TEXT, PRIMARY KEY(work_id,project_ref,worktree_ref,data))""",
)

_DDL = (
    "CREATE TABLE aag_docs_meta(version INTEGER PRIMARY KEY)",
    "INSERT INTO aag_docs_meta VALUES (1)",
    """CREATE TABLE aag_docs(
         kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
         subject TEXT NOT NULL, scope TEXT NOT NULL, payload TEXT NOT NULL, inputs TEXT NOT NULL,
         proposed_at TEXT NOT NULL, PRIMARY KEY(kind,id,revision),
         UNIQUE(kind,id,revision,digest))""",
    """CREATE TABLE aag_doc_events(
         sequence INTEGER PRIMARY KEY,
         kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
         action TEXT NOT NULL, note TEXT NOT NULL, recorded_at TEXT NOT NULL, related_revision INTEGER,
         UNIQUE(kind,id,revision,action),
         FOREIGN KEY(kind,id,revision,digest) REFERENCES aag_docs(kind,id,revision,digest))""",
    """CREATE VIEW aag_current_docs AS
         SELECT d.* FROM aag_docs d
         WHERE EXISTS (SELECT 1 FROM aag_doc_events e WHERE e.kind=d.kind AND e.id=d.id
                       AND e.revision=d.revision AND e.action IN ('accept','replace'))
           AND NOT EXISTS (SELECT 1 FROM aag_doc_events e WHERE e.kind=d.kind AND e.id=d.id
                       AND e.revision=d.revision AND e.action IN ('withdraw','supersede'))""",
)


def initialize_coordination(conn: sqlite3.Connection) -> None:
    for ddl in _TABLES:
        conn.execute(ddl)
    conn.execute("PRAGMA user_version=1")


def initialize_documents(conn: sqlite3.Connection) -> None:
    # executescript would implicitly commit the caller's transaction.
    for statement in _DDL:
        conn.execute(statement)


def initialize_workspace(conn: sqlite3.Connection, version: int, identity: str) -> None:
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
        conn.execute("INSERT INTO workspace_binding VALUES (1, ?, ?)", (identity, version))
        conn.execute("PRAGMA user_version = 4")


def _layout(conn: sqlite3.Connection) -> tuple:
    # Compare constraints, views and indexes as well as table/column names.
    # Whitespace between tokens varies on databases initialized by earlier clients.
    schema = conn.execute(
        "SELECT type,name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY name"
    )
    definitions = tuple((kind, name, re.sub(r"'[^']*'|\s+", lambda m: m[0].strip(), sql))
                        for kind, name, sql in schema)
    return conn.execute("PRAGMA user_version").fetchone()[0], definitions


@lru_cache(maxsize=3)
def _expected(coordination: bool, documents: bool) -> tuple:
    with closing(sqlite3.connect(":memory:")) as reference:
        if coordination:
            initialize_coordination(reference)
        else:
            initialize_workspace(reference, 0, "reference")
            if documents:
                initialize_documents(reference)
        return _layout(reference)


def _direct(path: Path, *, directory: bool = False) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    regular = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else regular)):
        raise GovernanceError("incompatible_state", "Use direct local state files and directories")
    return True


def _check_coordination_records(conn: sqlite3.Connection) -> None:
    # Read the envelopes only. The runtime owns reservation and recovery rules.
    for (data,) in conn.execute(
        "SELECT data FROM windows UNION ALL SELECT data FROM trees UNION ALL SELECT data FROM links"
    ):
        if not isinstance(json.loads(data), dict):
            raise ValueError
    for (data,) in conn.execute("SELECT lease FROM trees"):
        lease = json.loads(data)
        if (not isinstance(lease, dict) or "holder" not in lease
                or type(lease.get("generation")) is not int or type(lease.get("expires")) is not int):
            raise ValueError


def _inspect(database: Path, *, coordination: bool, migrating: bool = False) -> None:
    if any(os.path.lexists(str(database) + ext) for ext in ("-wal", "-shm", "-journal")):
        raise GovernanceError("installation_busy", "Stop writers and resolve pending SQLite journals")
    if not _direct(database):
        return
    expected = "coordination v1" if coordination else "workspace v4 and optional documents v1"
    try:
        with database.open("rb") as stream:
            if stream.read(20)[18:20] == b"\x02\x02":
                raise GovernanceError("installation_busy", "Resolve SQLite WAL mode before switching")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            docs = bool(conn.execute(
                "SELECT 1 FROM sqlite_schema WHERE name='aag_docs_meta'"
            ).fetchone())
            if _layout(conn) != _expected(coordination, docs):
                raise ValueError
            if coordination:
                _check_coordination_records(conn)
            if docs and conn.execute("SELECT version FROM aag_docs_meta LIMIT 2").fetchall() != [(1,)]:
                raise ValueError
            if not coordination and not conn.execute(
                "SELECT 1 FROM workspace_binding WHERE id=1 AND length(directory_id)>0"
            ).fetchone():
                raise ValueError
            if conn.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                raise ValueError
            if migrating:
                # A new config changes the coordination namespace. A copied database
                # also has a new physical evidence scope, even for the same checkout.
                tables = (("windows", "works", "sessions", "trees", "links") if coordination else
                          ("runs", "events", "tasks", "task_runs", "plans", "plan_bindings", "plan_records")
                          + (("aag_docs", "aag_doc_events") if docs else ()))
                if any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in tables):
                    raise GovernanceError(
                        "migration_identity_bound",
                        "Estado vinculado à configuração ou ao banco original. Preserve a instalação "
                        "anterior e use-a para continuar o trabalho. Instale separadamente, sem migrar, "
                        "com outro runtime e sem compartilhar servidores ou edições em andamento.")
    except GovernanceError:
        raise
    except (sqlite3.Error, ValueError, TypeError, OSError, RecursionError) as exc:
        raise GovernanceError("incompatible_state", f"Expected readable {expected}. "
                              "State left untouched.") from exc


def inspect_state(state: Path, *, migrating: bool = False) -> None:
    """No creation, recovery, binding or migration of customer databases."""
    if not _direct(state, directory=True):
        return
    _inspect(state / "coordination.sqlite3", coordination=True, migrating=migrating)
    projects = state / "workspaces"
    if _direct(projects, directory=True):
        for project in projects.iterdir():
            if _direct(project, directory=True):
                _inspect(project / "runs.sqlite3", coordination=False, migrating=migrating)
