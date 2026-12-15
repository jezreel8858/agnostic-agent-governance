"""Bounded NotebookLM MCP client; provider content never grants authority.

Qualified wire contract: notebooklm-mcp-cli 0.16.9, upstream commit
d639213634c2f850e90c8f086aaf1f88a5d146a3. Package versions are operator
declarations, distinct from the MCP server's reported identity.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import os
import re
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

_TOOLS = frozenset({"notebook_query_start", "notebook_query_status"})
_MESSAGES = {
    "checkpoint_required": "A durable checkpoint callback is required before provider requests.",
    "checkpoint_failed": "The checkpoint could not be saved; no further provider request was sent.",
    "provider_configuration_invalid": "The trusted NotebookLM connection configuration is invalid.",
    "provider_dependency_missing": "Install the optional MCP dependency to use this adapter.",
    "provider_invalid_argument": "The query arguments were rejected or are invalid.",
    "provider_auth_unavailable": "The provider's authentication is unavailable; operator action is required.",
    "provider_quota_exceeded": "The provider reported an exhausted quota or admission limit.",
    "provider_permission_denied": "The provider denied access to the configured notebook or sources.",
    "provider_not_found": "The provider did not find the selected notebook or source.",
    "provider_unavailable": "The provider reported an unavailable or internal service.",
    "provider_rejected": "The provider rejected the request; no automatic retry was made.",
    "provider_timeout": "The query deadline expired; remote cancellation is not established.",
    "provider_transport_error": "Provider communication failed; no automatic resubmission was made.",
    "provider_invalid_response": "The provider response did not match the qualified query contract.",
    "provider_handle_lost": "The submitted query handle is unavailable; the question was not resubmitted.",
    "provider_poll_budget_exhausted": "The persisted polling budget was exhausted without a final answer.",
    "provider_progress_mismatch": "Stored progress does not match this query or transport.",
}
_PROVIDER_ERRORS = {
    "unauthenticated": "provider_auth_unavailable", "resource_exhausted": "provider_quota_exceeded",
    "permission_denied": "provider_permission_denied", "not_found": "provider_not_found",
    "invalid_argument": "provider_invalid_argument", "deadline_exceeded": "provider_timeout",
    "unavailable": "provider_unavailable", "internal": "provider_unavailable",
}
_PROVIDER_CODES = {3: "invalid_argument", 4: "deadline_exceeded", 5: "not_found",
                   7: "permission_denied", 8: "resource_exhausted", 13: "internal",
                   14: "unavailable", 16: "unauthenticated"}


def _error(message: str) -> GovernanceError:
    return GovernanceError("invalid_knowledge_config", message)


def _mapping(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise _error(f"{name} must be a mapping")
    return value


def _setting(value: object, name: str, maximum: int = 8192) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise _error(f"Invalid {name}")
    return value


def _settings(connection: dict) -> dict:
    connection = dict(connection)
    allowed = {
        "adapter", "transport", "command", "args", "env", "url", "headers",
        "contract_version", "package_version", "poll_interval_seconds",
    }
    if set(connection) - allowed:
        raise _error("Unknown connection field")
    if connection.get("contract_version") != "0.16.9":
        raise _error("The qualified tool contract is 0.16.9")
    # This is an operator declaration, not proof of the remote package version.
    package_version = connection.get("package_version")
    if not isinstance(package_version, str) or package_version not in {"0.16.9", "0.18.2"}:
        raise _error("Declare a source-inspected package version: 0.16.9 or 0.18.2")
    transport = connection.get("transport")
    if transport == "stdio":
        if set(connection) & {"url", "headers"}:
            raise _error("stdio does not accept HTTP settings")
        command = Path(_setting(connection.get("command"), "command")).expanduser()
        if not command.is_absolute():
            raise _error("stdio command must identify an absolute installed executable")
        connection["command"] = str(command)
        args = connection.get("args", [])
        if (not isinstance(args, list) or len(args) > 64
                or any(not isinstance(arg, str) or len(arg) > 8192 or "\x00" in arg for arg in args)):
            raise _error("Invalid stdio arguments")
        connection["args"] = args
        env = _mapping(connection.get("env", {}), "env")
        if (len(env) > 64 or any(not isinstance(key, str)
                               or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)
                               or not isinstance(value, str) or "\x00" in value
                               or len(value) > 8192 for key, value in env.items())):
            raise _error("Invalid stdio environment")
        connection["env"] = {**env, "NOTEBOOKLM_DISABLE_HEADLESS_REFRESH": "1",
                             "NOTEBOOKLM_RPC_TRANSPORT": "http", "NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES": "0"}
    elif transport == "streamable-http":
        if set(connection) & {"command", "args", "env"}:
            raise _error("HTTP does not accept process settings")
        url = _setting(connection.get("url"), "url")
        try:
            parts = urlsplit(url)
            local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
            valid = (bool(parts.hostname) and not parts.username and not parts.password
                     and not parts.query and not parts.fragment
                     and (parts.scheme == "https" or (parts.scheme == "http" and local)))
            _ = parts.port
        except ValueError as exc:
            raise _error("Invalid HTTP endpoint") from exc
        if not valid:
            raise _error("Use HTTPS or local HTTP, without URL credentials, query or fragment")
        headers = _mapping(connection.get("headers", {}), "headers")
        if (len(headers) > 32 or any(not isinstance(key, str) or not key.strip()
                                   or any(c in key for c in "\r\n:")
                                   or not isinstance(value, str)
                                   or any(c in value for c in "\r\n\x00")
                                   or len(value) > 8192 for key, value in headers.items())):
            raise _error("Invalid HTTP headers")
        connection["headers"] = headers
    else:
        raise _error("Choose stdio or streamable-http")
    interval = connection.get("poll_interval_seconds", 2)
    if type(interval) not in (int, float) or not 0.1 <= interval <= 10:
        raise _error("poll_interval_seconds must be between 0.1 and 10")
    connection["poll_interval_seconds"] = interval
    return connection


def _public_connection(config: dict) -> dict:
    """Reviewable destination without executable arguments, auth values or notices."""
    destination = ({"url": config["url"]} if config["transport"] == "streamable-http"
                   else {"command": config["command"], "launch_digest": canonical_digest({
                       "command": config["command"], "args": config["args"], "env": config["env"],
                       "cwd": config["cwd"],
                   })})
    return {
        "adapter": config["adapter"],
        "transport": config["transport"], "destination": destination,
        "contract_version": config["contract_version"],
        "package_version": config["package_version"],
        "package_version_evidence": "operator_configuration", "live_qualified": False,
    }


class _Failure(Exception):
    def __init__(self, code: str, outcome: str = "failed"):
        super().__init__(code)
        self.code = code
        self.outcome = outcome


def _nested_errors(error: BaseException) -> list[BaseException]:
    if isinstance(error, BaseExceptionGroup):
        return [item for nested in error.exceptions for item in _nested_errors(nested)]
    return [error]


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Missing timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp needs timezone")
    return parsed


def _text(value: Any, maximum: int = 4096) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= maximum and "\0" not in value


def _string_map(value: Any) -> bool:
    return isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str)
                                         and "\0" not in k + v for k, v in value.items())


def _validate(config: dict, query: dict) -> None:
    if (config.get("adapter") != "notebooklm-mcp"
            or config.get("contract_version") != "0.16.9"
            or not _text(config.get("package_version"), 64)):
        raise _Failure("provider_configuration_invalid")
    transport = config.get("transport")
    if transport == "stdio":
        args = config.get("args", [])
        if (not _text(config.get("command")) or not isinstance(args, list) or len(args) > 128
                or not all(isinstance(arg, str) and "\0" not in arg for arg in args)
                or not _string_map(config.get("env", {}))):
            raise _Failure("provider_configuration_invalid")
    elif transport == "streamable-http":
        try:
            url = urlsplit(config.get("url", ""))
            valid = (url.scheme in {"http", "https"} and url.hostname and not url.username
                     and not url.password and not url.fragment)
        except (TypeError, ValueError):
            valid = False
        if not valid or not _string_map(config.get("headers", {})):
            raise _Failure("provider_configuration_invalid")
    else:
        raise _Failure("provider_configuration_invalid")
    interval = config.get("poll_interval_seconds", 2)
    if (type(interval) not in (int, float) or not math.isfinite(interval)
            or not 0 <= interval <= 30):
        raise _Failure("provider_configuration_invalid")
    if not isinstance(query, dict):
        raise _Failure("provider_invalid_argument")
    sources = query.get("source_ids")
    if (not _text(query.get("notebook_id"), 256) or not _text(query.get("question"), 131072)
            or not isinstance(sources, list) or not 1 <= len(sources) <= 512
            or not all(_text(source, 256) for source in sources)
            or len(set(sources)) != len(sources)):
        raise _Failure("provider_invalid_argument")
    for key, lower, upper in (("timeout_seconds", 1, 300), ("max_output_bytes", 1024, 131072),
                              ("max_polls", 1, 100)):
        if type(query.get(key)) is not int or not lower <= query[key] <= upper:
            raise _Failure("provider_invalid_argument")
    if query.get("conversation_id") is not None and not _text(query["conversation_id"], 256):
        raise _Failure("provider_invalid_argument")
    _json_bytes(query)


def _provider_error(payload: dict) -> _Failure:
    details = payload.get("error_details")
    category = None
    if isinstance(details, dict):
        category = details.get("category")
        if not isinstance(category, str):
            category = _PROVIDER_CODES.get(details.get("provider_code"))
    code = _PROVIDER_ERRORS.get(category, "provider_rejected")
    message = payload.get("error")
    if code == "provider_rejected" and isinstance(message, str) and message.lower().startswith((
        "no authentication found", "authentication expired", "notebooklm authentication",
    )):
        code = "provider_auth_unavailable"
    return _Failure(code, "unknown" if code == "provider_timeout" else "failed")


def _fit_answer(answer: str, citations: list[dict], budget: int) -> str:
    low, high = 0, len(answer)
    while low < high:
        midpoint = (low + high + 1) // 2
        if len(_json_bytes({"answer": answer[:midpoint], "citations": citations})) <= budget:
            low = midpoint
        else:
            high = midpoint - 1
    return answer[:low]


def _citation_number(value: Any) -> int | None:
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 8:
        value = int(value)
    return value if type(value) is int and 1 <= value <= 9_999_999 else None


def _normalize(payload: dict, query: dict) -> tuple[dict, dict]:
    answer = payload.get("answer")
    if not _text(answer, 16_777_216):
        raise _Failure("provider_invalid_response", "unknown")
    if payload.get("question", query["question"]) != query["question"]:
        raise _Failure("provider_invalid_response", "unknown")
    conversation = payload.get("conversation_id")
    if conversation is not None and not _text(conversation, 256):
        raise _Failure("provider_invalid_response", "unknown")
    if query.get("conversation_id") and conversation != query["conversation_id"]:
        raise _Failure("provider_invalid_response", "unknown")
    selected = set(query["source_ids"])
    gaps: set[str] = set()
    if conversation is None:
        gaps.add("conversation_id_missing")
    references = payload.get("references", [])
    mapping = payload.get("citations", {})
    used = payload.get("sources_used", [])
    if not isinstance(references, list) or not isinstance(mapping, dict) or not isinstance(used, list):
        raise _Failure("provider_invalid_response", "unknown")
    candidates = list(references[:4096])
    omitted = max(0, len(references) - len(candidates))
    if omitted:
        gaps.add("references_truncated")
    known_citations = {(str(ref.get("citation_number")), ref["source_id"])
                       for ref in candidates
                       if isinstance(ref, dict) and isinstance(ref.get("source_id"), str)}
    for number, source in list(mapping.items())[:4096]:
        if not isinstance(source, str) or (str(number), source) not in known_citations:
            candidates.append({"source_id": source, "citation_number": number})
    if len(mapping) > 4096:
        omitted += len(mapping) - 4096
        gaps.add("references_truncated")
    for source in used:
        if not isinstance(source, str) or source not in selected:
            gaps.add("citation_out_of_scope")
    number_sources: dict[int, set[str]] = {}
    for ref in candidates:
        if isinstance(ref, dict) and isinstance(ref.get("source_id"), str):
            number = _citation_number(ref.get("citation_number"))
            if number is not None:
                number_sources.setdefault(number, set()).add(ref["source_id"])
    conflicts = {number for number, sources in number_sources.items() if len(sources) > 1}
    citations: list[dict] = []
    out_of_scope = 0
    truncated = bool(omitted)
    citation_budget = min(query["max_output_bytes"] // 2, 16384)
    seen = set()
    for ref in candidates:
        if not isinstance(ref, dict) or not isinstance(ref.get("source_id"), str):
            gaps.add("malformed_reference")
            omitted += 1
            continue
        source = ref["source_id"]
        if source not in selected:
            gaps.add("citation_out_of_scope")
            out_of_scope += 1
            omitted += 1
            continue
        citation: dict[str, Any] = {"source_id": source}
        number = _citation_number(ref.get("citation_number"))
        if number in conflicts:
            omitted += 1
            gaps.add("citation_mapping_mismatch")
            continue
        if number is not None:
            citation["citation_number"] = number
        elif ref.get("citation_number") is not None:
            gaps.add("citation_number_invalid")
        quote = ref.get("cited_text")
        if isinstance(quote, str) and quote:
            citation["quoted_text"] = quote[:1024]
            if len(quote) > 1024:
                truncated = True
                gaps.add("citation_text_truncated")
        else:
            gaps.add("citation_text_unavailable")
        key = _json_bytes(citation)
        if key in seen:
            continue
        seen.add(key)
        if len(citations) >= 64:
            omitted += 1
            truncated = True
            gaps.add("references_truncated")
            continue
        if len(_json_bytes({"answer": "", "citations": citations + [citation]})) > citation_budget:
            if "quoted_text" in citation:
                citation.pop("quoted_text")
                truncated = True
                gaps.add("citation_text_truncated")
            if len(_json_bytes({"answer": "", "citations": citations + [citation]})) > citation_budget:
                omitted += 1
                truncated = True
                gaps.add("references_truncated")
                continue
        citations.append(citation)
    if not citations:
        gaps.add("citations_missing")
    bounded = _fit_answer(answer, citations, query["max_output_bytes"])
    if bounded != answer:
        truncated = True
        gaps.add("answer_truncated")
    content = {"answer": bounded, "citations": citations, "conversation_id": conversation,
               "truncated": truncated, "gaps": sorted(gaps)}
    metrics = {"output_bytes": len(_json_bytes({"answer": bounded, "citations": citations})),
               "citations_omitted": omitted, "out_of_scope_citations": out_of_scope}
    return content, metrics


class NotebookLMClient:
    """Use one provider session per call; all sends require a persisted checkpoint.

    ``config`` is local operator configuration, never model tool arguments.
    ``progress`` must be the application's stored snapshot. ``checkpoint`` runs
    in the worker thread and must durably save its argument before returning.
    The caller owns task/source authorization and conversation binding.
    """

    def __init__(self, config: Mapping[str, Any]):
        self.config = copy.deepcopy(dict(config))

    reference_kind = "notebooklm-source-v1"

    @classmethod
    def from_settings(cls, settings: dict, base: Path) -> NotebookLMClient:
        config = _settings(settings)
        if config["transport"] == "stdio":
            config["cwd"] = str(base.resolve())
        return cls(config)

    @property
    def identity(self) -> dict:
        return _public_connection(self.config)

    @property
    def config_digest(self) -> str:
        return canonical_digest(self.config)

    @property
    def capabilities(self) -> frozenset[str]:
        features = {"explicit_sources", "isolated", "continuation", "observe"}
        if self.config["transport"] == "streamable-http":
            features.add("recover")
        return frozenset(features)

    def validate_scope(self, remote: dict, budget: dict) -> None:
        refs = [remote["collection_ref"], *remote["source_ids"]]
        if budget["max_calls"] < 2 or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,255}", ref)
                                           for ref in refs):
            raise GovernanceError("incompatible_knowledge_scope", "Invalid references or insufficient call budget")

    def query(self, query: dict, *, progress: dict | None, checkpoint: Callable[[dict], None]) -> dict:
        """Translate neutral references and durable reservations to the wire contract."""
        payload = {"notebook_id": query["collection_ref"], "source_ids": query["source_ids"],
                   "question": query["question"], "conversation_id": query.get("continuation_ref"),
                   "timeout_seconds": query["timeout_seconds"], "max_output_bytes": query["max_output_bytes"],
                   "max_polls": query["max_calls"] - 1, "scope_digest": query["scope_digest"]}
        prior = None
        if progress is not None:
            prior = progress.get("details")
            if (not isinstance(prior, dict) or prior.get("query_id") != progress["handle"]
                    or prior.get("start_count") != 1 or prior.get("submitted") is not True
                    or type(prior.get("poll_count")) is not int
                    or not 0 <= prior["poll_count"] <= progress["call_count"] - 1
                    or prior.get("deadline") != query["deadline"]):
                raise GovernanceError("provider_progress_mismatch", "Invalid observation handle")
            # Keep reservations made before a transport interruption consumed the callback.
            prior = {**prior, "poll_count": progress["call_count"] - 1}

        def save(state: dict) -> None:
            checkpoint({"phase": state["phase"], "call_count": state["start_count"] + state["poll_count"],
                        "handle": state["query_id"], "details": state})

        response = self.run(payload, prior, save, deadline=query["deadline"])
        response.pop("progress")
        response["continuation_ref"] = response.pop("conversation_id")
        return response

    def run(self, query: dict, progress: dict | None = None,
            checkpoint: Callable[[dict], None] | None = None, *, deadline: str | None = None) -> dict:
        # Official FastMCP invokes synchronous tools on its running event loop.
        # A dedicated worker keeps this sync interface usable from CLI and MCP.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="aag-notebook-query") as worker:
            return worker.submit(lambda: asyncio.run(self._run(query, progress, checkpoint, deadline))).result()

    async def _run(self, query: dict, prior: dict | None, checkpoint: Callable | None,
                   deadline: str | None) -> dict:
        started = time.monotonic()
        config = self.config
        state: dict[str, Any] = {"schema_version": "1", "phase": "submitting", "submitted": False,
                                 "submitted_at": None, "deadline": deadline, "query_id": None,
                                 "start_count": 0, "poll_count": 0, "request_digest": None,
                                 "transport": config.get("transport"), "server_info": None}
        metrics = {"response_bytes": 0, "output_bytes": 0, "citations_omitted": 0,
                   "out_of_scope_citations": 0, "usage": None, "cost": None}
        outcome = "failed"
        error = None
        content: dict = {"answer": "", "citations": [], "conversation_id": None,
                         "truncated": False, "gaps": []}

        def save() -> None:
            try:
                checkpoint(copy.deepcopy(state))
            except Exception as exc:
                raise _Failure("checkpoint_failed", "unknown" if state["submitted"] else "failed") from exc

        def remaining() -> float:
            value = (_timestamp(state["deadline"]) - _now()).total_seconds()
            if value <= 0:
                raise _Failure("provider_timeout", "unknown" if state["submitted"] else "failed")
            return value

        try:
            if not callable(checkpoint):
                raise _Failure("checkpoint_required")
            _validate(config, query)
            digest = hashlib.sha256(_json_bytes(query)).hexdigest()
            state["request_digest"] = digest
            if prior is not None:
                if (not isinstance(prior, dict) or prior.get("request_digest") != digest
                        or prior.get("transport") != config["transport"]
                        or type(prior.get("start_count")) is not int
                        or prior["start_count"] != 1
                        or type(prior.get("poll_count")) is not int
                        or not 0 <= prior["poll_count"] <= query["max_polls"]
                        or type(prior.get("submitted")) is not bool
                        or prior["submitted"] != (prior["start_count"] == 1)):
                    raise _Failure("provider_progress_mismatch", "unknown")
                state.update(copy.deepcopy(prior))
                _timestamp(state["deadline"])
                if state["submitted"]:
                    _timestamp(state["submitted_at"])
                    if config["transport"] == "stdio" or not _text(state.get("query_id"), 256):
                        raise _Failure("provider_handle_lost", "unknown")
            if state["deadline"] is None:
                state["deadline"] = (_now() + timedelta(seconds=query["timeout_seconds"])).isoformat()
            remaining()
            if state["poll_count"] >= query["max_polls"]:
                raise _Failure("provider_poll_budget_exhausted", "unknown")
            try:
                from mcp import ClientSession, types
                from mcp.client.stdio import StdioServerParameters, stdio_client
            except ImportError as exc:
                raise _Failure("provider_dependency_missing", "unknown" if state["submitted"] else "failed") from exc

            async def call(session: Any, name: str, arguments: dict) -> dict:
                if name not in _TOOLS:
                    raise _Failure("provider_invalid_argument")
                response = await session.send_request(
                    types.ClientRequest(types.CallToolRequest(params=types.CallToolRequestParams(
                        name=name, arguments=arguments,
                    ))), types.CallToolResult,
                    request_read_timeout_seconds=timedelta(seconds=remaining()),
                )
                if response.isError:
                    raise _Failure("provider_rejected", "unknown")
                payload = response.structuredContent
                if payload is None:
                    blocks = response.content
                    if len(blocks) != 1 or not isinstance(blocks[0], types.TextContent):
                        raise _Failure("provider_invalid_response", "unknown")
                    try:
                        payload = json.loads(blocks[0].text)
                    except (TypeError, ValueError) as exc:
                        raise _Failure("provider_invalid_response", "unknown") from exc
                if not isinstance(payload, dict):
                    raise _Failure("provider_invalid_response", "unknown")
                metrics["response_bytes"] += len(_json_bytes(payload))
                return payload

            async with asyncio.timeout(remaining()), AsyncExitStack() as stack:
                if config["transport"] == "stdio":
                    environment = {**config.get("env", {}), "NOTEBOOKLM_DISABLE_HEADLESS_REFRESH": "1",
                                   "NOTEBOOKLM_RPC_TRANSPORT": "http", "NOTEBOOKLM_RATE_LIMIT_MAX_RETRIES": "0"}
                    stderr = stack.enter_context(open(os.devnull, "w", encoding="utf-8"))
                    streams = await stack.enter_async_context(stdio_client(StdioServerParameters(
                        command=config["command"], args=config.get("args", []), env=environment,
                        cwd=config.get("cwd"),
                    ), errlog=stderr))
                else:
                    import httpx
                    from mcp.client.streamable_http import streamable_http_client

                    http = await stack.enter_async_context(httpx.AsyncClient(
                        headers=config.get("headers", {}), follow_redirects=False,
                        timeout=httpx.Timeout(remaining()), trust_env=False,
                    ))
                    streams = await stack.enter_async_context(streamable_http_client(
                        config["url"], http_client=http, terminate_on_close=False,
                    ))
                session = await stack.enter_async_context(ClientSession(
                    streams[0], streams[1], read_timeout_seconds=timedelta(seconds=remaining()),
                ))
                initialized = await session.initialize()
                # Ignore instructions and capabilities suggesting other tools/auth/profile actions.
                state["server_info"] = {"name": initialized.serverInfo.name[:128],
                                         "version": initialized.serverInfo.version[:128]}
                if not state["submitted"]:
                    state.update({"submitted": True, "submitted_at": _now().isoformat(),
                                  "start_count": 1, "phase": "submitting"})
                    save()
                    arguments = {"notebook_id": query["notebook_id"], "query": query["question"],
                                 "source_ids": query["source_ids"], "timeout": remaining()}
                    if query.get("conversation_id"):
                        arguments["conversation_id"] = query["conversation_id"]
                        arguments["new_conversation"] = False
                    else:
                        arguments["new_conversation"] = True
                    submitted = await call(session, "notebook_query_start", arguments)
                    if submitted.get("status") == "error":
                        raise _provider_error(submitted)
                    if submitted.get("status") != "in_progress" or not _text(submitted.get("query_id"), 256):
                        raise _Failure("provider_invalid_response", "unknown")
                    state.update({"query_id": submitted["query_id"], "phase": "polling"})
                    save()
                while state["poll_count"] < query["max_polls"]:
                    remaining()
                    state["poll_count"] += 1
                    state["phase"] = "polling"
                    save()
                    polled = await call(session, "notebook_query_status", {"query_id": state["query_id"]})
                    # query_status echoes the handle even for a failed query. The MCP
                    # wrapper can also report its own error without observing the query.
                    if polled.get("query_id") != state["query_id"]:
                        message = polled.get("error")
                        if ("query_id" not in polled and polled.get("status") == "error"
                                and isinstance(message, str)
                                and message.startswith(f"Query ID '{state['query_id']}' not found.")):
                            raise _Failure("provider_handle_lost", "unknown")
                        raise _Failure("provider_invalid_response", "unknown")
                    if polled.get("status") == "error":
                        details = polled.get("error_details")
                        if (not _text(polled.get("error")) or polled.get("result") is not None
                                or (details is not None and not isinstance(details, dict))):
                            raise _Failure("provider_invalid_response", "unknown")
                        raise _provider_error(polled)
                    if polled.get("status") == "completed":
                        if not isinstance(polled.get("result"), dict):
                            raise _Failure("provider_invalid_response", "unknown")
                        content, details = _normalize(polled["result"], query)
                        metrics.update(details)
                        outcome = "succeeded"
                        state["phase"] = "completed"
                        save()
                        break
                    if polled.get("status") != "in_progress":
                        raise _Failure("provider_invalid_response", "unknown")
                    save()
                    if state["poll_count"] < query["max_polls"]:
                        await asyncio.sleep(min(config.get("poll_interval_seconds", 2), remaining()))
                else:
                    raise _Failure("provider_poll_budget_exhausted", "unknown")
        except _Failure as exc:
            outcome, error = exc.outcome, {"code": exc.code, "message": _MESSAGES[exc.code]}
        except TimeoutError:
            outcome = "unknown" if state["submitted"] else "failed"
            error = {"code": "provider_timeout", "message": _MESSAGES["provider_timeout"]}
        except (ValueError, TypeError, UnicodeError):
            outcome = "unknown" if state["submitted"] else "failed"
            code = "provider_invalid_response" if state["submitted"] else "provider_invalid_argument"
            error = {"code": code, "message": _MESSAGES[code]}
        except Exception as exc:
            # AnyIO session/transport task groups preserve application failures
            # inside ExceptionGroup; do not mislabel an observed provider refusal.
            nested = _nested_errors(exc)
            known = next((item for item in nested if isinstance(item, _Failure)), None)
            if known is not None:
                outcome, code = known.outcome, known.code
            else:
                outcome = "unknown" if state["submitted"] else "failed"
                code = "provider_timeout" if any(isinstance(item, TimeoutError) for item in nested) else "provider_transport_error"
            error = {"code": code, "message": _MESSAGES[code]}
        if error:
            state["phase"] = outcome
            content = {"answer": "", "citations": [], "conversation_id": None,
                       "truncated": False, "gaps": []}
            metrics["output_bytes"] = len(_json_bytes({"answer": "", "citations": []}))
            if callable(checkpoint) and state["submitted"] and error["code"] != "checkpoint_failed":
                try:
                    save()
                except _Failure:
                    outcome = "unknown"
                    state["phase"] = outcome
                    error = {"code": "checkpoint_failed", "message": _MESSAGES["checkpoint_failed"]}
        metrics.update({"start_attempts": state["start_count"], "poll_attempts": state["poll_count"],
                        "call_count": state["start_count"] + state["poll_count"],
                        "duration_seconds": round(time.monotonic() - started, 6)})
        result = {"outcome": outcome, **content, "progress": state, "metrics": metrics,
                  "provider": {"adapter": "notebooklm-mcp", "transport": config.get("transport"),
                               "contract_version": config.get("contract_version"),
                               "package_version": config.get("package_version"),
                               "package_version_evidence": "operator_declaration",
                               "server_info": state["server_info"]}}
        if error:
            result["error"] = error
        return result
