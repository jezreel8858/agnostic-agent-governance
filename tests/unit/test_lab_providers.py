"""Exercise the real adapter entry points with local provider doubles and no credentials."""

import asyncio
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from aag.adapters.lab.claude import Claude
from aag.adapters.lab.codex import Codex
from aag.adapters.lab.copilot import Copilot
from aag.application.lab import DEFAULTS
from aag.domain.lab import Access


def bridge():
    return NS(
        events=[],
        session="s1",
        tools={"workspace_inventory": NS(description="read", inputSchema={})},
        invoke=AsyncMock(return_value={"projects": []}),
        violation=None,
    )


def test_copilot_native_discovery_and_permission_boundary(monkeypatch, tmp_path):
    session = NS(
        abort=AsyncMock(),
        disconnect=AsyncMock(),
        send_and_wait=AsyncMock(return_value=NS(data=NS(content="answer"))),
    )
    model = NS(id="live-catalog", policy=NS(state="enabled"), supported_reasoning_efforts=["low"])
    auth = NS(isAuthenticated=True, login="synthetic", authType="gh")
    client = NS(
        start=AsyncMock(),
        stop=AsyncMock(),
        create_session=AsyncMock(return_value=session),
        get_auth_status=AsyncMock(return_value=auth),
        list_models=AsyncMock(return_value=[model]),
    )
    for k in ("COPILOT_API_URL", "GITHUB_COPILOT_API_TOKEN", "AAG_LAB_COPILOT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(
        sys.modules, "copilot", NS(CopilotClient=Mock(return_value=client), Tool=NS, ToolResult=NS)
    )
    monkeypatch.setitem(
        sys.modules, "copilot.generated.rpc", NS(PermissionDecisionReject=lambda: "reject")
    )

    async def check():
        agent = Copilot(tmp_path)
        observed = await agent.diagnose()
        assert (observed.account, observed.billing, observed.source) == (
            "synthetic",
            "copilot",
            "gh",
        )
        assert observed.models == ("live-catalog",)
        session.send_and_wait.assert_not_called()
        await agent.open(bridge(), "live-catalog", "low", DEFAULTS)
        options = client.create_session.call_args.kwargs
        assert options["available_tools"] == ["workspace_inventory"]
        assert (
            options["skip_custom_instructions"] and options["on_permission_request"]() == "reject"
        )
        assert options["mcp_servers"] == {} and options["hook_directories"] == []
        result = await options["tools"][0].handler(
            NS(tool_name="workspace_inventory", arguments={})
        )
        assert "projects" in result.text_result_for_llm

        async def turn(*args, **kwargs):
            options["on_event"](
                NS(
                    type=NS(value="assistant.usage"),
                    data=NS(model="live-catalog", input_tokens=3, output_tokens=2),
                )
            )
            return NS(data=NS(content="answer"))

        session.send_and_wait.side_effect = turn
        result = await agent.turn("question")
        assert result["tokens"] == 5 and result["credits"] is None
        await agent.cancel()
        await agent.close()
        session.abort.assert_awaited_once()
        session.disconnect.assert_awaited_once()

    asyncio.run(check())


def test_codex_read_account_and_ephemeral_thread_without_default_approvals(monkeypatch, tmp_path):
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    client = Mock()
    client.account_read.return_value = NS(account=NS(root=NS(type="chatgpt", email="fixture")))
    client.model_list.return_value = NS(data=[NS(model="from-catalog", hidden=False)])
    client.thread_start.return_value = NS(
        thread=NS(id="thread"),
        model="from-catalog",
        model_provider="openai",
        instruction_sources=[],
    )
    client.turn_start.return_value = NS(turn=NS(id="turn"))
    client.next_notification.side_effect = [
        NS(method="item/agentMessage/delta", payload=NS(delta="answer")),
        NS(method="turn/completed", payload=NS(turn=NS(id="turn", status=NS(value="completed")))),
    ]
    constructor = Mock(return_value=client)
    monkeypatch.setitem(sys.modules, "openai_codex", NS(CodexConfig=NS))
    monkeypatch.setitem(sys.modules, "openai_codex.client", NS(CodexClient=constructor))

    async def check():
        agent = Codex(tmp_path)
        access = await agent.diagnose()
        assert access.billing == "chatgpt" and access.models == ("from-catalog",)
        client.turn_start.assert_not_called()
        await agent.open(bridge(), "from-catalog", None, DEFAULTS)
        config = client.thread_start.call_args.args[0]
        assert config["ephemeral"] and config["sandbox"] == "read-only"
        handler = constructor.call_args.kwargs["approval_handler"]
        assert handler("item/commandExecution/requestApproval", {}) == {"decision": "decline"}
        assert (await agent.turn("one"))["answer"] == "answer"
        await agent.cancel()
        await agent.close()
        client.turn_interrupt.assert_called_once_with("thread", "turn")
        client.close.assert_called_once()

    asyncio.run(check())


def test_claude_api_only_and_no_inherited_tools(monkeypatch, tmp_path):
    for key in (
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "not-eligible")
    agent = Claude(tmp_path)
    assert asyncio.run(agent.diagnose()).problem == "unauthenticated"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only")
    monkeypatch.setattr(
        "aag.adapters.lab.claude.catalog",
        lambda _: Access(True, "synthetic", "api", ("available",)),
    )

    class Assistant(NS):
        pass

    class Result(NS):
        pass

    async def stream():
        yield Assistant(model="available")
        yield Result(
            is_error=False,
            result="ok",
            usage={"input_tokens": 5, "output_tokens": 2},
            total_cost_usd=0.01,
        )

    client = NS(
        connect=AsyncMock(),
        query=AsyncMock(),
        interrupt=AsyncMock(),
        disconnect=AsyncMock(),
        receive_response=stream,
    )
    constructor = Mock(return_value=client)
    monkeypatch.setitem(
        sys.modules,
        "claude_agent_sdk",
        NS(
            ClaudeAgentOptions=NS,
            ClaudeSDKClient=constructor,
            AssistantMessage=Assistant,
            ResultMessage=Result,
            create_sdk_mcp_server=NS,
            tool=lambda *_: lambda fn: fn,
        ),
    )

    async def check():
        assert (await agent.diagnose()).billing == "api"
        client.query.assert_not_called()
        await agent.open(bridge(), "available", None, dict(DEFAULTS, cost_usd=0.1))
        options = constructor.call_args.kwargs["options"]
        assert options.tools == options.setting_sources == [] and options.strict_mcp_config
        assert options.max_budget_usd == 0.1 and options.allowed_tools == [
            "mcp__lab__workspace_inventory"
        ]
        assert (await agent.turn("question"))["tokens"] == 7
        await agent.cancel()
        await agent.close()
        client.interrupt.assert_awaited_once()
        client.disconnect.assert_awaited_once()

    asyncio.run(check())


@pytest.mark.parametrize("provider", ["copilot", "codex", "claude"])
def test_provider_import_failures_are_local(provider, tmp_path, monkeypatch):
    from aag.application.service import lab_provider

    monkeypatch.setitem(
        sys.modules,
        {"copilot": "copilot", "codex": "openai_codex", "claude": "claude_agent_sdk"}[provider],
        None,
    )
    instance = lab_provider(provider, tmp_path)
    with pytest.raises(ImportError):
        if provider == "claude":
            asyncio.run(instance.open(bridge(), "test", None, DEFAULTS))
        else:
            asyncio.run(instance.diagnose())
