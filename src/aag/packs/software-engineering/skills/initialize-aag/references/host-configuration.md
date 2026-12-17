# Preview and configure

Run the trusted absolute executable. The pattern below represents separate
arguments. Replace placeholders with observed values, and omit unused options.

~~~text
--workspace ANCHOR --config CONFIG --runtime-dir RUNTIME onboard inspect --host HOST --home HOME --executable ENTRY --scope user
~~~

Use absolute paths. Reuse the effective config and runtime, omitting unspecified
overrides. In ecosystem mode replace the global `--workspace ANCHOR` with
`--ecosystem NAME` and pass `--anchor ANCHOR` after the action. Use `--profile`
to distinguish independent installations or windows. Match the host to
the actual surface (`copilot-jetbrains`, `copilot-vscode`, `copilot-cli`,
`codex` or `claude`). Confirm private destinations against the host's settings.
Use `--user-home`, `--mcp-file`, `--instructions-file` or `--skills-dir` only for
authorized locations. Prefer personal scope. Require explicit consent for
`--scope project`. Avoid duplicate registrations and broad permissions.
Use the host's configuration editor for assisted merges, retaining existing
servers, settings, environment and comments. Keep JetBrains discovery separate
from the Copilot AAG stdio server.

For setup, switch `inspect` to `plan` with the same options. Preserve an
existing explicit inventory and its exclusions. Use `--inventory FILE` for a
selected inventory. Use `--source` for the chosen supported discovery source
and `--window` when reusing a known window. If discovery is incomplete,
offer the observed paths for selection. Pass each approved path as
`--root ABS` for the complete set including the anchor. If names collide,
confirm aliases and supply `--alias NAME=PATH` once per affected path.
Only pass authorized
inspection locations via `--allow ABS`. Never derive paths from names or
select all siblings. Discovery does not grant admission.

Show aliases and paths, additions, removals, unavailable or pending entries,
file changes, requested capabilities and conflicts privately. Block unexpected,
ambiguous or changed roots. A preview requiring only initialization or admission
can legitimately be incomplete. Obtain a consolidated operator decision on
the exact changes and a distinct decision on any admissions. Let AAG bind
the digests. Never calculate them or ask the user to copy them.

If changes are needed and authorized, repeat the options with
`apply --plan-digest SHA --authorize` using the reviewed plan digest.
Include `--admit` only for separately approved required admissions. Stop on
drift. Keep the execution ID privately for recovery. Verify all applicable
manifest skills and references, the managed instructions, MCP and inventory.
Do not enable external skills merely because they are available.
