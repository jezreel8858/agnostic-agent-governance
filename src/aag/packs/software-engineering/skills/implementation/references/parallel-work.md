# Parallel work

Use these steps only for coordinated work. Keep short references across calls.
The operator selects the workspace, admits roots and prepares one worktree
per work item and edited repository. Discovery supplies candidates only.

1. Use `work_context` with schema version `1` and an `action`. Omit `window` on
   a bound server. Otherwise supply the validated window. Reuse a known
   `work_id`. Discover it with `{"request":{"schema_version":"1","action":"list"}}`
   when bound. An empty list is valid. Never create work as a probe. For `create`
   or `join`, keep a distinct stable `request_id` per request across retries.
   Join as `implementation` and keep the returned `session_ref` private to this
   participation. If selection is ambiguous, ask. Never infer it from a connection.
2. Use `status` for the selected work and session. Confirm the exact `project_ref`,
   `worktree_ref`, branch, HEAD and reservation. Revalidate a saved work handoff
   with `handoff` and `previous`. Resolve drift before editing. If native routing
   is unproven, open that worktree in a separate window and confirm the target.
3. Use `claim` with the observed generation for each checkout. Stop on contention.
   Only the operator can transfer or recover a reservation. Use the returned
   context unchanged as `work_context` on project tools or `--work-context FILE` on the CLI.
   On inventory conflict during a read, request status once for the same
   work_id and session_ref. Match window, project, worktree, revision and lease
   generation before using the returned context. Stop on drift or another conflict.
   Keep exact local approvals and checks. Never bypass a rejected call.
4. Renew at useful checkpoints. On a version conflict, refresh facts and recheck
   evidence before recording with the current `expected_version`. Never replay
   effects. Reconcile uncertainty in the original workspace before release.
5. Use `integration` to inspect overlaps, dependencies and shared resources.
   Repeat affected checks on combined changes. Keep the handoff and `release`
   when safe. A reservation grants no merge or publication authority.
