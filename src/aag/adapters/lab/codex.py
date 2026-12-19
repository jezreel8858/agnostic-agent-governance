"""Local Codex app-server through the pinned Python SDK, with dynamic tools."""

import asyncio
import json
import os
from hashlib import sha256

from aag.domain.lab import INSTRUCTIONS, Access, event


class Codex:
    def __init__(self, root):
        self.root = root
        self.client = self.thread = self.current = self.bridge = None
        self.tokens = 0

    def handle(self, method, params):
        if (
            method != "item/tool/call"
            or self.bridge is None
            or params.get("threadId") != self.thread
        ):
            if self.bridge is not None:
                self.bridge.violation = "unapproved_effect"
            return {"decision": "decline"}
        value = asyncio.run_coroutine_threadsafe(
            self.bridge.invoke(params["tool"], params["arguments"]), self.loop
        ).result(60)
        return {"contentItems": [{"type": "inputText", "text": json.dumps(value)}], "success": True}

    async def diagnose(self):
        from openai_codex import CodexConfig
        from openai_codex.client import CodexClient

        config = CodexConfig(
            cwd=str(self.root),
            experimental_api=True,
            config_overrides=(
                'model_provider="openai"',
                "features.shell_tool=false",
                "features.multi_agent=false",
                "features.apps=false",
                "features.plugins=false",
                "features.hooks=false",
                "features.unified_exec=false",
                'web_search="disabled"',
                "analytics.enabled=false",
                "project_doc_max_bytes=0",
                'history.persistence="none"',
                "features.skills=false",
            ),
        )
        self.client = CodexClient(config, approval_handler=self.handle)
        await asyncio.to_thread(self.client.start)
        await asyncio.to_thread(self.client.initialize)
        result = await asyncio.to_thread(self.client.account_read, {"refreshToken": False})
        if not result.account:
            return Access(False, None, None, (), problem="unauthenticated")
        account = result.account.root
        api = os.getenv("CODEX_API_KEY")
        if account.type == "apiKey" and api:
            name = "key-" + sha256(api.encode()).hexdigest()[:12]
        elif account.type == "chatgpt" and not api:
            name = account.email
        else:
            return Access(True, None, None, (), problem="identity_changed")
        catalog = await asyncio.to_thread(self.client.model_list)
        return Access(
            True,
            name,
            account.type,
            tuple(m.model for m in catalog.data if not m.hidden),
            source="app-server",
        )

    async def open(self, bridge, model, effort, limits):
        self.loop = asyncio.get_running_loop()
        self.bridge = bridge
        self.effort = effort
        tools = [
            dict(type="function", name=k, description=t.description, inputSchema=t.inputSchema)
            for k, t in bridge.tools.items()
        ]
        result = await asyncio.to_thread(
            self.client.thread_start,
            dict(
                dynamicTools=tools,
                ephemeral=True,
                model=model,
                modelProvider="openai",
                cwd=str(self.root),
                developerInstructions=INSTRUCTIONS,
                sandbox="read-only",
                approvalPolicy="never",
            ),
        )
        self.thread = result.thread.id
        if result.model != model or result.model_provider != "openai" or result.instruction_sources:
            self.bridge.violation = "identity_changed"
            raise ValueError("identity_changed")
        self.model = result.model

    async def turn(self, prompt):
        result = await asyncio.to_thread(
            self.client.turn_start,
            self.thread,
            prompt,
            {"effort": self.effort} if self.effort else {},
        )
        self.current = result.turn.id
        text = []
        usage = None
        while True:
            message = await asyncio.to_thread(self.client.next_notification)
            payload = message.payload
            if message.method == "thread/tokenUsage/updated":
                usage = payload.token_usage.total.total_tokens
                self.bridge.events.append(event("sdk", "usage", session=self.bridge.session))
            if message.method == "item/agentMessage/delta":
                text.append(payload.delta)
            if message.method in {"model/rerouted", "error"}:
                self.bridge.violation = (
                    "identity_changed" if message.method == "model/rerouted" else "sdk_error"
                )
                raise ValueError("sdk_error")
            if message.method == "turn/completed" and payload.turn.id == self.current:
                if payload.turn.status.value != "completed":
                    raise ValueError("incomplete_turn")
                break
        tokens = usage - self.tokens if usage is not None else None
        if usage is not None:
            self.tokens = usage
        return dict(model=self.model, answer="".join(text), tokens=tokens)

    async def cancel(self):
        if self.current:
            await asyncio.to_thread(self.client.turn_interrupt, self.thread, self.current)

    async def close(self):
        if self.client:
            await asyncio.to_thread(self.client.close)
