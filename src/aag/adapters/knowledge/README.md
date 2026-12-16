# Optional knowledge adapters

`config.py` reads the operator's connection, destination and common budget.
`service.py` selects the provider and catalog separately. Only the chosen
adapter validates its own settings. `NotebookLMClient.from_settings` validates
the MCP transport and binds the stdio working directory to the configuration
directory. Its `query` method translates `collection_ref`, `continuation_ref`
and `max_calls` to the private wire parameters below. The reference kind is
`notebooklm-source-v1`. No sync files are needed by this provider.

## NotebookLM query adapter

`NotebookLMClient(config).run(query, progress=None, checkpoint=None)` uses the
optional official Python MCP SDK. Imports of AAG and local operations do not
require that dependency. The NotebookLM package runs separately; AAG never
imports its provider client, reads its credential files, or invokes login.

The trusted connection configuration selects `stdio` (`command`, `args`, `env`)
or `streamable-http` (`url`, optional `headers`). The caller must load it from
operator configuration, not tool arguments. HTTP follows no redirects and does
not inherit proxy settings or credentials from the environment. For stdio the
adapter sets `NOTEBOOKLM_DISABLE_HEADLESS_REFRESH=1`,
`NOTEBOOKLM_RPC_TRANSPORT=http`, and `NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES=0`.
An independently managed HTTP server needs equivalent operator configuration;
the client cannot enforce the server's internal authentication behavior.

Only `notebook_query_start` and `notebook_query_status` are called. Typed SDK
requests avoid automatic `tools/list`; initialization instructions, tool hints,
profile switching and arbitrary tool selection are not used. Default SDK
callbacks provide no sampling, elicitation or filesystem roots.

## Persistence and uncertainty

`query` includes explicit `notebook_id`, nonempty `source_ids`, `question`,
`timeout_seconds` (1–300), `max_output_bytes` (1024–131072), and `max_polls`
(1–100). An optional `conversation_id` must already have been bound to the task
and source snapshot by the application. Otherwise the adapter sends
`new_conversation=true` without a conversation ID. Additional application
context participates in the request digest and is not sent as provider fields.

The mandatory checkpoint callback runs on the adapter's worker thread. It must
persist each snapshot before returning. Start and poll counters are reserved
before sending; the returned query handle is checkpointed before polling.
Resumption preserves the original request digest, counters and absolute deadline.
The application remains responsible for connection authorization and task/source
binding. No callback means no provider I/O.

A submitted stdio handle cannot be resumed after that process closes. HTTP can
poll the same handle on the configured service while its process retains it.
Expired/missing handles, timeout and uncertain communication never cause another
start. The upstream queue is process-local, not durable; completed results expire
after its retention interval. A conversation ID alone also does not establish
that all prior turns remain in a restarted provider's local conversation cache.

## Output and qualification

Results distinguish `succeeded`, `failed`, and `unknown`. They include advisory
answer/citations, conversation, progress, metrics, explicit gaps, truncation and
safe error codes. Error messages never copy provider exceptions or authentication
hints. Selected-source citations are normalized to source ID, citation number,
and quoted text when provided. Conflicting or out-of-scope references are omitted
with gaps and counts. The selected catalog supplies paths and revisions independently of provider prose.

`max_output_bytes` bounds the UTF-8 JSON representation of **answer and citations**,
with at most 64 citations. Metadata is outside that content budget. SDK transport
parses a whole message before the adapter sees it: this is not a wire or memory
limit. `response_bytes` measures decoded provider payloads reserialized to JSON,
not network traffic. Query/poll attempts and elapsed time are measured; usage and
cost remain null because the qualified query contract supplies neither.

`contract_version=0.16.9` refers to the examined contract; `package_version` is an
operator declaration. MCP `server_info` is recorded separately and does not
authenticate the installed package version. The public tool signature is unchanged
in examined upstream 0.18.2; internal provider behavior has changed. Deterministic
stdio/HTTP fixtures prove adapter behavior, not a native host or account pilot.

Primary references:

- [v0.16.9 tool contract](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/src/notebooklm_tools/mcp/tools/chat.py)
- [Queue, errors and result envelopes](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/src/notebooklm_tools/services/chat.py)
- [Conversation and citation parsing](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/src/notebooklm_tools/core/conversation.py)
- [Authentication limitations](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/d639213634c2f850e90c8f086aaf1f88a5d146a3/docs/AUTHENTICATION.md)
- [Current examined package 0.18.2](https://github.com/jacob-bd/gemini-notebook-mcp-cli/blob/4b6fb9513cb57e639b4d69d84b6ccf32866b93a9/pyproject.toml)
