# Reconcile a window

## Read only when needed

Match the server, profile and anchor to this window. A new physical window
can require a separate profile. Ask which environment to use only if ambiguous.
For a new binding or MCP repair follow the host configuration guide from
SKILL.md. Preserve other servers. Never default to an earlier window.

Reuse valid context across messages. For missing or changed context call
`workspace_inventory(observe="auto")` on the bound server. Omit window and
refresh. Use `modules=true` for module details. Supply `target` only for a
trusted absolute local path such as an active file reported by the host.
When a target is unknown or freshness is requested, use `observe="force"`
once within the same policy. For older servers use `workspace_inventory()`
for authorized context only. Without MCP use the trusted CLI and
`workspace status --window WINDOW` with the validated binding.

Use `projects` for available contexts. Check `suspended` and the `observation`
summary for source, availability, coverage, changes and operator decisions.
Registry entries do not prove what is open. JetBrains reports on the anchor,
saved VS Code files can lag the editor and client roots can be partial.
Never infer closure from incomplete coverage, invent module paths or widen
read access. Ask for selection when evidence is ambiguous or insufficient.
With explicit inventory respect exclusions. Never bypass it via another
source, server or the ecosystem. Offer a selection review if requested.

For a supplied path check `observation.target.status`. For `resolved`, match
the alias to the requested project. For `worktree`, check work status against
the returned `work_id` and `worktree_ref`. Otherwise clarify before routing.
Never select by list order, name alone, branch or chat history.

Use each requested project's `context` as `work_context` separately for main
checkout queries. In an ecosystem include its matching `project_ref`. Resolve
internal modules through their parent. For a worktree resume the original
work and session, checking generation and reservation before edits. Never
admit it as a new project or substitute main checkout context. On
`inventory_conflict` reread once and revalidate. Never replay uncertain effects.

## Change the selection only with authorization

1. Keep the same executable, global options and window. For a change within
   the configured source use `workspace sync --window WINDOW --dry-run`.
   For permitted client roots include `--source roots` and repeat `--root ABS`
   for the exact verified paths. For a new profile, explicit selection change
   or policy change follow the selection and host configuration guides in
   SKILL.md. For a private inventory use the complete reviewed roots without
   `--source roots`.
2. Show the private preview, including paths, additions, removals, pending
   entries and diffs. Request authorization for the exact effects and separate
   local admission for new candidates. Never approve on the operator's behalf.
3. Repeat the same CLI arguments without `--dry-run` only for authorized
   changes. For new admissions pass `--admit DIGEST` with `admission_digest`.
   Otherwise pass `--confirm DIGEST` with `selection_digest`. Carry the exact
   preview value yourself. Stop on drift and seek a new decision on a fresh
   preview. Preserve work, history and leases.
4. Read the updated inventory, revalidate every requested target and continue
   the original task within existing permissions. Observation and selection
   grant no editing authority.
