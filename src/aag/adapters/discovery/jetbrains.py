"""Read two optional IDE capabilities from an operator-selected local MCP endpoint."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

from aag.adapters.evidence.filesystem import MAX_FILE_BYTES
from aag.domain.errors import GovernanceError


def _path(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        # IntelliJ VcsRoot documents the empty relative path as the project root.
        keys = {"path", "rootPath", "pathRelativeToProject"} & item.keys()
        if len(keys) == 1:
            key = keys.pop()
            return "." if key == "pathRelativeToProject" and item[key] == "" else item[key]
    return None


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError
    return value


def _paths(result, key: str, limit: int) -> tuple[list[str], list[str]]:
    if result.isError:
        return [], [f"{key}_unavailable"]
    data = result.structuredContent
    if data is None and len(result.content) == 1 and result.content[0].type == "text":
        try:
            data = json.loads(result.content[0].text, object_pairs_hook=_object)
        except (ValueError, RecursionError):
            return [], [f"{key}_unsupported"]
    fields = {"repositories", "roots"} if key == "repositories" else {"modules"}
    # Some servers wrap their typed result in a single MCP "result" property.
    for depth in range(2):
        if not isinstance(data, dict):
            break
        if data.get("more") or data.get("truncated"):
            return [], [f"{key}_truncated"]
        payloads = (fields | {"result"}) & data.keys()
        if len(payloads) != 1:
            return [], [f"{key}_unsupported"]
        payload = payloads.pop()
        data = data[payload]
        if payload != "result" or depth:
            break
    if not isinstance(data, list) or len(data) > limit:
        return [], [f"{key}_unsupported"]
    paths = []
    issues = set()
    for item in data:
        if key == "repositories":
            values = [_path(item)]
        elif isinstance(item, dict):
            roots = item.get("contentRoots", [item])
            values = [_path(root) for root in roots] if isinstance(roots, list) else []
        else:
            values = []
        if not values or not all(isinstance(v, str) and v.strip() for v in values):
            issues.add(f"{key}_paths_missing")
            continue
        paths.extend(values)
        if len(paths) > limit:
            raise ValueError
    return paths, sorted(issues)


async def _request(anchor: Path, url: str, max_folders: int) -> tuple[list[str], list[str]]:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    class BoundedResponse(httpx.AsyncByteStream):
        def __init__(self, stream):
            self.stream = stream

        async def __aiter__(self):
            budget = MAX_FILE_BYTES
            async for chunk in self.stream:
                budget -= len(chunk)
                if budget < 0:
                    raise ValueError
                yield chunk

        async def aclose(self):
            await self.stream.aclose()

    async def limit(response):
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError
        response.stream = BoundedResponse(response.stream)

    paths, issues = [], []
    async with (
        asyncio.timeout(12),
        httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False,
                          headers={"Accept-Encoding": "identity"},
                          event_hooks={"response": [limit]}) as client,
        streamable_http_client(url, http_client=client) as (reader, writer, _),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        listing = await session.list_tools()
        for name, key in (("get_repositories", "repositories"), ("get_project_modules", "modules")):
            tools = [tool for tool in listing.tools if tool.name == name]
            if len(tools) != 1 or "projectPath" not in tools[0].inputSchema.get("properties", {}):
                issues.append(f"{key}_unavailable")
                continue
            result = await session.call_tool(name, {"projectPath": str(anchor)})
            values, gaps = _paths(result, key, max_folders)
            paths.extend(values)
            issues.extend(gaps)
    return paths, issues


def query(anchor: Path, config: dict | None, max_folders: int) -> tuple[list[str], list[str]]:
    if not isinstance(config, dict) or set(config) != {"url"} or not isinstance(config["url"], str):
        raise GovernanceError("jetbrains_not_configured", "Configure a local MCP URL in operator settings")
    try:
        url = urlsplit(config["url"])
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
                or not url.port or url.username is not None or url.query or url.fragment
                or "\\" in url.netloc or any(ord(c) <= 32 for c in config["url"])):
            raise ValueError
    except ValueError as exc:
        raise GovernanceError("invalid_jetbrains_endpoint", "Expected loopback HTTP Streamable URL") from exc
    try:
        return asyncio.run(_request(anchor, config["url"], max_folders))
    except ImportError as exc:
        raise GovernanceError("jetbrains_unavailable", "Install the optional mcp extra") from exc
    except Exception as exc:
        # Do not echo external responses, endpoint details or local paths to the caller.
        raise GovernanceError("jetbrains_unavailable", "No usable response from the local IDE server") from exc
