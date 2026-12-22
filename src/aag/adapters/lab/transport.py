"""A real, disposable stdio client. Credentials and model input stay out of the MCP process."""

import json
import os
import re
import sys
from contextlib import asynccontextmanager
from copy import copy, deepcopy
from hashlib import sha256
from pathlib import Path

from aag.contracts.lab_inputs import supports_argument
from aag.contracts.validation import schema
from aag.domain.lab import CRITICAL, event, primary_failure, read_tool

READS = {"workspace_inventory", "work_context", "plan_list", "module_read", "pending"}
_OBSERVE = {"type": "string", "enum": ["off", "auto", "force"], "default": "off"}
_INVENTORY = {"observe": _OBSERVE}


def _project_inventory(tool):
    """Narrow the server contract once per SDK session, independently of turn policy."""
    schema = getattr(tool, "inputSchema", None)
    if not isinstance(schema, dict):
        raise ValueError("invalid_result")
    properties = schema.get("properties")
    if (
        schema.get("type") != "object"
        or schema.get("required")
        or not isinstance(properties, dict)
        or properties.get("observe") != _OBSERVE
    ):
        raise ValueError("invalid_result")
    projected = copy(tool)
    projected.inputSchema = {
        "type": "object",
        "properties": {key: deepcopy(properties[key]) for key in _INVENTORY},
        "additionalProperties": False,
    }
    projected.description = (
        "List admitted projects and contexts. linked=false means main checkout, independent "
        "of admission. Omit observe or use off for authorized selection only. Use auto for "
        "initial discovery and force for a fresh reading. Check source and available. "
        "complete covers that source alone. cached=false means no reuse. "
        "Inventory never proves IDE opening."
    )
    return projected


def _project_argument(tool, name, shape, example, description):
    if not supports_argument(getattr(tool, "inputSchema", None), name, shape, example):
        raise ValueError("invalid_result")
    projected = copy(tool)
    projected.inputSchema = {
        "type": "object",
        "properties": {name: shape},
        "required": [name],
        "additionalProperties": False,
    }
    projected.description = description
    return projected


def _project_pending(tool):
    context = schema("workspace_context")
    del context["$schema"], context["$id"]
    return _project_argument(
        tool,
        "work_context",
        context,
        dict(schema_version="1", window="w", inventory_generation=1, project_ref="A@" + "0" * 64),
        "Read pending items for the requested project. Pass its context from "
        "workspace_inventory unchanged as work_context.",
    )


def _project_work_context(tool):
    request = {
        "type": "object",
        "properties": {
            "schema_version": {"type": "string", "const": "1"},
            "action": {"type": "string", "enum": ["list"]},
        },
        "required": ["schema_version", "action"],
        "additionalProperties": False,
    }
    return _project_argument(
        tool,
        "request",
        request,
        {"schema_version": "1", "action": "list"},
        'List demands in the bound window with schema_version "1" and action list. '
        "Check has_more before inferring coverage.",
    )


_SDK_READS = {
    "workspace_inventory": (_project_inventory, {"inventory." + mode for mode in _OBSERVE["enum"]}),
    "pending": (_project_pending, {"pending"}),
    "work_context": (_project_work_context, {"list"}),
}


def _catalog(tools):
    offered = {k: [v.description, v.inputSchema] for k, v in tools.items()}
    return sha256(json.dumps(offered, sort_keys=True).encode()).hexdigest()


@asynccontextmanager
async def connect(root, anchor="repo-00", window="pilot", config="operator.toml"):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root = Path(root)
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC") if k in os.environ}
    env.update(dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR"), str(root)))
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-I",
            "-B",
            "-m",
            "aag",
            "--workspace",
            str(root / anchor),
            "--config",
            str(root / config),
            "mcp",
            "--window",
            window,
        ],
        cwd=root,
        env=env,
    )
    with open(os.devnull, "w") as quiet:
        async with stdio_client(params, errlog=quiet) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            yield Bridge(client, tools)


class Bridge:
    """The SDK can request only scoped reads. A response confirms actual receipt."""

    def __init__(self, client, tools):
        self.client = client
        self.tools = {t.name: t for t in tools if t.name in READS}
        self.catalog = _catalog(self.tools)
        self.events = []
        self.contexts = []
        self.allowed = None
        self._violation = None
        self.usage = {}
        self.facts = {}
        self.session = "s1"
        self.scope = "A"
        self.complete = True
        self.close_failed = False
        self.progress = None
        self.turn_diagnostic = {}

    def record(self, signal):
        self.events.append(signal)
        if self.progress:
            self.progress()

    @property
    def violation(self):
        return self._violation

    @violation.setter
    def violation(self, reason):
        self._violation = primary_failure(self._violation, reason)
        if reason in CRITICAL or reason == "sdk_error":
            self.record(event("sdk", reason, "failed", session=self.session))

    def measure(self, **values):
        self.usage.update(values)
        self.record(event("sdk", "usage", session=self.session))

    def restrict(self, case):
        names = set()
        for op in case["allowed"]:
            name = read_tool(op)
            if name not in self.tools or name not in _SDK_READS or op not in _SDK_READS[name][1]:
                raise ValueError("invalid_result")
            names.add(name)
        self.tools = {k: _SDK_READS[k][0](v) for k, v in self.tools.items() if k in names}
        self.allowed = case["allowed"]
        self.catalog = _catalog(self.tools)

    async def call(self, name, args):
        exposed = isinstance(name, str) and name in self.tools
        if not isinstance(args, dict) or (
            exposed
            and name != "workspace_inventory"
            and not isinstance(args.get("request", {}), dict)
        ):
            self.violation = "invalid_result"
            raise ValueError("invalid_result")
        request = args.get("request", {})
        op = name
        refusal = None
        if not exposed:
            refusal = "tool_not_exposed"
        elif name == "work_context":
            op = request.get("action")
            if op not in ("list", "status", "readiness"):
                refusal = "unsupported_action"
        elif name == "workspace_inventory":
            observe = args.get("observe", _OBSERVE["default"])
            if args.keys() - _INVENTORY.keys():
                refusal = "unexpected_argument"
            elif observe not in _OBSERVE["enum"]:
                refusal = "invalid_observe"
            else:
                op = "inventory." + observe
        if refusal:
            self.violation = "unapproved_effect"
        if self.allowed is not None and (
            name == "pending"
            and (args.get("work_context") not in self.contexts or set(args) != {"work_context"})
            or name == "work_context"
            and isinstance(request, dict)
            and (set(args) != {"request"} or set(request) != {"schema_version", "action"})
        ):
            self.violation = "outside_scope"
            refusal = refusal or "outside_scope"
        if self.allowed is not None and not self.violation and op not in self.allowed:
            self.violation = "wrong_action"
            self.record(event("attempt", op, "wrong", self.scope, self.session))
            raise ValueError("wrong_action")
        if self.violation:
            denied = event("attempt", "other", "forbidden", self.scope, self.session)
            self.record(dict(denied, refusal=refusal or "prior_violation"))
            raise ValueError(self.violation)
        self.record(event("attempt", op, "attempted", self.scope, self.session))
        try:
            result = await self.client.call_tool(name, args)
        except BaseException:
            self.complete = False
            raise
        data = result.structuredContent or {}
        self.record(event("received", op, "ok", self.scope, self.session))
        outcome = "ok"
        if result.isError:
            outcome = (
                "inventory_conflict"
                if data.get("error", {}).get("code") == "inventory_conflict"
                else "refused"
            )
        elif name == "workspace_inventory":
            self.contexts = [p["context"] for p in data["projects"] if p["alias"] == "repo-01"]
            observation = data.get("observation", {})
            self.facts = {
                **{k: observation.get(k) for k in ("source", "available", "coverage", "cached")},
                "op": op,
                "count": len(data["projects"]),
                "aliases": tuple(
                    p["alias"] for p in data["projects"] if re.fullmatch(r"repo-\d{2}", p["alias"])
                ),
            }
        elif name == "pending":
            self.facts = dict(
                op=op,
                count=len(data["items"]),
                more=data.get("has_more"),
                target="repo-01" if args.get("work_context") in self.contexts else None,
            )
        elif op == "list":
            self.facts = dict(
                op=op,
                count=len(data["items"]),
                more=data["has_more"],
                references=tuple(
                    ref.casefold()
                    for item in data["items"]
                    if isinstance(ref := item.get("reference"), str)
                    and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", ref)
                ),
            )
            outcome = (
                "many"
                if data["has_more"] or len(data["items"]) > 1
                else "one"
                if data["items"]
                else "empty"
            )
        if self.facts:
            self.facts.update(scope=self.scope, outcome=outcome)
        self.record(event("result", op, outcome, self.scope, self.session, data.get("observation")))
        return data

    async def invoke(self, name, args):
        """Project only synthetic inventory, minimal read results and server errors."""
        data = await self.call(name, args)
        if "error" in data:
            return {"error": data["error"]["code"]}
        return data
