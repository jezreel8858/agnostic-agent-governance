"""Reference MCP consumer for the discovery benchmark. No production imports this client."""

import json
from collections import Counter
from dataclasses import dataclass
from time import perf_counter_ns

from mcp import types

from benchmarks.context_matrix import work_request
from benchmarks.experience import size
from benchmarks.mcp_agents import digest


@dataclass(frozen=True, eq=False)
class Contract:
    """An immutable snapshot. Object identity belongs to one listing of one session."""

    name: str
    payload: bytes

    def definition(self):
        return json.loads(self.payload)


class Discovery:
    """One SDK connection. Only names and short descriptions cross the initial boundary."""

    def __init__(self, mode):
        if mode not in ("full", "progressive"):
            raise ValueError("Unknown discovery mode")
        self.mode = mode
        self.counts = Counter()
        self.calls = []
        self._epoch = 0
        self._session = None
        self.invalidate()

    def invalidate(self):
        if self._session is not None:
            self.counts["invalidations"] += 1
        self._epoch += 1
        self._session = None
        self._inventory = {}
        self._visible = {}
        self._index = {}
        self.identity = None

    async def notification(self, message):
        # The SDK calls this inside its receive loop. Never wait for a new RPC here.
        if isinstance(message, types.ServerNotification) and isinstance(
            message.root, types.ToolListChangedNotification
        ):
            self.invalidate()

    async def load(self, session, hello, *, capabilities, window):
        """Publish all pages together. A failed or superseded listing leaves no stale fallback."""
        self.invalidate()
        epoch = self._epoch
        tools, cursors = [], set()
        params = None
        while True:
            self.counts["list_calls"] += 1
            page = await session.list_tools(params=params)
            if epoch != self._epoch:
                raise RuntimeError("Listing invalidated during discovery")
            tools.extend(t.model_dump(mode="json", by_alias=True, exclude_none=True)
                         for t in page.tools)
            if page.nextCursor is None:
                break
            if page.nextCursor in cursors:
                raise ValueError("Repeated tools/list cursor")
            cursors.add(page.nextCursor)
            params = types.PaginatedRequestParams(cursor=page.nextCursor)

        inventory = {
            t["name"]: Contract(t["name"], json.dumps(
                t, ensure_ascii=False, separators=(",", ":")
            ).encode()) for t in tools
        }
        if len(inventory) != len(tools):
            raise ValueError("Ambiguous tool name")
        instructions = hello.instructions or ""
        self.identity = digest([hello.protocolVersion, capabilities, window, instructions, tools])
        self._inventory = inventory
        self._session = session
        self.counts["catalog_bytes"] += size(tools)
        self.counts["instructions_bytes"] += len(instructions.encode())
        if self.mode == "progressive" and all(t.get("description", "").strip() for t in tools):
            self._index = {t["name"]: t["description"].splitlines()[0].split(". ", 1)[0].rstrip(".")
                           for t in tools}
            self.counts["index_bytes"] += size(self._index)
        else:
            self.full()

    @property
    def initial(self):
        if self._index:
            return self._index.copy()
        return [contract.definition() for contract in self._visible.values()]

    def full(self):
        """Expose only still-missing definitions, without calling the server or changing scope."""
        if self._session is None:
            raise RuntimeError("Rediscover on the active connection")
        missing = [c for name, c in self._inventory.items() if name not in self._visible]
        if missing:
            self.counts["full_bytes"] += size([c.definition() for c in missing])
        # Preserve the original tools/list order even after out-of-order selections.
        self._visible = self._inventory.copy()
        self._index = {}

    def available(self, name):
        return name in self._index or name in self._visible

    def exposed(self, name):
        return self._visible[name]

    @property
    def exposure_bytes(self):
        return sum(self.counts[k] for k in ("instructions_bytes", "index_bytes",
                                            "full_bytes", "loaded_bytes"))

    def select(self, name):
        """Controlled exact-name intent, no search over hidden schemas or implicit substitute."""
        if not self.available(name):
            raise KeyError(name)
        self.counts["selections"] += 1
        if name in self._visible:
            self.counts["hits"] += 1
        else:
            contract = self._inventory[name]
            self._visible[name] = contract
            self.counts["loads"] += 1
            self.counts["loaded_bytes"] += len(contract.payload)
        return self.exposed(name)

    async def call(self, contract, arguments):
        if self._visible.get(contract.name) is not contract:
            raise ValueError("Foreign, stale or unexposed contract")
        # One call only, including on errors, cancellation or uncertain completion.
        result = await self._session.call_tool(contract.name, arguments)
        received = perf_counter_ns()
        data = result.structuredContent
        self.calls.append({
            "tool": contract.name, "input": digest(arguments), "output": digest(data),
            "error": data["error"]["code"] if result.isError else None,
            "io_bytes": size({"name": contract.name, "arguments": arguments}) + size(data),
            "received_ns": received, "exposure_bytes": self.exposure_bytes,
        })
        return result


def project_inputs(contract, row):
    """Route only the selected inventory context, including on an unbound server."""
    context = row["context"]
    if row["project_ref"] != context["project_ref"]:
        raise ValueError("Mismatched project reference")
    fields = contract.definition()["inputSchema"]["properties"]
    if "work_context" not in fields:
        raise ValueError("Missing project context contract")
    route = {"project_ref": row["project_ref"]} if "project_ref" in fields else {}
    return {"work_context": context, **route}


async def pending(client, original, *, bound):
    """Return the read and its exact selection, or no selection on failure. Retry at most once."""
    contract = client.select("pending")
    arguments = project_inputs(contract, original)
    result = await client.call(contract, arguments)
    if not result.isError:
        return result, original
    error = result.structuredContent["error"]
    previous = original["context"]
    if (error["code"] != "inventory_conflict" or error["operator_action_required"]
            or "workspace_inventory" not in error["remediation"] or "work_id" in previous):
        return result, None
    scope = {} if bound else {"window": previous["window"]}
    observed = await client.call(client.select("workspace_inventory"), {"observe": "auto", **scope})
    if observed.isError:
        return observed, None
    inventory = observed.structuredContent
    if (inventory["suspended"] or inventory["window"] != previous["window"]
            or inventory["generation"] <= previous["inventory_generation"]):
        return result, None
    matches = [row for row in inventory["projects"]
               if row.get("project_ref") == previous["project_ref"]]
    expected = {**previous, "inventory_generation": inventory["generation"]}
    if (len(matches) != 1 or matches[0].get("project_id") != original["project_id"]
            or matches[0].get("context") != expected):
        return result, None
    client.counts["recoveries"] += 1
    selected = matches[0]
    retry = await client.call(contract, project_inputs(contract, selected))
    return retry, None if retry.isError else selected


async def demands(client, window):
    """The only external input to the first read is the explicitly selected window."""
    contract = client.select("work_context")
    query = work_request(contract.definition(), "list", window)
    result = await client.call(contract, query)
    if result.isError:
        raise RuntimeError(result.structuredContent["error"]["code"])
    page = result.structuredContent
    if not page["items"]:
        return page, None
    item, = page["items"]  # This corpus has at most one demand. Never guess between targets.
    status = client.select("work_context")
    inputs = work_request(status.definition(), "status", window, work_id=item["work_id"])
    detail = await client.call(status, inputs)
    if detail.isError or detail.structuredContent["work_id"] != item["work_id"]:
        raise RuntimeError("Could not verify the selected demand")
    return page, detail.structuredContent
