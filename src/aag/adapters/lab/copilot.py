"""GitHub Copilot SDK. Let the runtime perform native authentication discovery."""

import json
import os

from aag.domain.lab import INSTRUCTIONS, Access


class Copilot:
    def __init__(self, root):
        self.root = root
        self.session = self.client = None
        self.usage = []
        self.previous = 0

    async def diagnose(self):
        from copilot import CopilotClient

        if os.getenv("GITHUB_COPILOT_API_TOKEN") or os.getenv("COPILOT_API_URL"):
            return Access(False, None, None, (), problem="direct_endpoint_unverified")
        self.client = CopilotClient(
            working_directory=str(self.root),
            log_level="error",
            github_token=os.environ.get("AAG_LAB_COPILOT_TOKEN"),
            builtin_plugin_directories=[],
        )
        await self.client.start()
        auth = await self.client.get_auth_status()
        if not auth.isAuthenticated:
            reason = (
                "expired" if "expir" in (auth.statusMessage or "").lower() else "unauthenticated"
            )
            return Access(False, None, None, (), problem=reason)
        try:
            catalog = await self.client.list_models()
        except Exception:
            return Access(True, auth.login, "copilot", (), problem="access_unverified")
        self.efforts = {m.id: m.supported_reasoning_efforts or [] for m in catalog}
        self.identity = (auth.login, auth.authType)
        models = tuple(m.id for m in catalog if m.policy is None or m.policy.state == "enabled")
        reason = None if models else "organization_policy" if catalog else "no_access"
        return Access(True, auth.login, "copilot", models, auth.authType, reason, ("credits",))

    async def open(self, bridge, model, effort, limits):
        from copilot import CopilotClient, Tool, ToolResult
        from copilot.generated.rpc import PermissionDecisionReject

        if effort and effort not in self.efforts[model]:
            raise ValueError("effort_unavailable")
        # Re-check the same identity in a private session home. A CLI-only login may
        # be unavailable there. Never substitute a different credential or account.
        await self.client.stop()
        self.client = CopilotClient(
            working_directory=str(self.root),
            base_directory=str(self.root / ".copilot"),
            github_token=os.environ.get("AAG_LAB_COPILOT_TOKEN"),
            log_level="error",
            builtin_plugin_directories=[],
        )
        await self.client.start()
        auth = await self.client.get_auth_status()
        if not auth.isAuthenticated or not auth.authType:
            raise ValueError("isolated_auth_unavailable")
        if self.identity != (auth.login, auth.authType):
            raise ValueError("identity_changed")
        if not any(
            m.id == model and (m.policy is None or m.policy.state == "enabled")
            for m in await self.client.list_models()
        ):
            raise ValueError("model_unavailable")

        async def handle(call):
            result = await bridge.invoke(call.tool_name, call.arguments)
            return ToolResult(text_result_for_llm=json.dumps(result))

        def observe(e):
            if e.type.value == "assistant.usage":
                self.usage.append(e.data)
                bridge.measure(tokens=self._tokens())
                if e.data.model and e.data.model != model:
                    bridge.violation = "identity_changed"

        tools = [
            Tool(
                name=k,
                description=t.description,
                parameters=t.inputSchema,
                handler=handle,
                skip_permission=True,
            )
            for k, t in bridge.tools.items()
        ]
        self.session = await self.client.create_session(
            model=model,
            reasoning_effort=effort,
            working_directory=str(self.root),
            on_permission_request=lambda *_: PermissionDecisionReject(),
            tools=tools,
            available_tools=list(bridge.tools),
            allow_multiple_tool_calls=False,
            system_message={"mode": "append", "content": INSTRUCTIONS},
            skip_custom_instructions=True,
            skill_directories=[],
            hook_directories=[],
            instruction_directories=[],
            agent_directories=[],
            plugin_directories=[],
            mcp_servers={},
            custom_agents=[],
            included_builtin_agents=[],
            request_extensions=False,
            memory={"enabled": False},
            infinite_sessions={"enabled": False},
            enable_session_telemetry=False,
            on_event=observe,
            session_limits={"max_ai_credits": limits["credits"]}
            if limits["credits"] is not None
            else None,
        )

    def _tokens(self):
        tokens = [n for u in self.usage for n in (u.input_tokens, u.output_tokens)]
        return sum(tokens) if tokens and None not in tokens else None

    async def turn(self, prompt):
        self.usage.clear()
        result = await self.session.send_and_wait(prompt, timeout=3600)
        models = {u.model for u in self.usage}
        credits = None
        try:
            totals = await self.session.rpc.usage.get_metrics()
            if totals.total_nano_aiu is not None:
                credits = (totals.total_nano_aiu - self.previous) / 1e9
                self.previous = totals.total_nano_aiu
        except Exception:
            pass  # No inference of credit cost from premium request multipliers.
        return dict(
            model=next(iter(models)) if len(models) == 1 else None,
            tokens=self._tokens(),
            credits=credits,
            answer=result.data.content if result else "",
        )

    async def cancel(self):
        if self.session:
            await self.session.abort()

    async def close(self):
        try:
            if self.session:
                await self.session.disconnect()
        finally:
            if self.client:
                await self.client.stop()
