"""A real, disposable stdio client. Credentials and model input stay out of the MCP process."""

import json
import os
import sys
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path

from aag.domain.lab import event

READS = {"workspace_inventory", "work_context", "plan_list", "module_read", "pending"}


@asynccontextmanager
async def connect(root, anchor="repo-00", window="pilot"):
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
            str(root / "operator.toml"),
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
        self.violation = None
        self.observation = {}
        self.session = "s1"
        self.scope = "A"
        self.complete = True

    def restrict(self, case):
        self.allowed = case["allowed"]
        names = {
            "workspace_inventory"
            if op.startswith("inventory.")
            else "work_context"
            if op == "list"
            else op
            for op in self.allowed
        }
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
            self.events.append(event("attempt", op, "wrong", self.scope, self.session))
            raise ValueError("wrong_action")
        if self.violation:
            self.events.append(event("attempt", "other", "forbidden", self.scope, self.session))
            raise ValueError("Unapproved request")
        self.events.append(event("attempt", op, "attempted", self.scope, self.session))
        try:
            result = await self.client.call_tool(name, args)
        except BaseException:
            self.complete = False
            raise
        data = result.structuredContent or {}
        self.events.append(event("received", op, "ok", self.scope, self.session))
        outcome = "ok"
        if result.isError:
            outcome = (
                "inventory_conflict"
                if data.get("error", {}).get("code") == "inventory_conflict"
                else "refused"
            )
        elif name == "workspace_inventory":
            self.contexts = [p["context"] for p in data["projects"] if p["alias"] == "repo-01"]
            self.observation = data.get("observation", {})
        elif op == "list":
            outcome = (
                "many"
                if data["has_more"] or len(data["items"]) > 1
                else "one"
                if data["items"]
                else "empty"
            )
        self.events.append(
            event("result", op, outcome, self.scope, self.session, data.get("observation"))
        )
        return data

    async def invoke(self, name, args):
        """Project only synthetic inventory, minimal read results and server errors."""
        data = await self.call(name, args)
        if "error" in data:
            return {"error": data["error"]["code"]}
        return data
