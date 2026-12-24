"""Claude Agent SDK using an explicit API identity, isolated from personal subscriptions."""

import asyncio
import json
import os
from hashlib import sha256
from http.client import HTTPSConnection

from aag.domain.lab import INSTRUCTIONS, Access


def catalog(key):
    connection = HTTPSConnection("api.anthropic.com", timeout=15)
    try:
        connection.request(
            "GET",
            "/v1/models?limit=1000",
            headers={"anthropic-version": "2023-06-01", "x-api-key": key},
        )
        response = connection.getresponse()
        if response.status != 200:
            return Access(
                False,
                None,
                None,
                (),
                problem={401: "unauthenticated", 403: "organization_policy"}.get(
                    response.status, "access_unverified"
                ),
            )
        data = json.loads(response.read(2**20))
        return Access(
            True,
            "key-" + sha256(key.encode()).hexdigest()[:12],
            "api",
            tuple(row["id"] for row in data["data"]),
            "models-api",
            enforceable=("cost_usd",),
        )
    finally:
        connection.close()


class Claude:
    def __init__(self, root):
        self.root = root
        self.client = None
        self.cost = 0

    async def diagnose(self):
        if any(
            os.getenv(k)
            for k in (
                "CLAUDE_CODE_USE_BEDROCK",
                "CLAUDE_CODE_USE_VERTEX",
                "CLAUDE_CODE_USE_FOUNDRY",
            )
        ):
            return Access(False, None, None, (), problem="enterprise_identity_unverified")
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            return Access(False, None, None, (), problem="unauthenticated")
        return await asyncio.to_thread(catalog, key)

    async def open(self, bridge, model, effort, limits):
        from claude_agent_sdk import (
            ClaudeAgentOptions,
            ClaudeSDKClient,
            create_sdk_mcp_server,
            tool,
        )

        def wrap(name, item):
            @tool(name, item.description, item.inputSchema)
            async def run(args):
                result = await bridge.invoke(name, args)
                return {"content": [{"type": "text", "text": json.dumps(result)}]}

            return run

        self.bridge = bridge
        self.model = model
        server = create_sdk_mcp_server(
            name="lab", tools=[wrap(k, t) for k, t in bridge.tools.items()]
        )
        options = ClaudeAgentOptions(
            cwd=self.root,
            model=model,
            effort=effort,
            system_prompt=INSTRUCTIONS,
            tools=[],
            skills=[],
            agents={},
            plugins=[],
            setting_sources=[],
            strict_mcp_config=True,
            mcp_servers={"lab": server},
            allowed_tools=["mcp__lab__" + k for k in bridge.tools],
            permission_mode="dontAsk",
            max_budget_usd=limits["cost_usd"],
            extra_args={"no-session-persistence": None},
            env={"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
        )
        self.client = ClaudeSDKClient(options=options)
        await self.client.connect()

    async def turn(self, prompt):
        from claude_agent_sdk import AssistantMessage, ResultMessage

        models = set()
        await self.client.query(prompt)
        async for message in self.client.receive_response():
            if isinstance(message, AssistantMessage):
                models.add(message.model)
                if message.model and message.model != self.model:
                    self.bridge.violation = "identity_changed"
            elif isinstance(message, ResultMessage):
                usage = message.usage or {}
                tokens = [usage.get(k) for k in ("input_tokens", "output_tokens")]
                cost = message.total_cost_usd
                previous = self.cost
                if cost is not None:
                    self.cost = cost
                measured = dict(
                    cost_usd=cost - previous if cost is not None else None,
                    tokens=sum(tokens) if None not in tokens else None,
                )
                self.bridge.measure(**measured)
                if message.is_error:
                    raise ValueError("sdk_error")
                return dict(
                    model=next(iter(models)) if len(models) == 1 else None,
                    answer=message.result or "",
                    **measured,
                )
        raise ValueError("incomplete_turn")

    async def cancel(self):
        if self.client:
            await self.client.interrupt()

    async def close(self):
        if self.client:
            await self.client.disconnect()
