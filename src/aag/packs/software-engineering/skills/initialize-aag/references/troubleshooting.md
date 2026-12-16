# Diagnose a single failure

Start with the observed error and `onboard inspect`. Preserve operator changes.
Use only the relevant checks with the original absolute paths and selectors.

* If the IDE misses AAG, compare its executable and environment with
  `distribution`. Use the trusted absolute entry even when the shell finds a
  different version. For incompatible Python or missing MCP use the installation
  reference. Local operations remain available without MCP.
* For invalid configuration or denied storage, inspect `doctor`, the effective
  config and approved external runtime paths. Avoid redirected destinations.
  Do not print environment values, credentials or whole config files.
* For a missing or suspended project, check `workspace status` for the selected
  window, confirm the anchor, paths and visibility and preview again. Respect
  an explicit restriction. Never infer an unavailable module path.
* For a stale server check the executable, argument array, active profile and
  capabilities. The parallel group exposes work_context, workspace_inventory
  and workspace_roots. Reconcile duplicate settings in the host editor.
* For missing resources or changed instructions, review the focused preview.
  Use `host verify` and `host diff` for an existing generated bundle and
  `skills audit` for governed imports. Respect local edits and revocations.
  Restore only verified missing resources through authorized onboarding.

After interruption retain the recorded run ID, inspect current state and
reconcile uncertain effects. For an authorized reversal use the same workspace
and host options with `onboard rollback --run-id ID --authorize`. Preserve
conflicting files for the operator. Inspect and replan any outstanding work.
The executable's version rollback is separate. Never erase runtime databases,
worktrees, demands, other servers or third-party skills to repair setup.
