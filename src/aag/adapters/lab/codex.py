"""Local Codex app-server through the pinned Python SDK, with dynamic tools."""

import asyncio
import json
import os
import re
from hashlib import sha256
from pathlib import Path

from aag.adapters.lab.codex_skills import SkillIsolation
from aag.domain.lab import INSTRUCTIONS, Access

SETTINGS = {
    "model_provider": "openai",
    "features.shell_tool": False,
    "features.multi_agent": False,
    "features.apps": False,
    "features.plugins": False,
    "features.hooks": False,
    "features.unified_exec": False,
    "web_search": "disabled",
    "analytics.enabled": False,
    "project_doc_max_bytes": 0,
    "history.persistence": "none",
    "skills.bundled.enabled": False,
    "skills.include_instructions": False,
    "cloud.skills.enabled": False,
}


def configuration(root, *, api_key):
    from openai_codex import CodexConfig

    settings = dict(SETTINGS)
    if api_key:
        settings["cli_auth_credentials_store"] = "ephemeral"
    return CodexConfig(
        cwd=str(root),
        experimental_api=True,
        config_overrides=tuple(f"{key}={json.dumps(value)}" for key, value in settings.items()),
    )


def _matches(config, key, expected):
    for part in key.split("."):
        if not isinstance(config, dict) or part not in config:
            return False
        config = config[part]
    return type(config) is type(expected) and config == expected


def _isolated(entries, root):
    if len(entries) != 1:
        return False
    entry = entries[0]
    return (
        Path(entry.cwd) == root
        and entry.errors == []
        and isinstance(entry.skills, list)
        and all(skill.enabled is False for skill in entry.skills)
    )


def _failure(exc, stage):
    from openai_codex.errors import TransportClosedError

    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, TransportClosedError):
        # The pinned client appends stderr. Only the fatal CLI diagnostic is a signal.
        if stage == "initialization_failed" and re.search(
            r"(?:^|\n|stderr_tail=)Error: unknown configuration field `[^`\n]+`", str(exc)
        ):
            return "configuration_incompatible"
        return "transport_failed"
    if isinstance(exc, (BrokenPipeError, EOFError, ConnectionError)):
        return "transport_failed"
    return stage


class Codex:
    def __init__(self, root, *, private_profile=None):
        self.root = root
        self.private_profile = private_profile
        self.diagnostic = {}
        self.isolation = None
        self.ready = False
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

    async def initialize(self, *, api_key):
        """Prove isolation without credentials, account discovery or model calls."""
        from openai_codex.client import CodexClient

        self.isolation = SkillIsolation(self.root, api_key, self.private_profile)
        self.diagnostic = self.isolation.diagnostic
        stage = "skills_not_isolated"
        try:
            self.isolation.check_profile(fresh=True)
            stage = "initialization_failed"
            config = configuration(self.root, api_key=api_key)
            self.client = CodexClient(config, approval_handler=self.handle)
            await asyncio.to_thread(self.client.start)
            await asyncio.to_thread(self.client.initialize)
        except Exception as exc:
            return _failure(exc, stage)
        return await self._verify(initial=True)

    async def _disable(self, paths):
        from openai_codex.generated.v2_all import SkillsConfigWriteResponse

        guard = self.isolation
        if not guard.api_key or guard.written:
            raise ValueError("isolation")
        for path in paths:
            guard.check_candidate(path)
            guard.check_profile()
            guard.diagnostic["reason"] = "disable_failed"
            response = await asyncio.to_thread(
                self.client.request,
                "skills/config/write",
                {"path": path, "enabled": False},
                response_model=SkillsConfigWriteResponse,
            )
            guard.diagnostic["reason"] = "disable_unconfirmed"
            if (
                not isinstance(response, SkillsConfigWriteResponse)
                or response.effective_enabled is not False
            ):
                raise ValueError
            guard.check_profile(written=path)

    async def _verify(self, *, initial=False):
        from openai_codex.generated.v2_all import ConfigReadResponse, SkillsListResponse

        guard = self.isolation
        stage = "skills_not_isolated"
        try:
            guard.check_profile()
            stage = "configuration_incompatible"
            response = await asyncio.to_thread(
                self.client.request,
                "config/read",
                {"cwd": str(self.root)},
                response_model=ConfigReadResponse,
            )
            effective = response.config.model_dump(mode="json")
            if not all(_matches(effective, key, value) for key, value in SETTINGS.items()):
                return stage
            if guard.api_key and not _matches(effective, "cli_auth_credentials_store", "ephemeral"):
                return "isolated_auth_unavailable"
            stage = "skills_not_isolated"
            guard.check_effective(effective)
            guard.diagnostic["reason"] = "inventory_query_failed"
            inventory = await asyncio.to_thread(
                self.client.request,
                "skills/list",
                {"cwds": [str(self.root)], "forceReload": True},
                response_model=SkillsListResponse,
            )
            guard.diagnostic["reason"] = "inventory_incomplete"
            enabled = guard.classify(inventory.data)
            if initial and guard.api_key and enabled:
                await self._disable(enabled)
                return await self._verify()
            if not _isolated(inventory.data, self.root):
                guard.diagnostic["reason"] = "still_enabled"
                return stage
            guard.check_profile()
        except Exception as exc:
            return _failure(exc, stage)

    async def _require_isolation(self):
        problem = await self._verify()
        if problem:
            self.ready = False
            if problem == "timeout":
                raise TimeoutError
            raise ValueError("isolation")

    async def diagnose(self):
        self.ready = False
        api = os.environ.pop("CODEX_API_KEY", None)
        if api is not None and not api.strip():
            return Access(False, None, None, (), problem="unauthenticated")
        problem = await self.initialize(api_key=bool(api))
        if problem:
            return Access(False, None, None, (), problem=problem)
        stage = "unauthenticated"
        try:
            if api:
                stage = "credential_unconfirmed"
                login = await asyncio.to_thread(
                    self.client.account_login_start, {"type": "apiKey", "apiKey": api}
                )
                if login.root.type != "apiKey":
                    return Access(False, None, None, (), problem=stage)
            result = await asyncio.to_thread(self.client.account_read, {"refreshToken": False})
            if not result.account:
                return Access(False, None, None, (), problem=stage)
            account = result.account.root
            if account.type == "apiKey" and api:
                name = "key-" + sha256(api.encode()).hexdigest()[:12]
            elif account.type == "chatgpt" and not api and account.email:
                name = account.email
            else:
                return Access(False, None, None, (), problem="identity_changed")
        except Exception as exc:
            return Access(False, None, None, (), problem=_failure(exc, stage))
        try:
            catalog = await asyncio.to_thread(self.client.model_list)
            models = tuple(m.model for m in catalog.data if not m.hidden)
        except Exception as exc:
            return Access(
                True,
                name,
                account.type,
                (),
                source="app-server",
                problem=_failure(exc, "catalog_unavailable"),
            )
        self.ready = bool(models)
        return Access(
            True,
            name,
            account.type,
            models,
            source="app-server",
            problem=None if models else "catalog_unavailable",
        )

    async def open(self, bridge, model, effort, limits):
        if not self.ready:
            raise ValueError("isolated_auth_unavailable")
        self.loop = asyncio.get_running_loop()
        self.bridge = bridge
        self.effort = effort
        tools = [
            dict(type="function", name=k, description=t.description, inputSchema=t.inputSchema)
            for k, t in bridge.tools.items()
        ]
        await self._require_isolation()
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
        if not self.ready:
            raise ValueError("isolation")
        self.current = None
        await self._require_isolation()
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
                self.bridge.measure(tokens=usage - self.tokens if usage is not None else None)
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
        self.ready = False
        self.isolation = None
        if self.client:
            await asyncio.to_thread(self.client.close)
