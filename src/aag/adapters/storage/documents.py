"""Optional, additive document tables inside the identity-bound v4 workspace database."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from aag.domain.documents import decision, reference, state
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_json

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


def _available(conn, *, create=False):
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema WHERE name IN ('aag_docs_meta','aag_docs','aag_doc_events','aag_current_docs')"
    )}
    if not tables:
        if not create:
            return False
        # executescript would implicitly commit the caller's transaction.
        for statement in _DDL:
            conn.execute(statement)
        return True
    if len(tables) != 4 or [r[0] for r in conn.execute("SELECT version FROM aag_docs_meta LIMIT 2")] != [1]:
        raise GovernanceError("unsupported_document_version", "Unexpected document extension. Preserve local state.")
    return True


def _row(conn, kind, document_id, revision):
    statement = "SELECT * FROM aag_docs WHERE kind=? AND id=?"
    args = (kind, document_id)
    if revision is not None:
        statement += " AND revision=?"
        args += (revision,)
    return conn.execute(statement + " ORDER BY revision DESC LIMIT 1", args).fetchone()


def _history(conn, ref):
    return [dict(event) for event in conn.execute(
        """SELECT action, note, recorded_at, related_revision, digest FROM aag_doc_events
           WHERE kind=:kind AND id=:id AND revision=:revision ORDER BY sequence""", ref,
    )]


@dataclass(frozen=True)
class DocumentStore:
    """Only the workspace store supplies the read/write transaction boundaries."""

    read: Callable
    write: Callable
    namespace: Callable[[], str]

    def _decode(self, row, namespace=None):
        if row is None:
            raise GovernanceError("document_not_found", "No matching document revision in this workspace")
        try:
            payload, observed = json.loads(row["payload"]), json.loads(row["inputs"])
            ref = reference(namespace or self.namespace(), payload, observed)
            if (any(row[key] != ref[key] for key in ("kind", "id", "revision", "digest"))
                    or payload["scope"] != row["scope"] or payload["subject"].casefold() != row["subject"]):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise GovernanceError("document_integrity_error", "Review the stored revision and workspace binding") from exc
        return {"reference": ref, "document": payload, "observation": observed, "proposed_at": row["proposed_at"]}

    def get(self, kind, document_id, revision=None):
        with self.read() as conn:
            item = self._decode(_row(conn, kind, document_id, revision) if _available(conn) else None)
            item["history"] = _history(conn, item["reference"])
            return item

    def propose(self, payload, observation, expected, now):
        with self.write() as conn:
            ref = reference(self.namespace(), payload, observation)
            _available(conn, create=True)
            latest = _row(conn, ref["kind"], ref["id"], None)
            if latest and latest["digest"] == ref["digest"]:
                return self._decode(latest)["reference"]
            if (latest["revision"] if latest else 0) != expected or ref["revision"] != expected + 1:
                raise GovernanceError("document_conflict", "Refresh the latest revision before proposing changes")
            conn.execute(
                "INSERT INTO aag_docs VALUES (?,?,?,?,?,?,?,?,?)",
                (ref["kind"], ref["id"], ref["revision"], ref["digest"], payload["subject"].casefold(),
                 payload["scope"], canonical_json(payload), canonical_json(observation), now),
            )
        return ref

    def decide(self, ref, action, note, now):
        with self.write() as conn:
            if not _available(conn):
                raise GovernanceError("document_not_found", "No document in this workspace")
            item = self._decode(_row(conn, ref["kind"], ref["id"], ref["revision"]))
            if ref != item["reference"]:
                raise GovernanceError("document_digest_mismatch", "Inspect the exact revision and digest")
            latest = _row(conn, ref["kind"], ref["id"], None)["revision"]
            current = conn.execute(
                "SELECT * FROM aag_current_docs WHERE kind=:kind AND id=:id", ref
            ).fetchone()
            revision = current["revision"] if current else None
            history = _history(conn, ref)
            if not decision(action, note, history, ref["revision"], latest, revision):
                return state(history)
            append = """INSERT INTO aag_doc_events
                        (kind,id,revision,digest,action,note,recorded_at,related_revision) VALUES
                        (:kind,:id,:revision,:digest,:action,:note,:at,:related)"""
            if action == "replace":
                prior = self._decode(current)["reference"]
                conn.execute(append, {**prior, "action": "supersede", "note": "", "at": now,
                                      "related": ref["revision"]})
            conn.execute(append, {**ref, "action": action, "note": note, "at": now,
                                  "related": revision if action == "replace" else None})
            return state([*history, {"action": action}])

    def page(self, kind, document_id, subject, scope, limit, offset):
        with self.read() as conn:
            if not _available(conn):
                return [], False
            sql = "SELECT * FROM aag_current_docs WHERE kind=?"
            params = [kind]
            if document_id is not None:
                sql += " AND id=?"
                params.append(document_id)
            if scope is not None:
                sql += " AND scope=?"
                params.append(scope)
            if subject is not None:
                sql += " AND instr(subject,?)>0"
                params.append(subject.casefold())
            rows = conn.execute(sql + " ORDER BY id LIMIT ? OFFSET ?", (*params, limit + 1, offset)).fetchall()
            namespace = self.namespace()
            return [self._decode(row, namespace) for row in rows[:limit]], len(rows) > limit
