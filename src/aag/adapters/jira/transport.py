"""One pinned local MCP session per operation. No retries, redirects or logs."""

from __future__ import annotations

import asyncio
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from jsonschema import Draft202012Validator

from aag.domain.serialization import canonical_digest
from aag.domain.work_items import WorkItemError

from .config import Endpoint, Settings, require


def _error(text: str) -> WorkItemError:
    # Never propagate a tool error string. It may contain the payload or credentials.
    for code, pattern in (
        ("access_denied", r"401|403|unauthorized|authentication|forbidden|permission denied"),
        ("rate_limited", r"429|rate limit|too many requests"),
        ("timeout", r"timed? ?out"),
    ):
        if re.search(pattern, text, re.I):
            return WorkItemError(code)
    return WorkItemError("provider_unavailable")


class Channel:
    def __init__(self, settings: Settings, endpoint: Endpoint, client: Any, catalog: Any):
        self.settings = settings
        self.client = client
        self._credential = os.environ.get(endpoint.token_env)
        self.calls = self.size = 0
        self.schemas = {tool.name: tool.inputSchema for tool in catalog.tools}
        require(not catalog.nextCursor and len(self.schemas) == len(catalog.tools)
                and set(self.schemas) == endpoint.tools, "incompatible_tool_set")

    def check(self, name: str, arguments: dict) -> str:
        schema = self.schemas.get(name, {})
        require(schema.get("type") == "object" and set(arguments) <= schema.get("properties", {}).keys(),
                "incompatible_tool_arguments")
        # Do not resolve references supplied by a tool or accept implicit side effects.
        require(not re.search(r'"\$(?:dynamicRef|ref)"\s*:', json.dumps(schema)),
                "incompatible_tool_arguments")
        for key, spec in schema["properties"].items():
            if key not in arguments and (key in {
                "expand", "properties", "include", "additional_fields", "assignee", "components",
                "attachments", "attachments_base64", "transition", "comment", "worklog", "visibility",
            } or name in {"jira_create_issue", "jira_add_comment", "jira_update_issue"}):
                require(spec.get("default") is None, "incompatible_tool_arguments")
        Draft202012Validator.check_schema(schema)
        require(Draft202012Validator(schema).is_valid(arguments), "incompatible_tool_arguments")
        return canonical_digest(schema)

    async def call(self, name: str, **arguments: Any) -> Any:
        self.check(name, arguments)
        self.calls += 1
        require(self.calls <= self.settings.limits["calls"], "call_limit")
        result = await self.client.call_tool(name, arguments)
        require(len(result.content) == 1 and result.content[0].type == "text", "unsupported_response")
        text = result.content[0].text
        self.size += len(text.encode())
        require(self.size <= self.settings.limits["bytes"], "volume_limit")
        require(not self._credential or self._credential not in text, "invalid_provider_response")
        if result.isError:
            raise _error(text)
        try:
            value = json.loads(text)
        except ValueError:
            raise WorkItemError("invalid_provider_response") from None
        if isinstance(value, dict) and (value.get("success") is False or value.get("error")):
            raise _error(text)
        return value


async def _run(settings: Settings, endpoint: Endpoint, operation, args):
    try:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
    except ImportError:
        raise WorkItemError("mcp_extra_missing") from None

    params = StdioServerParameters(command=endpoint.command, args=list(endpoint.args),
                                   cwd=settings.cwd, env=settings.environment(endpoint))
    async with asyncio.timeout(settings.limits["seconds"]):
        with open(os.devnull, "w", encoding="utf-8") as err:
            async with stdio_client(params, errlog=err) as streams, ClientSession(*streams) as session:
                info = (await session.initialize()).serverInfo
                require((info.name, info.version) == (endpoint.server_name, endpoint.server_version),
                        "incompatible_server")
                channel = Channel(settings, endpoint, session, await session.list_tools())
                return await operation(channel, *args)


def _failure(exc: BaseException) -> WorkItemError:
    if isinstance(exc, WorkItemError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        return _failure(exc.exceptions[0])
    if isinstance(exc, TimeoutError):
        return WorkItemError("timeout")
    return WorkItemError("provider_unavailable")


def run(settings: Settings, endpoint: Endpoint | None, operation, *args):
    require(endpoint is not None, "connection_disabled")
    # A synchronous AAG tool may already be running inside the host's event loop.
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="aag-jira") as worker:
            return worker.submit(lambda: asyncio.run(_run(settings, endpoint, operation, args))).result()
    except Exception as exc:
        raise _failure(exc) from None
