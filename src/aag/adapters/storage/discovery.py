"""Small historical references from a single, identity-checked SQLite snapshot."""

from __future__ import annotations

import json
import sqlite3


def pending_items(conn: sqlite3.Connection, limit: int) -> list[dict]:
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

    # A plan note is a pointer to inspect, never a claim of present validity.
    # Do not expose historical free text, or use an old revision as current.
    def requires_attention(payload: str) -> bool:
        record = json.loads(payload)
        return bool(record.get("pending") or record.get("verdict") in {"CHANGES_REQUESTED", "INCONCLUSIVE"})

    conn.create_function("requires_attention", 1, requires_attention, deterministic=True)
    rows = conn.execute("""
        SELECT p.plan_id, p.plan_revision, p.task_id, p.record_id FROM plan_records p
        WHERE NOT EXISTS (SELECT 1 FROM plans n WHERE n.plan_id=p.plan_id
                          AND n.plan_revision>p.plan_revision)
        AND NOT EXISTS (SELECT 1 FROM plan_records n WHERE n.plan_id=p.plan_id
                        AND n.plan_revision=p.plan_revision AND n.task_id=p.task_id
                        AND n.position>p.position)
        AND requires_attention(p.record_json)
        ORDER BY p.plan_id, p.task_id LIMIT ?
    """, (limit - len(items),))
    items.extend({"kind": "plan_record", "status": "reported_pending", **dict(row)} for row in rows)
    return items
