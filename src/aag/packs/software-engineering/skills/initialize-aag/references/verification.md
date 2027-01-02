# Verify each layer

## Local evidence

Repeat `onboard inspect` and `onboard plan` with the exact same inputs as
application, including config, runtime, scope, profile, window, selection,
aliases, worktree destination, `--instructions-file`, `--mcp-surface` and
`--mcp-file` when used. Check effective scope, destination and block state
privately. Disk presence and prepared personal skills cannot prove loading.
Expect zero redundant changes and no new admissions. Distinguish managed changes,
inventory cache updates and pending host actions. An unobserved target
leaves verification incomplete. Investigate differences before proposing
any change. Never reapply because of a warning alone.

Use `onboard verify` with the same options. With permission to start a
local stdio process from the chosen installation use `--probe`. Probes may
create runtime files. Read `status`, `mcp_check.status` and
`evidence.transport` from the verify result. A missing field cannot confirm
success. Report the installation and provenance, installed
skills and references, managed instructions, `mcp_check.status`, persisted
selection and local stdio transport separately. A verified probe establishes
only the local exchange. End the probe before counting host connections.

When observed in a specific chat, pass just that server's comma-separated
tool names with `--client-tools` and its client/plugin version with
`--client-version`. Compare `catalog.expected`, `probed` and `client`.
Omit the list if unknown. An empty list means an observed empty catalog.
After `ecosystem_changed`, reconnect only that entry once and check a new
chat by reading the bound inventory. Stop on repeated drift. Do not replay effects.

On IntelliJ, match the chat footer to Configure Tools. For automatic startup
use Copilot with Gateway auto-start already enabled. This preference spans
projects and excludes Local. Do not toggle it for a probe. Before manual
Start, check the catalog and a permitted read in a new chat. In Local, if
the catalog is missing, report that and use Start on the verified entry
with permission. Record hot reload and cold start separately.

Stop acts per client. For a single Stop test, keep only the tested client
connected. Compare sanitized process identities before Stop, while idle
and after a fresh chat. Distinguish a new connection from one left open.
To suspend use, with permission deselect the server's tools and stop its
entry in each active client. Apply and verify that the read is unavailable.
On reconnect recheck the window and project and obtain a fresh module
selection. After withdrawal verify the original configuration and check
for remaining test processes.

Read `readiness` before suggesting implementation. Check initialization,
transport, project selection, planning, worktree implementation and parallel
coordination independently. Configured means prerequisites were observed.
Only report verified actions actually observed. A successful inventory does
not establish editing access or authorize any effects. In ecosystem mode use
the same project reference and context from the bound inventory. Never widen
the selection through a global registry or another server.

Report the chosen directory and the post-application `worktree_check`.
Separate estimated write access from proven writes. A configured directory
does not establish a valid Git base in each project. Only for edit intent,
use `work_context` with `action=readiness`, schema version `1` and one inventory
`project_ref`, or add that reference to `status` for known work. Omit `window`
on a bound server. For `missing_develop` ask the operator to refresh local
`refs/remotes/origin/develop` with permission before creating a worktree.
Local resolution cannot establish remote freshness or native write routing.
Keep queries available. Never fetch, switch or create a branch, worktree,
work item, reservation or session to demonstrate readiness.

## Host evidence

With permission reopen the IDE on the same anchor. Record cold start,
manual restart if needed and actual client discovery separately. Look for
tool listing and a successful native call in one stable session. On repeated
restarts or discovery timeouts stop automatic attempts. Use only redacted,
server-specific timing and errors. Never request raw configuration or logs.

In a new chat ask naturally which projects are open and authorized, then
what is pending in one approved project. Observe the actual
`workspace_inventory(observe="auto")` call **without** `window` or `refresh`.
Check the expected window, source and coverage against the approved selection.
On the next project call check its exact `context` as `work_context` and,
in ecosystem mode, its matching `project_ref`. Use `pending` if available.
Otherwise report that gap and check `plan_list` if enabled. Never widen
permissions for a test. `linked=false` can identify a main checkout and
does not imply missing admission. On inventory conflict read again once
and revalidate identity. Stop for ambiguous scope or uncertain effects.

To discover work in a bound window, use `work_context` with
`{"request":{"schema_version":"1","action":"list"}}`. An empty list is valid.
For `status` include the returned `work_id`. Never create work to test access
or open a terminal to guess arguments. Recheck `validity=historical` evidence
before relying on it. Record the first call, corrections and human steps
separately. A rejected input alone says nothing about transport.

Record native selection for each of initialize-aag, planning, implementation,
code-review and bounded-change using its projected name. File presence,
manual opening, HTML markers and model assertions cannot prove selection.
For qualification use harmless markers in separate synthetic trials for
global instructions and MCP guidance, then another window with a distinct
selection. Keep IntelliJ and VS Code results separate. Leave unobserved
`client_discovery`, `host_call`, `native_skills` and `new_chat` as
`not_verified`. Record host evidence separately from CLI output.
