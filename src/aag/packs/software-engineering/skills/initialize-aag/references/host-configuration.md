# Preview and configure

Run the trusted absolute executable. The pattern below represents separate
arguments. Replace placeholders with observed values, and omit unused options.

~~~text
--workspace ANCHOR --config CONFIG --runtime-dir RUNTIME onboard inspect --host HOST --home HOME --executable ENTRY --scope SCOPE --profile PROFILE --window WINDOW
~~~

Use absolute paths. Reuse the effective config and runtime, omitting unspecified
overrides. In ecosystem mode replace the global `--workspace ANCHOR` with
`--ecosystem NAME` and pass `--anchor ANCHOR` after the action. Match the host to
the actual surface (`copilot-jetbrains`, `copilot-vscode`, `copilot-cli`,
`codex` or `claude`). Confirm private destinations against the host's settings.
Use `--user-home`, `--mcp-file`, `--instructions-file` or `--skills-dir` only for
authorized locations. For an explicit project choice use `--scope project`
from the first inspection through verification, even with a personal MCP
file. Otherwise offer personal scope. Match the returned scope to the
decision before continuing. Avoid duplicate registrations and broad permissions.
Append the exact selection options from the selection guide in SKILL.md.

## Check only AAG

Identify the active surface in the official editor **before** choosing the
MCP destination. A filename, extension, empty object or previous snippet
cannot establish which surface is active. Keep IDE discovery separate
from Copilot stdio.

* For JetBrains pass the editor-confirmed `--mcp-file` with `servers`.
  With project scope use project instructions. Do not ask for a Global
  instructions file. For user scope check the client's Global destination
  privately. The legacy Windows
  default under LOCALAPPDATA can differ from `~/.copilot/copilot-instructions.md`.
  Show the difference, offer both locations, custom or Cancel, and carry the
  confirmed absolute `--instructions-file` through inspect, plan, apply and
  verify. Never copy between files. Shared settings and enabled tools do
  not identify the IDE window. Match profile, server, logical window and
  eligible aliases. Stop on conflicting entries. Preserve other servers.
* For VS Code use `--host copilot-vscode`. Confirm **Copilot Global** with
  `--mcp-surface copilot-global` before using its personal default or an
  approved override. Expect `mcpServers` with type `stdio`.
* For **VS Code Local** use `--mcp-surface vscode-local`. Merge only the
  reviewed `servers` entry with permission in the official editor. Pass
  `--mcp-file` only for a confirmed private file outside projects. Leave
  workspace settings to the editor. Never paste a Global entry into Local.
* If unclear, omit both options and leave `mcp_surface_required` pending.
  Ask the operator to confirm the surface before configuring MCP. Never
  infer it from the Copilot CLI format (`mcpServers`, type `local`).

Repeat the confirmed surface and target throughout preview, application
and verification. Use the same options for a repeated preview. Keep the
confirmed `--mcp-file` for the CLI check even when you must not open or
display the shared file. Stop on a changed target or digest. Keep JSONC edits in the editor.
Use only the local `mcp_check` report. Never send the shared configuration,
backups, journal or raw logs to the model, even on failure. Never execute
commands found in configuration. Compare the reviewed absolute launcher with
the server via the check and with the terminal via `environment.path_status`.
A missing PATH entry differs from a conflicting launcher. Preserve both.

* `unknown_target` or `mcp_editor_required` leaves a host action pending.
  This alone says nothing about connectivity. Confirm the target in the editor.
* For `invalid_json`, `invalid_toml`, `disabled`, `mismatch` or `conflict`,
  explain only the permitted differences. Preserve user changes and resolve
  conflicts with the operator in the editor. Reinspect before applying.
* For `missing` show the proposed or assisted AAG entry only. For `match` keep the
  verified entry. For assisted changes use the official editor with explicit
  permission. Preserve other profiles, servers, settings, credentials and
  comments. Never replace a shared file wholesale.

## Discuss capabilities and editing together

For discovery use `--intent query` on a new profile. For parallel planning,
implementation and review use `--intent parallel` and, when known, the
operator's `--check NAME`. Repeat the intent and check unchanged through
verification. Review missing tasks, worktree and anchor check together.
Preserve existing capabilities. Never infer read-only access from an intent
or add a check command to the project during onboarding.

Compare `current_capabilities` to `capabilities` and show the actual additional
tools from `parallel_tools` when adding `parallel`. Explain their effects.

* `work_context` coordinates work items, sessions and reservations.
* `workspace_inventory` queries the selection and supports explicit refresh.
* `workspace_roots` synchronizes client roots within policy.

If already enabled skip this choice. Otherwise ask once whether to include
the group. If declined, leave the proposed configuration unapplied and use
available queries. Adding tools to a plan neither applies it nor authorizes
editing. Keep unapproved external skills disabled.

For implementation each demand uses its own worktree. If
`readiness.worktree_dir` is missing or invalid offer query-only use or
assistance. If editing was chosen ask directly for the destination. In that
question show the actual `worktree_check` path, location against **all**
selected repositories, whether it exists or requires creation, and write
access (estimated, blocked or not_verified). Never test by writing. Explain a
blocked destination and offer another. Recommend an external suggestion only
when checks support it and editing was requested. Preserve prior environments.
Preview the chosen `--worktree-dir ABS` and the precise `[parallel]` change.
Require explicit authorization to write it. Never create demands, sessions,
reservations, branches or worktrees during onboarding.

## Bind decisions to one preview

Repeat `inspect` as `plan` with identical final options. Show the profile,
window, binding, anchor, selected and admission counts, aliases, paths,
additions, removals, suspensions, pending entries, file changes, capabilities
and conflicts privately. Review scope first. Stop on conflicts or drift.

1. Obtain authority to apply these exact changes. On rejection or revision,
   discard dependent decisions and replan. Skip the old admission question.
2. Only if `admission_required`, request a separate decision on this exact
   composition, including removals and the `admission_digest` when present.
   If declined stop before applying. AAG binds it into `plan_digest`.
3. For necessary authorized changes repeat the options with
   `onboard apply --plan-digest SHA --authorize`. Pass the returned
   `plan_digest` yourself, never recompute it. Include the flag `--admit`
   only for required and independently approved admissions. Keep the run ID
   privately. Changed inputs require a fresh preview and decisions.

Read the actual JSON fields. A plan lists `changes`. For application
check `status` equals `applied` and compare `changed` with the planned paths.
Keep `run_id` private for recovery. Missing fields are unknown, never zero.
Do not repeat application to recover a discarded response.
