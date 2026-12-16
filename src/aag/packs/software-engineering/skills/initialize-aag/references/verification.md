# Verify each layer

Use `onboard verify` with the same global and target options. With permission
to start a local stdio process use `--probe`. For isolation diagnostics use
`doctor --mcp --probe` or `self-test --offline` where appropriate. Probes may
create runtime files. Check installed and verified skill files and references,
instructions, executable, MCP config, exposed tools and persisted project set.
Repeat the same plan to confirm there are no outstanding changes.

If prompted, restart the relevant server or reload the host with permission.
Check the selected skill directory in the client's discovery UI. If loading
fails, open just the verified local SKILL.md relevant to the task. Seeing a
file or a model assertion does not prove native loading. Record only evidence
actually visible in the host.

In a new chat on the matching anchor, request a read-only analysis of one
approved project. Observe an actual `workspace_inventory()` call without a
window or refresh override. Check the exact project, worktree and current
context passed as `work_context` on the next applicable project call. Resume
the known work and plan when present. On inventory conflict re-read once and
revalidate identity. Never repeat uncertain effects. Stop for ambiguous scope.

Report local transport, host call, native skill loading and fresh-chat recovery
separately. Leave any unobserved step unverified. A successful probe alone
cannot qualify an IDE.
