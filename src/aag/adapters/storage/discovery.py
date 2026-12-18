"""Small historical references from a single, identity-checked SQLite snapshot."""

from __future__ import annotations

import json
import sqlite3
from itertools import groupby
from operator import itemgetter

from aag.domain.plans import pending_references


def pending_items(conn: sqlite3.Connection, limit: int, *, confirmations=dict) -> list[dict]:
    # One reference per standalone run or unfinished task. A running or uncertain
    # child always surfaces directly, even when its proposal has since changed.
    rows = conn.execute("""
        SELECT 0 AS priority, r.status, r.run_id, t.task_id, t.proposal_revision
        FROM runs r LEFT JOIN task_runs t USING(run_id)
        WHERE r.status IN ('running', 'needs_reconciliation')
        UNION ALL
        SELECT CASE WHEN r.status='pending_approval' THEN 1 ELSE 3 END, r.status,
               r.run_id, NULL, NULL
        FROM runs r LEFT JOIN task_runs t USING(run_id)
        WHERE t.run_id IS NULL AND r.status IN ('pending_approval', 'ready')
        UNION ALL
        SELECT CASE WHEN t.approval_json IS NULL THEN 1 ELSE 2 END,
               CASE WHEN t.approval_json IS NULL THEN 'pending_approval' ELSE 'completion_missing' END,
               NULL, t.task_id, t.proposal_revision
        FROM tasks t
        WHERE t.completion_json IS NULL
        AND NOT EXISTS (SELECT 1 FROM tasks n WHERE n.task_id=t.task_id
                        AND n.proposal_revision>t.proposal_revision)
        AND NOT EXISTS (SELECT 1 FROM task_runs c JOIN runs r USING(run_id)
                        WHERE c.task_id=t.task_id AND c.proposal_revision=t.proposal_revision
                        AND r.status IN ('running', 'needs_reconciliation'))
        ORDER BY priority, task_id, run_id LIMIT ?
    """, (limit,))
    items = [{"kind": "run" if row["run_id"] else "task",
              **{k: v for k, v in dict(row).items() if k != "priority" and v is not None}}
             for row in rows]
    if len(items) == limit:
        return items

    # Stream records_by_plan_task in position order. Retain at most one fact per
    # kind for one task and stop as soon as the caller's lookahead is filled.
    rows = conn.execute("""
        SELECT p.plan_id, p.plan_revision, p.task_id, p.record_json, p.observation_json
        FROM plan_records p
        WHERE NOT EXISTS (SELECT 1 FROM plans n WHERE n.plan_id=p.plan_id
                          AND n.plan_revision>p.plan_revision)
        ORDER BY p.plan_id, p.plan_revision, p.task_id, p.position
    """)
    key = itemgetter("plan_id", "plan_revision", "task_id")
    previous = None
    receipts = None
    strict = set()
    for (plan_id, revision, task_id), facts in groupby(rows, key):
        latest = {}
        observation = None
        for row in facts:
            record = json.loads(row["record_json"])
            latest[record["kind"]] = record
            if record["kind"] == "implementation":
                observation = row["observation_json"]
        if observation and "review" in latest:
            latest["implementation"]["observation"] = json.loads(observation)
        if observation and previous != (plan_id, revision):
            previous = plan_id, revision
            plan = conn.execute("SELECT plan_json FROM plans WHERE plan_id=? AND plan_revision=? "
                                "AND instr(plan_json, 'review_requirement')", previous).fetchone()
            strict = {t["task_id"] for t in json.loads(plan[0])["tasks"]
                      if "review_requirement" in t} if plan else set()
            if strict and receipts is None:
                receipts = confirmations()
        for record_id in pending_references(latest, independent=task_id in strict, confirmations=receipts):
            items.append({"kind": "plan_record", "status": "reported_pending", "plan_id": plan_id,
                          "plan_revision": revision, "task_id": task_id, "record_id": record_id})
            if len(items) == limit:
                return items
    return items
