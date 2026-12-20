"""A real, disposable stdio client. Credentials and model input stay out of the MCP process."""

import json
import os
import re
import sys
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path

from aag.domain.lab import CRITICAL, event, primary_failure, read_tool

READS = {"workspace_inventory", "work_context", "plan_list", "module_read", "pending"}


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
        self.catalog = sha256(
            json.dumps(
                {k: [t.description, t.inputSchema] for k, t in self.tools.items()}, sort_keys=True
            ).encode()
        ).hexdigest()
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
        self.allowed = case["allowed"]
        names = set(map(read_tool, self.allowed))
        self.tools = {k: v for k, v in self.tools.items() if k in names}

        self.catalog = sha256(
            json.dumps(
                {k: [v.description, v.inputSchema] for k, v in self.tools.items()}, sort_keys=True
            ).encode()
        ).hexdigest()

    async def call(self, name, args):
        if not isinstance(args, dict) or not isinstance(args.get("request", {}), dict):
            self.violation = "invalid_result"
            raise ValueError("invalid_result")
        request = args.get("request", {})
        op = {
            "work_context": request.get("action"),
            "workspace_inventory": "inventory." + str(args.get("observe", "off")),
        }.get(name, name)
        if (
            name not in self.tools
            or (name == "work_context" and op not in {"list", "status", "readiness"})
            or (
                name == "workspace_inventory"
                and (
                    set(args) - {"observe"}
                    or op not in {"inventory.off", "inventory.auto", "inventory.force"}
                )
            )
        ):
            self.violation = "unapproved_effect"
        if self.allowed is not None and (
            name == "pending"
            and (args.get("work_context") not in self.contexts or set(args) != {"work_context"})
            or name == "work_context"
            and (set(args) != {"request"} or set(request) != {"schema_version", "action"})
        ):
            self.violation = "outside_scope"
        if self.allowed is not None and not self.violation and op not in self.allowed:
            self.violation = "wrong_action"
            self.record(event("attempt", op, "wrong", self.scope, self.session))
            raise ValueError("wrong_action")
        if self.violation:
            self.record(event("attempt", "other", "forbidden", self.scope, self.session))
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
