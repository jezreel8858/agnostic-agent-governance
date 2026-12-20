"""Exercise the real adapter entry points with local provider doubles and no credentials."""

import asyncio
import io
import json
import os
import sys
import tomllib
from hashlib import sha256
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from aag.adapters.lab.claude import Claude
from aag.adapters.lab.codex import Codex
from aag.adapters.lab.copilot import Copilot
from aag.adapters.lab.transport import Bridge
from aag.application.lab import DEFAULTS
from aag.domain.lab import Access, event, row
from aag.domain.lab_history import coherent
from aag.interfaces import lab_worker


def bridge():
    return Bridge(AsyncMock(), [NS(name="workspace_inventory", description="read", inputSchema={})])


def check_denial(case, channel, result, provider, requested, model):
    assert (result["verdict"], result["reason"], result["model"]) == ("FAIL", "wrong_action", model)
    channel.client.call_tool.assert_not_awaited()
    combination = dict(
        layer="sdk",
        provider=provider,
        host="none",
        sdk={"copilot": "1.0.35", "codex": "0.179.0", "claude": "0.2.200"}[provider],
        requested=requested,
        catalog=channel.catalog,
        ide=None,
        extension=None,
    )
    evidence = result.copy()
    combination["model"] = evidence.pop("model")
    assert coherent(case, row(case, combination, **evidence))


@pytest.fixture
def copilot_double(monkeypatch):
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
    return client, session


def test_copilot_native_discovery_and_permission_boundary(copilot_double, tmp_path):
    client, session = copilot_double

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
        channel = bridge()
        channel.invoke = AsyncMock(return_value={"projects": []})
        await agent.open(channel, "live-catalog", "low", DEFAULTS)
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


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("usage", "wrong_action"),
        ("retry", "wrong_action"),
        ("transport", "wrong_action"),
        ("mixed", "identity_changed"),
        ("cancel", "cancelled"),
        ("changed_error", "identity_changed"),
    ],
)
def test_copilot_usage_after_denial(copilot_double, tmp_path, mode, reason):
    client, session = copilot_double
    case = lab_worker.cases["H02-NOVA"]
    channel = bridge()
    channel.restrict(case)
    channel.record(event("intent", "read", session="s1"))

    async def check():
        agent = Copilot(tmp_path)
        await agent.diagnose()
        await agent.open(channel, "live-catalog", None, DEFAULTS)
        options = client.create_session.call_args.kwargs

        async def turn(*args, **kwargs):
            with pytest.raises(ValueError, match="wrong_action"):
                await options["tools"][0].handler(
                    NS(tool_name="workspace_inventory", arguments={"observe": "auto"})
                )
            for model in (
                ["live-catalog", "other"]
                if mode in {"mixed", "changed_error"}
                else ["live-catalog"]
            ):
                options["on_event"](
                    NS(
                        type=NS(value="assistant.usage"),
                        data=NS(model=model, input_tokens=3, output_tokens=2),
                    )
                )
            if mode == "retry":
                for observe in ("force", "auto"):
                    with pytest.raises(ValueError, match="wrong_action"):
                        await options["tools"][0].handler(
                            NS(tool_name="workspace_inventory", arguments={"observe": observe})
                        )
            if mode == "cancel":
                raise asyncio.CancelledError()
            if mode in {"changed_error", "transport"}:
                raise ConnectionError("private")
            return NS(data=NS(content="answer"))

        session.send_and_wait.side_effect = turn
        result = await lab_worker._turn(agent, channel, case, "live-catalog")
        await agent.close()
        return result

    result = asyncio.run(check())
    assert result["reason"] == reason
    assert result["tokens"] == (10 if reason == "identity_changed" else 5)
    assert [e["op"] for e in result["events"]][:3] == ["read", "inventory.auto", "usage"]
    if mode == "retry":
        assert [e["outcome"] for e in result["events"][3:]] == ["forbidden", "forbidden"]
    if mode in {"changed_error", "transport"}:
        assert result["events"][-1]["op"] == "provider_unavailable"
    if reason == "wrong_action":
        model = None if mode == "transport" else "live-catalog"
        check_denial(case, channel, result, "copilot", "live-catalog", model)


class ClosedTransport(Exception):
    pass


@pytest.fixture
def codex_double(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    client = Mock()
    client.account_login_start.return_value = NS(root=NS(type="apiKey"))
    client.account_read.return_value = NS(account=NS(root=NS(type="chatgpt", email="fixture")))
    client.model_list.return_value = NS(data=[NS(model="from-catalog", hidden=False)])
    constructor = Mock(return_value=client)
    entry = NS(cwd=str(tmp_path), skills=[], errors=[])
    state = NS(client=client, constructor=constructor, entry=entry, data=[entry], override={})
    types = NS(ConfigReadResponse=object, SkillsListResponse=list)

    def request(method, params, *, response_model):
        if method == "config/read":
            assert params == {"cwd": str(tmp_path)} and response_model is types.ConfigReadResponse
            options = constructor.call_args.args[0].config_overrides
            config = tomllib.loads("\n".join(options)) | state.override
            return NS(config=NS(model_dump=lambda **kwargs: config))
        assert method == "skills/list" and response_model is types.SkillsListResponse
        assert params == {"cwds": [str(tmp_path)], "forceReload": True}
        return NS(data=state.data)

    client.request.side_effect = request
    monkeypatch.setitem(sys.modules, "openai_codex", NS(CodexConfig=NS))
    monkeypatch.setitem(sys.modules, "openai_codex.client", NS(CodexClient=constructor))
    monkeypatch.setitem(sys.modules, "openai_codex.generated.v2_all", types)
    monkeypatch.setitem(
        sys.modules, "openai_codex.errors", NS(TransportClosedError=ClosedTransport)
    )
    return state


def test_codex_read_account_and_ephemeral_thread_without_default_approvals(codex_double, tmp_path):
    client, constructor = codex_double.client, codex_double.constructor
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

    async def check():
        agent = Codex(tmp_path)
        access = await agent.diagnose()
        assert access.billing == "chatgpt" and access.models == ("from-catalog",)
        client.account_login_start.assert_not_called()
        assert "cli_auth_credentials_store" not in str(constructor.call_args)
        client.turn_start.assert_not_called()
        await agent.open(bridge(), "from-catalog", None, DEFAULTS)
        config = client.thread_start.call_args.args[0]
        assert config["ephemeral"] and config["sandbox"] == "read-only"
        assert config["approvalPolicy"] == "never" and config["modelProvider"] == "openai"
        handler = constructor.call_args.kwargs["approval_handler"]
        assert handler("item/commandExecution/requestApproval", {}) == {"decision": "decline"}
        assert (await agent.turn("one"))["answer"] == "answer"
        case = lab_worker.cases["H02-NOVA"]
        client.next_notification.side_effect = [
            NS(
                method="thread/tokenUsage/updated",
                payload=NS(token_usage=NS(total=NS(total_tokens=13))),
            ),
            NS(method="error", payload=None),
        ]
        failure = await lab_worker._turn(agent, agent.bridge, case, "from-catalog")
        assert (failure["reason"], failure["tokens"]) == ("unapproved_effect", 13)
        assert {e["op"] for e in failure["events"]} == {"usage", "unapproved_effect", "sdk_error"}

        channel = bridge()
        channel.restrict(case)
        channel.record(event("intent", "read", session="s1"))
        await agent.open(channel, "from-catalog", None, DEFAULTS)

        def deny_then_error():
            with pytest.raises(ValueError, match="wrong_action"):
                handler(
                    "item/tool/call",
                    dict(
                        threadId="thread", tool="workspace_inventory", arguments={"observe": "auto"}
                    ),
                )
            return NS(method="error", payload=None)

        client.next_notification.side_effect = deny_then_error
        result = await lab_worker._turn(agent, channel, case, "from-catalog")
        assert [e["op"] for e in result["events"]] == ["read", "inventory.auto", "sdk_error"]
        check_denial(case, channel, result, "codex", "from-catalog", None)

        channel = bridge()
        channel.restrict(case)
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        with pytest.raises(ValueError, match="wrong_action"):
            await channel.invoke("workspace_inventory", {"observe": "auto"})
        client.next_notification.side_effect = [NS(method="model/rerouted", payload=None)]
        failure = await lab_worker._turn(agent, channel, case, "from-catalog")
        assert failure["reason"] == "identity_changed"
        assert any(e["outcome"] == "wrong" for e in failure["events"])
        await agent.cancel()
        await agent.close()
        client.turn_interrupt.assert_called_once_with("thread", "turn")
        client.close.assert_called_once()

    asyncio.run(check())


MARKER = "fictitious-lab-credential"


def test_explicit_login_only_after_isolation(monkeypatch, codex_double, tmp_path, capsys):
    monkeypatch.setenv("CODEX_API_KEY", MARKER)
    client = codex_double.client
    client.start.side_effect = lambda: "CODEX_API_KEY" not in os.environ or pytest.fail("inherited")
    client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
    codex_double.entry.skills = [NS(enabled=False)]
    result = asyncio.run(lab_worker.sdk(tmp_path, dict(group="doctor", provider="codex")))
    assert result["account"] == "key-" + sha256(MARKER.encode()).hexdigest()[:12]
    assert result["billing"] == "apiKey" and result["source"] == "app-server"
    assert result["authenticated"] and not result["problem"]
    assert [name for name, *_ in client.mock_calls] == [
        "start",
        "initialize",
        "request",
        "request",
        "account_login_start",
        "account_read",
        "model_list",
        "close",
    ]
    client.account_login_start.assert_called_once_with({"type": "apiKey", "apiKey": MARKER})
    client.account_read.assert_called_once_with({"refreshToken": False})
    config = codex_double.constructor.call_args.args[0]
    assert "features.skills" not in str(config)
    assert 'cli_auth_credentials_store="ephemeral"' in config.config_overrides
    assert MARKER not in str((result, config, capsys.readouterr()))
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change, reason",
    [
        ("file", "isolated_auth_unavailable"),
        ("missing_store", "isolated_auth_unavailable"),
        ("shell", "configuration_incompatible"),
        ("enabled", "skills_not_isolated"),
        ("error", "skills_not_isolated"),
        ("wrong_cwd", "skills_not_isolated"),
        ("missing", "skills_not_isolated"),
        ("duplicate", "skills_not_isolated"),
        ("incomplete", "skills_not_isolated"),
        ("unknown_enabled", "skills_not_isolated"),
    ],
)
def test_unproven_isolation_never_authenticates(
    monkeypatch, codex_double, tmp_path, change, reason
):
    monkeypatch.setenv("CODEX_API_KEY", MARKER)
    state = codex_double
    if change in ("file", "missing_store"):
        state.override["cli_auth_credentials_store"] = "file" if change == "file" else None
    elif change == "shell":
        state.override["features"] = {"shell_tool": True}
    elif change == "enabled":
        state.entry.skills = [NS(enabled=True, description=MARKER)]
    elif change == "error":
        state.entry.errors = [MARKER]
    elif change == "wrong_cwd":
        state.entry.cwd = str(tmp_path.parent)
    elif change == "missing":
        state.data = []
    elif change == "duplicate":
        state.data *= 2
    elif change == "incomplete":
        del state.entry.errors
    else:
        state.entry.skills = [NS(description=MARKER)]
    agent = Codex(tmp_path)
    result = asyncio.run(agent.diagnose())
    assert result.problem == reason and not result.authenticated and MARKER not in str(result)
    with pytest.raises(ValueError):
        asyncio.run(agent.open(bridge(), "from-catalog", None, DEFAULTS))
    for call in ("account_login_start", "account_read", "model_list", "thread_start", "turn_start"):
        getattr(state.client, call).assert_not_called()


@pytest.mark.parametrize(
    "failure, reason",
    [
        ("login", "credential_unconfirmed"),
        ("mode", "credential_unconfirmed"),
        ("absent", "credential_unconfirmed"),
        ("different", "identity_changed"),
        ("catalog", "catalog_unavailable"),
        ("chatgpt", "unauthenticated"),
    ],
)
def test_codex_identity_no_fallback(monkeypatch, tmp_path, codex_double, failure, reason):
    client = codex_double.client
    if failure != "chatgpt":
        monkeypatch.setenv("CODEX_API_KEY", MARKER)
    if failure == "login":
        client.account_login_start.side_effect = RuntimeError(MARKER)
    elif failure == "mode":
        client.account_login_start.return_value = NS(root=NS(type="chatgpt"))
    elif failure in ("absent", "chatgpt"):
        client.account_read.return_value = NS(account=None)
    elif failure == "catalog":
        client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
        client.model_list.side_effect = RuntimeError(MARKER)
    result = asyncio.run(lab_worker.sdk(tmp_path, dict(group="doctor", provider="codex")))
    assert result["problem"] == reason and MARKER not in str(result)
    if failure in ("login", "mode"):
        client.account_read.assert_not_called()
    if failure != "catalog":
        client.model_list.assert_not_called()
    if failure == "chatgpt":
        client.account_login_start.assert_not_called()
    client.close.assert_called_once()


@pytest.mark.parametrize(
    "exc, reason",
    [
        (
            ClosedTransport(
                "stderr_tail=WARNING: aliases\nError: unknown configuration field `features.skills`"
            ),
            "configuration_incompatible",
        ),
        (ClosedTransport("stderr_tail=WARNING: aliases"), "transport_failed"),
        (RuntimeError(MARKER), "initialization_failed"),
        (TimeoutError(MARKER), "timeout"),
    ],
)
def test_worker_retains_safe_primary_reason(monkeypatch, capsys, codex_double, exc, reason):
    monkeypatch.setenv("CODEX_API_KEY", MARKER)
    client = codex_double.client
    client.initialize.side_effect = exc
    client.close.side_effect = RuntimeError(MARKER)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"group":"doctor","provider":"codex"}'))
    lab_worker.main()
    captured = capsys.readouterr()
    assert json.loads(captured.out)["problem"] == reason
    assert not captured.err and MARKER not in captured.out and "aliases" not in captured.out
    client.account_login_start.assert_not_called()
    client.close.assert_called_once()


def test_unknown_failure_and_cleanup_do_not_leak(monkeypatch, capsys):
    agent = AsyncMock()
    agent.diagnose.side_effect = RuntimeError(MARKER)
    agent.cancel.side_effect = RuntimeError("identity_changed")
    agent.close.side_effect = RuntimeError("model_unavailable")
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *args: agent)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"group":"doctor","provider":"codex"}'))
    lab_worker.main()
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"problem": "provider_unavailable"}
    assert not captured.err
    agent.cancel.assert_awaited_once()
    agent.close.assert_awaited_once()


@pytest.mark.parametrize(
    ("signal", "expected"),
    [("interrupted", "interrupted"), ("cancelled", "cancelled"), ("timeout", "unauthenticated")],
)
def test_stop_during_close_after_access_failure(tmp_path, monkeypatch, capsys, signal, expected):
    root = tmp_path / "lab"
    root.mkdir()
    monkeypatch.chdir(root)
    agent = AsyncMock()
    agent.diagnose.return_value = Access(False, None, None, (), problem="unauthenticated")

    async def close():
        (tmp_path / "stop").write_bytes(signal.encode())
        await asyncio.sleep(2)  # The real worker monitor cancels this task.
        pytest.fail("stop was not delivered")

    agent.close.side_effect = close
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *args: agent)
    job = dict(
        group="sdk",
        provider="simulator",
        model="auto",
        account="synthetic",
        billing="simulation",
        authorized=True,
        limits=DEFAULTS,
        spent={},
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(job)))
    lab_worker.main()
    assert json.loads(capsys.readouterr().out)["problem"] == expected
    agent.close.assert_awaited_once()


@pytest.mark.parametrize("changed", [True, False])
def test_claude_api_only_and_no_inherited_tools(monkeypatch, tmp_path, changed):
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

        async def failed_stream():
            yield Assistant(model="available")
            with pytest.raises(ValueError, match="wrong_action"):
                await agent.bridge.invoke("workspace_inventory", {"observe": "auto"})
            if changed:
                yield Assistant(model="other")
            yield Result(
                is_error=True, usage={"input_tokens": 4, "output_tokens": 1}, total_cost_usd=0.03
            )

        case = lab_worker.cases["H02-NOVA"]
        agent.bridge.restrict(case)
        agent.bridge.events = [event("intent", "read", session="s1")]
        agent.bridge.usage = {}
        client.receive_response = failed_stream
        result = await lab_worker._turn(agent, agent.bridge, case, "available")
        assert result["tokens"] == 5
        assert result["cost_usd"] == pytest.approx(0.02)
        assert any(e["outcome"] == "wrong" for e in result["events"])
        assert [e["op"] for e in result["events"][-2:]] == ["usage", "sdk_error"]
        if changed:
            assert result["reason"] == "identity_changed"
        else:
            check_denial(case, agent.bridge, result, "claude", "available", None)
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
