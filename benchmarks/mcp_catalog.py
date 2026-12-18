"""Measure the real MCP tools/list payload for four isolated server modes."""

import asyncio
import json
import platform
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import aag
from aag.application.service import Ecosystem, parallel_runtime
from aag.interfaces.mcp import create_server

if __package__:
    from .experience import size, source_digest
else:
    from experience import size, source_digest

CAPABILITIES = ["parallel", "documents", "operations", "tasks", "collaboration", "ecosystem", "knowledge"]


def catalog_metrics(tools: list[dict]) -> dict:
    schemas = [tool["inputSchema"] for tool in tools]
    work = next(tool for tool in tools if tool["name"] == "work_context")
    project_schemas = [schema for schema in schemas if "work_context" in schema["properties"]]
    contexts = [schema["properties"]["work_context"] for schema in project_schemas]
    return {
        "tools": len(tools),
        "schema_bytes": size(tools),
        "work_context_bytes": size(work),
        "project_tools": len(project_schemas),
        "project_input_bytes": sum(map(size, project_schemas)),
        "context_argument_bytes": sum(map(size, contexts)),
        "repeated_argument_bytes": sum(map(size, contexts))
        - sum(map(size, {json.dumps(value, sort_keys=True): value for value in contexts}.values())),
        "input_bytes": sum(map(size, schemas)),
        "description_bytes": sum(size(tool["description"]) for tool in tools),
    }


async def list_calls(server, bound: bool, *, omit_version: bool) -> int:
    """Count tool calls for prescribed requests, without modelling agent choices."""
    request = {"action": "list"}
    if not bound:
        request["window"] = "bench"
    calls = 0

    async def read():
        nonlocal calls
        calls += 1
        return await server.call_tool("work_context", {"request": dict(request)})

    if omit_version:
        failed = await read()
        assert failed.isError
        error = failed.structuredContent["error"]
        assert error["code"] == "unsupported_schema_version" and not error["operator_action_required"]
        assert 'schema_version "1"' in error["remediation"]
    request["schema_version"] = "1"
    _, page = await read()
    assert page == {"items": [], "has_more": False}
    return calls


async def measure(root: Path, ecosystem: bool, bound: bool) -> dict:
    project = root / "project"
    project.mkdir()
    config = root / "operator.toml"
    config.write_text(
        f'runtime_dir="runtime"\n[parallel]\nallowed={json.dumps([root.as_posix()])}\n'
        f"[mcp]\ncapabilities={json.dumps(CAPABILITIES)}\n"
        "[ecosystems.demo.projects]\napi='project'\n",
        encoding="utf-8",
    )
    paths = {"config_file": config, "runtime_dir": root / "runtime"}
    eco = Ecosystem("demo", **paths) if ecosystem else None
    target = {"ecosystem": eco} if eco else {"workspace": project, **paths}
    runtime = eco.parallel("bench") if eco else parallel_runtime("bench", **target)
    runtime.windows.setup(project)
    server = create_server(**target, window="bench" if bound else None)
    tools = [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in await server.list_tools()
    ]
    return {
        **catalog_metrics(tools),
        "first_read_calls": await list_calls(server, bound, omit_version=False),
        "recovery_calls": await list_calls(server, bound, omit_version=True),
    }


async def main() -> dict:
    source = Path(aag.__file__).resolve().parents[1]
    report = {
        "python": platform.python_version(),
        "platform": platform.system(),
        "mcp": version("mcp"),
        "capabilities": CAPABILITIES,
        "python_source_sha256": source_digest(source),
    }
    for ecosystem in (False, True):
        for bound in (False, True):
            mode = ("ecosystem" if ecosystem else "individual") + ("_bound" if bound else "_unbound")
            with TemporaryDirectory() as folder:
                report[mode] = await measure(Path(folder).resolve(), ecosystem, bound)
    if source_digest(source) != report["python_source_sha256"]:
        raise RuntimeError("Source changed while measuring. Repeat on a stable checkout.")
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), indent=2))
