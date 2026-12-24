"""Exercise the real adapter entry points with local provider doubles and no credentials."""

import asyncio
import io
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from aag.adapters.lab import codex_skills, process
from aag.adapters.lab.claude import Claude
from aag.adapters.lab.codex import Codex
from aag.adapters.lab.copilot import Copilot
from aag.adapters.lab.simulator import Simulator
from aag.adapters.lab.transport import READS, Bridge
from aag.application.lab import DEFAULTS
from aag.application.service import parallel_runtime
from aag.contracts.validation import schema
from aag.domain.lab import Access, diagnose, event, row
from aag.domain.lab_history import coherent
from aag.interfaces import lab_worker
from aag.interfaces.lab_fixtures import configure_window
from aag.interfaces.mcp import create_server


def inventory_schema():
    return {
        "type": "object",
        "properties": {
            "observe": {"type": "string", "enum": ["off", "auto", "force"], "default": "off"}
        },
        "additionalProperties": False,
    }


def bridge():
    tool = NS(name="workspace_inventory", description="read", inputSchema=inventory_schema())
    return Bridge(AsyncMock(), [tool])


@pytest.mark.parametrize("boundary", ["before", "opening", "created", "between", "done"])
def test_worker_stop_boundaries(tmp_path, monkeypatch, boundary):
    root = tmp_path / "lab"
    root.mkdir()
    monkeypatch.chdir(root)
    signal = tmp_path / "stop"
    channel = bridge()
    signal_value = b"interrupted" if boundary in {"between", "done"} else b"cancelled"
    channel.client.call_tool.return_value = NS(
        structuredContent=dict(
            projects=[],
            observation=dict(source="inventory", available=True, coverage="complete", cached=False),
        ),
        isError=False,
    )

    class Agent(Simulator):
        async def open(self, *args):
            await super().open(*args)
            if boundary == "opening":
                signal.write_bytes(signal_value)
                await asyncio.Event().wait()

        async def turn(self, prompt):
            self.inferences += 1
            await self.bridge.invoke("workspace_inventory", {"observe": "auto"})
            if boundary == "done":
                signal.write_bytes(signal_value)
            return dict(
                model="fixture", answer="O inventário não comprova abertura na IDE.", tokens=12
            )

    agent = Agent(root)
    context = AsyncMock()
    context.__aenter__.return_value = channel
    monkeypatch.setattr(lab_worker, "lab_transport", lambda _: context)
    monkeypatch.setattr(lab_worker, "lab_provider", lambda *_: agent)
    job = dict(
        group="sdk",
        provider="simulator",
        model="auto",
        account="synthetic",
        billing="simulation",
        authorized=True,
        limits=DEFAULTS,
        spent=dict.fromkeys(DEFAULTS, 0),
        effort=None,
        ids=["H02-FONTE", "H02-NOVA"],
    )

    def progress(frame):
        if boundary == "created" and frame.get("active"):
            signal.write_bytes(signal_value)
        if boundary == "between" and frame["results"]:
            signal.write_bytes(signal_value)

    if boundary == "before":
        signal.write_bytes(signal_value)
    outcome = asyncio.run(asyncio.wait_for(lab_worker.execute(job, progress), 5))
    assert outcome["problem"] == signal_value.decode()
    if boundary in {"between", "done"}:
        (first,) = outcome["results"].values()
        assert (first["verdict"], first["tokens"], first["position"]) == ("PASS", 12, 1)
        assert agent.inferences == 1
    else:
        assert agent.inferences == 0


def test_cancel_before_the_first_turn_await(tmp_path):
    async def check():
        signal = tmp_path / "stop"
        signal.write_bytes(b"interrupted")
        stop = lab_worker._Stop(signal)
        channel = bridge()
        agent = AsyncMock()
        monitor = asyncio.create_task(stop.monitor())
        item = await stop.turn(agent, channel, lab_worker.cases["H02-AUTO"], "fixture")
        await monitor
        assert item["reason"] == "interrupted" and stop.active is None
        agent.turn.assert_not_awaited()

    asyncio.run(check())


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
def codex_double(tmp_path, codex_server):
    state = codex_server(tmp_path, ClosedTransport)
    state.client._reader_thread = NS(is_alive=lambda: True)
    return state


@pytest.mark.parametrize(
    ("case", "names"),
    [
        ("H02-FONTE", {"workspace_inventory"}),
        ("H02-AUTO", {"workspace_inventory"}),
        ("MCP-PENDING", {"workspace_inventory", "pending"}),
        ("H03", {"work_context"}),
        ("MCP-DEMANDS", {"work_context"}),
    ],
)
def test_tool_contract_at_sdk_boundaries(
    tmp_path, monkeypatch, codex_double, copilot_double, case, names
):
    pytest.importorskip("mcp")
    project = tmp_path / "repo"
    project.mkdir()
    options = configure_window(
        tmp_path, [project], ["parallel", "operations", "collaboration", "modules"], False
    )
    parallel_runtime(**options).windows.setup(project)
    server = create_server(**options)
    claude_client = Mock(return_value=AsyncMock())
    monkeypatch.setitem(
        sys.modules,
        "claude_agent_sdk",
        NS(
            ClaudeAgentOptions=NS,
            ClaudeSDKClient=claude_client,
            create_sdk_mcp_server=NS,
            tool=lambda *definition: lambda fn: definition,
        ),
    )

    async def check():
        channel = Bridge(AsyncMock(), await server.list_tools())
        assert channel.tools.keys() == READS
        channel.restrict(lab_worker.cases[case])
        assert channel.tools.keys() == names
        context = schema("workspace_context")
        del context["$id"], context["$schema"]
        schemas = {
            "workspace_inventory": inventory_schema(),
            "pending": {
                "type": "object",
                "properties": {"work_context": context},
                "required": ["work_context"],
                "additionalProperties": False,
            },
            "work_context": {
                "type": "object",
                "properties": {
                    "request": {
                        "type": "object",
                        "properties": {
                            "schema_version": {"type": "string", "const": "1"},
                            "action": {"type": "string", "enum": ["list"]},
                        },
                        "required": ["schema_version", "action"],
                        "additionalProperties": False,
                    }
                },
                "required": ["request"],
                "additionalProperties": False,
            },
        }
        expected = [(k, t.description, schemas[k]) for k, t in channel.tools.items()]
        codex, copilot, claude = Codex(tmp_path), Copilot(tmp_path), Claude(tmp_path)
        await codex.diagnose()
        await copilot.diagnose()
        for agent, model in (
            (codex, "from-catalog"),
            (copilot, "live-catalog"),
            (claude, "available"),
        ):
            await agent.open(channel, model, None, DEFAULTS)
            await agent.close()

        dynamic = codex_double.client.thread_start.call_args.args[0]["dynamicTools"]
        copilot_options = copilot_double[0].create_session.call_args.kwargs
        claude_options = claude_client.call_args.kwargs["options"]
        assert copilot_options["available_tools"] == list(channel.tools)
        assert claude_options.allowed_tools == ["mcp__lab__" + k for k in channel.tools]
        catalogs = {
            "codex": [(t["name"], t["description"], t["inputSchema"]) for t in dynamic],
            "copilot": [(t.name, t.description, t.parameters) for t in copilot_options["tools"]],
            "claude": claude_options.mcp_servers["lab"].tools,
        }
        assert catalogs == dict.fromkeys(("codex", "copilot", "claude"), expected)
        offered = {name: [description, spec] for name, description, spec in catalogs["codex"]}
        assert sha256(json.dumps(offered, sort_keys=True).encode()).hexdigest() == channel.catalog

    asyncio.run(check())


def test_cancel_before_start_and_failure_during_release(codex_double, tmp_path):
    async def check():
        agent = Codex(tmp_path)
        client = codex_double.client
        await agent.diagnose()
        channel = bridge()
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        entered = asyncio.Event()
        verify = agent._require_isolation

        async def checking():
            entered.set()
            await asyncio.Event().wait()

        agent._require_isolation = checking
        task = asyncio.create_task(agent.turn("first"))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        client.turn_start.assert_not_called()
        client.turn_interrupt.assert_not_called()
        client.unregister_turn_notifications.assert_not_called()
        agent._require_isolation = verify
        client.next_turn_notification.side_effect = [
            NS(method="model/rerouted", payload=NS(thread_id="thread", turn_id="turn"))
        ]
        client.unregister_turn_notifications.side_effect = OSError("private-cleanup")
        item = await lab_worker._turn(agent, channel, lab_worker.cases["H02-AUTO"], "from-catalog")
        assert item["reason"] == "identity_changed"
        with pytest.raises(RuntimeError, match="^provider_close_failed$"):
            await agent.close()
        client.turn_interrupt.assert_called_once_with("thread", "turn")
        client.close.assert_called_once()

    asyncio.run(asyncio.wait_for(check(), 5))


@pytest.mark.parametrize("turn_id", ["", " ", 7, "turn"])
def test_reject_invalid_or_reused_start_id(codex_double, tmp_path, turn_id):
    async def check():
        agent, client = Codex(tmp_path), codex_double.client
        channel = bridge()
        await agent.diagnose()
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        await agent.turn("one")
        client.turn_start.return_value.turn.id = turn_id
        with pytest.raises(ValueError, match="^unapproved_effect$"):
            await agent.turn("two")
        assert channel.violation == "unapproved_effect"
        channel.client.call_tool.assert_not_awaited()
        assert client.next_turn_notification.call_count == 1
        client.turn_interrupt.assert_not_called()
        assert client.unregister_turn_notifications.call_count == 2
        client.unregister_turn_notifications.assert_called_with(turn_id)
        await agent.close()

    asyncio.run(asyncio.wait_for(check(), 5))


@pytest.mark.parametrize(
    ("method", "field", "invalid"),
    [
        ("turn/started", "nested", "previous"),
        ("turn/completed", "nested", "previous"),
        ("turn/completed", "nested", ""),
        ("turn/completed", "nested", 1),
        ("turn/completed", "nested", None),
        ("item/agentMessage/delta", "turn_id", "previous"),
        ("item/agentMessage/delta", "item_id", " "),
        ("thread/tokenUsage/updated", "turn_id", None),
        ("item/started", "turn_id", "previous"),
        ("item/started", "thread_id", "private-other"),
        ("item/completed", "turn_id", 1),
        ("error", "thread_id", "private-other"),
        ("model/rerouted", "thread_id", "private-other"),
    ],
)
def test_untrusted_notification_cannot_replace_usage(
    codex_double, tmp_path, method, field, invalid
):
    async def check():
        agent, client, channel = Codex(tmp_path), codex_double.client, bridge()
        await agent.diagnose()
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        valid = NS(thread_id="thread", turn_id="turn", token_usage=NS(total=NS(total_tokens=12)))
        payload = NS(
            thread_id="thread",
            turn_id="turn",
            turn=NS(id="turn", status=NS(value="completed")),
            item_id="m",
            delta="private-foreign",
            item=codex_double.started.payload.item,
            token_usage=NS(total=NS(total_tokens=99)),
        )
        if field == "nested":
            payload.turn.id = invalid
        else:
            setattr(payload, field, invalid)
        client.next_turn_notification.side_effect = [
            NS(method="thread/tokenUsage/updated", payload=valid),
            NS(method=method, payload=payload),
            client.next_turn_notification.return_value,
        ]
        result = await lab_worker._turn(
            agent, channel, lab_worker.cases["H02-AUTO"], "from-catalog"
        )
        assert (result["verdict"], result["reason"], result["tokens"]) == (
            "FAIL",
            "identity_changed",
            12,
        )
        assert [e["op"] for e in result["events"]] == ["usage", "identity_changed"]
        assert client.next_turn_notification.call_count == 2
        assert channel.turn_diagnostic["stage"] == "first_notification"
        with pytest.raises(ValueError, match="identity_changed"):
            await agent.turn("blocked")
        client.turn_start.assert_called_once()
        client.unregister_turn_notifications.assert_called_once_with("turn")
        client.turn_interrupt.assert_called_once_with("thread", "turn")
        channel.client.call_tool.assert_not_awaited()
        await agent.close()

    asyncio.run(asyncio.wait_for(check(), 5))


@pytest.mark.parametrize(
    ("problem", "changes"),
    [
        ("no_start", {}),
        ("missing_id", {}),
        ("empty_id", {"callId": " "}),
        ("invalid_id", {"callId": 7}),
        ("different_id", {"callId": "different"}),
        ("tool", {"tool": "work_context"}),
        ("namespace", {"namespace": "apps"}),
        ("absent_namespace", {}),
        ("arguments", {"arguments": {"observe": "off"}}),
        ("missing_arguments", {}),
        ("json_type", {"arguments": {"observe": True}}),
        ("wrong_type", {}),
        ("terminal_status", {}),
        ("completed_item", {}),
        ("consumed", {}),
        ("duplicate_start", {}),
    ],
)
def test_tool_requires_single_matching_start(codex_double, tmp_path, problem, changes):
    agent, client, channel = Codex(tmp_path), codex_double.client, bridge()
    channel.client.call_tool.return_value = NS(structuredContent={"projects": []}, isError=False)
    start = codex_double.started
    item = start.payload.item.root
    request = codex_double.request | changes
    if problem == "missing_id":
        del request["callId"]
    elif problem == "absent_namespace":
        del request["namespace"]
    elif problem == "missing_arguments":
        del request["arguments"]
    elif problem == "wrong_type":
        item.type = "mcpToolCall"
    elif problem == "terminal_status":
        item.status.value = "completed"
    elif problem == "json_type":
        item.arguments = {"observe": 1}

    def stream():
        if problem != "no_start":
            yield start
        if problem == "completed_item":
            item.status.value = "completed"
            yield NS(method="item/completed", payload=start.payload)
        if problem in {"consumed", "duplicate_start"}:
            assert agent.handle("item/tool/call", request)["success"]
        if problem == "duplicate_start":
            yield start
        assert agent.handle("item/tool/call", request) == {"success": False, "contentItems": []}
        yield client.next_turn_notification.return_value

    async def check():
        await agent.diagnose()
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        client.next_turn_notification.side_effect = stream()
        result = await lab_worker._turn(
            agent, channel, lab_worker.cases["H02-AUTO"], "from-catalog"
        )
        assert (result["verdict"], result["reason"]) == ("FAIL", "unapproved_effect")
        calls = int(problem in {"consumed", "duplicate_start"})
        assert channel.client.call_tool.await_count == calls
        assert [e["kind"] for e in result["events"]] == [
            "attempt",
            "received",
            "result",
        ] * calls + ["sdk"]
        assert channel.turn_diagnostic.get("tool_requested", False) == bool(calls)
        assert agent._starts is None
        client.unregister_turn_notifications.assert_called_once_with("turn")
        await agent.close()

    asyncio.run(asyncio.wait_for(check(), 5))


@pytest.mark.parametrize(
    ("problem", "changes"),
    [
        ("valid", {}),
        ("missing", {}),
        ("missing_success", {"success": None}),
        ("failed", {"status": NS(value="failed"), "success": False}),
        ("false_success", {"success": False}),
        ("failed_status", {"status": NS(value="failed")}),
        ("in_progress", {"status": NS(value="inProgress")}),
        ("duplicate", {}),
        ("reused", {}),
        ("before_call", {}),
        ("no_result", {}),
        ("thread", {}),
        ("turn", {}),
        ("id", {"id": "other"}),
        ("tool", {"tool": "work_context"}),
        ("namespace", {"namespace": "apps"}),
        ("arguments", {"arguments": {"observe": "off"}}),
        ("other_type", {"type": "agentMessage"}),
        ("wrong_text", {"content_items": [NS(root=NS(type="inputText", text="other"))]}),
        ("wrong_format", {"content_items": [NS(root=NS(type="inputImage"))]}),
        ("empty_content", {"content_items": []}),
    ],
)
def test_dynamic_tool_completion(codex_double, tmp_path, problem, changes):
    agent, client, channel = Codex(tmp_path), codex_double.client, bridge()
    inventory = dict(
        projects=[dict(alias="repo-01", context="private-context")],
        observation=dict(source="inventory", available=True, coverage="complete", cached=False),
    )
    channel.client.call_tool.return_value = NS(structuredContent=inventory, isError=False)
    completed = codex_double.completed
    vars(completed.payload.item.root).update(changes)
    if problem in {"thread", "turn"}:
        setattr(completed.payload, f"{problem}_id", "other")
    if problem == "no_result":
        channel.invoke = AsyncMock(return_value=None)

    def stream():
        yield codex_double.started
        if problem == "before_call":
            yield completed
        reply = agent.handle("item/tool/call", codex_double.request)
        assert reply["success"] is (problem != "no_result")
        if problem != "missing":
            yield completed
        if problem == "duplicate":
            yield completed
        if problem == "reused":
            assert not agent.handle("item/tool/call", codex_double.request)["success"]
        yield NS(
            method="item/agentMessage/delta",
            payload=NS(thread_id="thread", turn_id="turn", item_id="m", delta="repo-01"),
        )
        yield client.next_turn_notification.return_value

    async def check():
        await agent.diagnose()
        await agent.open(channel, "from-catalog", None, DEFAULTS)
        client.next_turn_notification.side_effect = stream()
        result = await lab_worker._turn(
            agent, channel, lab_worker.cases["H02-AUTO"], "from-catalog"
        )
        if problem == "valid":
            expected = "PASS", "verified"
        elif problem in {"missing", "missing_success"}:
            expected = "NOT_VERIFIED", "visibility"
            assert not result["complete"] and channel.violation is None
        elif problem in {"thread", "turn"}:
            expected = "FAIL", "identity_changed"
        else:
            expected = "FAIL", "unapproved_effect"
        assert (result["verdict"], result["reason"]) == expected
        calls = int(problem not in {"before_call", "no_result"})
        assert channel.client.call_tool.await_count == calls
        assert [e["kind"] for e in result["events"] if e["kind"] != "sdk"] == [
            "attempt",
            "received",
            "result",
        ] * calls
        assert agent._starts is None and agent._tool is None
        client.unregister_turn_notifications.assert_called_once_with("turn")
        await agent.close()

    asyncio.run(asyncio.wait_for(check(), 5))


@pytest.mark.parametrize("failure", ["local_cancel", "release_error", "empty_timeout"])
def test_terminal_release_boundaries(codex_double, tmp_path, failure):
    async def check():
        agent, client = Codex(tmp_path), codex_double.client
        await agent.diagnose()
        await agent.open(bridge(), "from-catalog", None, DEFAULTS)
        if failure != "empty_timeout":
            client.next_turn_notification.side_effect = [
                NS(
                    method="item/agentMessage/delta",
                    payload=NS(thread_id="thread", turn_id="turn", item_id="m", delta="answer"),
                ),
                client.next_turn_notification.return_value,
            ]
        entered, proceed = asyncio.Event(), asyncio.Event()
        release = agent._release

        async def barrier(pending, interruptible):
            assert not interruptible
            entered.set()
            await proceed.wait()
            await release(pending, interruptible)
            if failure == "release_error":
                raise OSError("private-release")

        agent._release = barrier
        task = asyncio.create_task(agent.turn("one"))
        await entered.wait()
        if failure == "release_error":
            proceed.set()
            assert (await task)["answer"] == "answer"
            assert agent.bridge.close_failed
            with pytest.raises(RuntimeError, match="^provider_close_failed$"):
                await agent.close()
        else:
            task.cancel("timeout" if failure == "empty_timeout" else None)
            proceed.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            await agent.close()
        client.unregister_turn_notifications.assert_called_once_with("turn")
        client.turn_interrupt.assert_not_called()
        client.close.assert_called_once()

    asyncio.run(asyncio.wait_for(check(), 5))


def test_codex_read_account_and_ephemeral_thread_without_default_approvals(codex_double, tmp_path):
    client, constructor = codex_double.client, codex_double.constructor
    client.next_turn_notification.side_effect = [
        NS(
            method="item/agentMessage/delta",
            payload=NS(thread_id="thread", turn_id="turn", item_id="m", delta="answer"),
        ),
        client.next_turn_notification.return_value,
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
        assert (await agent.turn("one"))["answer"] == "answer"
        case = lab_worker.cases["H02-NOVA"]
        client.thread_start.return_value.thread.id = "other"
        await agent.open(bridge(), "from-catalog", None, DEFAULTS)

        def measured_then_denied():
            usage = NS(total=NS(total_tokens=13))
            yield NS(
                method="thread/tokenUsage/updated",
                payload=NS(thread_id="other", turn_id="turn", token_usage=usage),
            )
            assert handler("item/commandExecution/requestApproval", {}) == {"decision": "decline"}
            yield NS(method="error", payload=NS(thread_id="other", turn_id="turn"))

        client.next_turn_notification.side_effect = measured_then_denied()
        failure = await lab_worker._turn(agent, agent.bridge, case, "from-catalog")
        assert (failure["reason"], failure["tokens"]) == ("unapproved_effect", 13)
        assert {e["op"] for e in failure["events"]} == {"usage", "unapproved_effect", "sdk_error"}
        assert all(e["kind"] == "sdk" and "refusal" not in e for e in failure["events"])
        agent.bridge.client.call_tool.assert_not_awaited()
        finding = diagnose(failure, case)
        assert "refusal" not in finding
        assert (finding["transmission"], finding["receipts"]) == ("not_applicable", 0)
        with pytest.raises(ValueError, match="unapproved_effect"):
            await agent.turn("blocked")
        assert client.turn_start.call_count == 2

        channel = bridge()
        channel.restrict(case)
        channel.record(event("intent", "read", session="s1"))
        client.thread_start.return_value.thread.id = "thread"
        await agent.open(channel, "from-catalog", None, DEFAULTS)

        def deny_then(method):
            yield codex_double.started
            assert handler("item/tool/call", codex_double.request) == {
                "success": False,
                "contentItems": [],
            }
            yield NS(method=method, payload=NS(thread_id="thread", turn_id="turn"))

        client.next_turn_notification.side_effect = deny_then("error")
        result = await lab_worker._turn(agent, channel, case, "from-catalog")
        assert [e["op"] for e in result["events"]] == ["read", "inventory.auto", "sdk_error"]
        check_denial(case, channel, result, "codex", "from-catalog", None)

        channel = bridge()
        channel.restrict(case)
        await agent.open(channel, "from-catalog", None, DEFAULTS)

        client.next_turn_notification.side_effect = deny_then("model/rerouted")
        failure = await lab_worker._turn(agent, channel, case, "from-catalog")
        assert failure["reason"] == "identity_changed"
        assert any(e["outcome"] == "wrong" for e in failure["events"])
        await agent.cancel()
        await agent.close()
        assert client.turn_interrupt.call_count == 3
        client.turn_interrupt.assert_called_with("thread", "turn")
        assert client.unregister_turn_notifications.call_count == 4
        client.next_notification.assert_not_called()
        client.register_turn_notifications.assert_not_called()
        client.close.assert_called_once()

    asyncio.run(check())


MARKER = "fictitious-lab-credential"


def external_skill(personal, index=0):
    path = personal / ".agents" / "skills" / f"private-{index}" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(MARKER)
    return NS(
        scope=NS(value="user"),
        plugin_id=None,
        path=NS(root=str(path)),
        enabled=True,
        name=f"private-{index}",
        description=MARKER,
    )


@pytest.fixture
def private_sdk(codex_double, tmp_path, monkeypatch):
    state = codex_double
    state.personal = tmp_path / "personal"
    state.root = tmp_path / "job" / "lab"
    state.root.mkdir(parents=True)
    state.entry.cwd = str(state.root)
    monkeypatch.chdir(state.root)
    monkeypatch.setenv("HOME", str(state.root))
    monkeypatch.setenv("USERPROFILE", str(state.root))
    monkeypatch.setattr(codex_skills, "user_home", lambda: state.personal)
    env, state.proof = process.private_codex_profile(state.root)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("CODEX_API_KEY", MARKER)
    state.job = dict(group="doctor", provider="codex", private_profile=state.proof)
    state.agent = Codex(state.root, private_profile=state.proof)
    return state


@pytest.mark.parametrize("count", [1, 5, 9])
def test_private_user_skills_disabled_before_login(private_sdk, count):
    state = private_sdk
    state.entry.skills = [external_skill(state.personal, i) for i in range(count)]
    state.client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
    result = asyncio.run(state.agent.diagnose())
    assert result.problem is None
    assert state.writes == [s.path.root for s in state.entry.skills]
    assert all(Path(path).read_text() == MARKER for path in state.writes)
    state.client.account_login_start.assert_called_once()


def blocked(state, reason, *, problem="skills_not_isolated"):
    result = asyncio.run(lab_worker.sdk(state.root, state.job))
    assert result["problem"] == problem
    assert result["diagnostic"]["reason"] == reason
    for call in ("account_login_start", "account_read", "model_list", "thread_start", "turn_start"):
        getattr(state.client, call).assert_not_called()
    state.client.close.assert_called_once()
    for value in (MARKER, "private-", str(state.personal), "SKILL.md", "config.toml"):
        assert value not in json.dumps(result)
    return result["diagnostic"]


@pytest.mark.parametrize(
    "source",
    [
        "repo",
        "admin",
        "system",
        "unknown",
        "plugin",
        "relative",
        "parent",
        "sibling",
        "internal",
        "wrong_file",
        "alias",
        "hard_link",
        "duplicate",
        "missing",
    ],
)
def test_entire_inventory_checked_before_any_write(private_sdk, source):
    state = private_sdk
    good, other = (external_skill(state.personal, n) for n in (0, 1))
    state.entry.skills = [good, other]
    document = Path(other.path.root)
    error = "origin_denied"
    if source in ("repo", "admin", "system", "unknown"):
        other.scope.value = source if source != "unknown" else MARKER
    elif source == "plugin":
        other.plugin_id = MARKER
    elif source == "relative":
        other.path.root = str(document.relative_to(state.personal))
    elif source == "parent":
        other.path.root = str(document.parent / ".." / document.parent.name / document.name)
    elif source == "sibling":
        sibling = document.parents[2] / "skills-other" / "private"
        sibling.mkdir(parents=True)
        other.path.root = str(document.rename(sibling / document.name))
    elif source == "internal":
        state.personal = state.root
        state.entry.skills = [external_skill(state.root)]
    elif source == "wrong_file":
        other.path.root = str(document.rename(document.with_name("instructions.md")))
    elif source == "alias":
        alias = document.parents[1] / "alias"
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(document.parent), str(alias))
        else:
            alias.symlink_to(document.parent, target_is_directory=True)
        other.path.root = str(alias / document.name)
    elif source == "hard_link":
        document.with_name("alias").hardlink_to(document)
    elif source == "duplicate":
        other.path.root = good.path.root
        error = "inventory_incomplete"
    elif source == "missing":
        del other.path
        error = "inventory_incomplete"
    blocked(state, error)
    assert not state.writes


@pytest.mark.parametrize(
    "failure", ["no_proof", "external", "replaced", "existing", "late", "chatgpt"]
)
def test_never_write_to_unproven_or_inherited_profiles(private_sdk, monkeypatch, failure):
    state = private_sdk
    state.entry.skills = [external_skill(state.personal)]
    home = state.root / ".codex"
    config = home / "config.toml"
    if failure == "no_proof":
        del state.job["private_profile"]
    elif failure == "external":
        monkeypatch.setenv("CODEX_HOME", str(state.personal))
    elif failure == "replaced":
        home.rename(home.with_name("original"))
        home.mkdir()
    elif failure == "existing":
        config.write_text(MARKER)
    elif failure == "late":
        state.client.initialize.side_effect = lambda: config.write_text(MARKER)
    elif failure == "chatgpt":
        monkeypatch.delenv("CODEX_API_KEY")
        monkeypatch.setenv("CODEX_HOME", str(state.personal))
    if failure in ("no_proof", "external", "replaced", "existing"):
        result = asyncio.run(lab_worker.sdk(state.root, state.job))
        assert result["problem"] == "skills_not_isolated"
        assert result["diagnostic"]["reason"] == "profile_unverified"
        state.constructor.assert_not_called()
    else:
        blocked(state, "still_enabled" if failure == "chatgpt" else "profile_unverified")
    assert not state.writes and not (state.personal / "config.toml").exists()
    if failure in ("existing", "late"):
        assert config.read_text() == MARKER


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("query", "inventory_query_failed"),
        ("partial", "disable_failed"),
        ("positive", "disable_unconfirmed"),
        ("missing", "disable_unconfirmed"),
        ("persisted", "disable_unconfirmed"),
        ("extra_setting", "disable_unconfirmed"),
        ("effective", "disable_unconfirmed"),
        ("enabled", "still_enabled"),
        ("additional", "inventory_changed"),
        ("absent", "inventory_changed"),
        ("renamed", "inventory_changed"),
        ("changed_file", "inventory_changed"),
        ("errors", "discovery_error"),
        ("cwd", "cwd_mismatch"),
    ],
)
def test_failed_transition_never_logs_in_or_retries(private_sdk, fault, reason, capsys):
    state = private_sdk
    state.entry.skills = [external_skill(state.personal, n) for n in range(2)]
    config = state.root / ".codex" / "config.toml"
    original = state.client.request.side_effect

    def request(method, *args, **kwargs):
        if method == "skills/list" and fault == "query":
            raise RuntimeError(MARKER)
        if method == "skills/config/write" and fault == "partial" and state.writes:
            raise RuntimeError(MARKER)
        result = original(method, *args, **kwargs)
        if method == "skills/config/write":
            if fault == "positive":
                result.effective_enabled = True
            if fault == "missing":
                del result.effective_enabled
            if fault == "persisted":
                config.write_text("[[skills.config]]\nenabled = true\n")
            if fault == "extra_setting":
                with config.open("a") as stream:
                    stream.write(f'[features]\nshell_tool = true\nsecret = "{MARKER}"\n')
        if method == "config/read" and state.writes and fault == "effective":
            result.config.model_dump()["skills"]["config"].pop()
        if method == "skills/list" and state.writes:
            entry = result.data[0]
            if fault == "enabled":
                entry.skills[-1].enabled = True
            elif fault == "additional":
                entry.skills.append(external_skill(state.personal, 2))
            elif fault == "absent":
                entry.skills.pop()
            elif fault == "renamed":
                entry.skills[0].name += "-changed"
            elif fault == "changed_file":
                Path(entry.skills[0].path.root).write_text("different")
            elif fault == "errors":
                entry.errors = [MARKER]
            elif fault == "cwd":
                entry.cwd = str(state.personal)
        return result

    state.client.request.side_effect = request
    state.client.close.side_effect = RuntimeError(MARKER)
    report = blocked(state, reason)
    assert not any(capsys.readouterr())
    assert len(state.writes) == len(set(state.writes))
    if fault == "partial":
        assert report["disabled"] == len(state.writes) == 1
    elif fault == "enabled":
        assert report["remaining"] == 1 and len(state.writes) == 2
    elif fault == "errors":
        assert report["errors"] == 1


@pytest.mark.parametrize("change", ["document", "home", "deadline"])
def test_recheck_before_next_write(private_sdk, change):
    state = private_sdk
    state.entry.skills = [external_skill(state.personal, n) for n in range(2)]
    original = state.client.request.side_effect

    def request(method, *args, **kwargs):
        result = original(method, *args, **kwargs)
        if method == "skills/config/write" and len(state.writes) == 1:
            if change == "document":
                Path(state.entry.skills[1].path.root).write_text("replaced")
            elif change == "home":
                home = state.root / ".codex"
                home.rename(home.with_name("previous"))
                home.mkdir()
            else:
                state.proof["deadline"] = 0
        return result

    state.client.request.side_effect = request
    result = asyncio.run(lab_worker.sdk(state.root, state.job))
    assert result["problem"] == ("timeout" if change == "deadline" else "skills_not_isolated")
    assert len(state.writes) == 1
    state.client.account_login_start.assert_not_called()
    state.client.close.assert_called_once()


@pytest.mark.parametrize("signal", ["interrupted", "cancelled", "timeout"])
def test_stop_during_disable_preserves_primary_and_close_failure(private_sdk, signal):
    state = private_sdk
    state.entry.skills = [external_skill(state.personal, n) for n in range(3)]
    state.job["group"] = "sdk"
    original = state.client.request.side_effect

    def request(method, *args, **kwargs):
        if method == "skills/config/write" and state.writes:
            if signal == "timeout":
                raise TimeoutError(MARKER)
            raise asyncio.CancelledError(signal)
        return original(method, *args, **kwargs)

    state.client.request.side_effect = request
    state.client.close.side_effect = RuntimeError(MARKER)
    state.job.update(
        account="fixture",
        billing="apiKey",
        model="auto",
        authorized=True,
        limits=DEFAULTS,
        spent={},
    )
    result = asyncio.run(lab_worker.sdk(state.root, state.job))
    assert result["problem"] == signal and result["close_failed"]
    assert MARKER not in json.dumps(result) and len(state.writes) == 1
    state.client.account_login_start.assert_not_called()
    state.client.thread_start.assert_not_called()
    state.client.close.assert_called_once()


@pytest.mark.parametrize("stage", ["thread", "turn", "next_turn"])
@pytest.mark.parametrize("drift", ["new_skill", "setting", "rules", "replacement"])
def test_approved_inventory_is_rechecked_without_repair(private_sdk, stage, drift):
    state = private_sdk
    agent, client = state.agent, state.client
    state.entry.skills = [external_skill(state.personal)]
    client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
    channel = bridge()

    async def check():
        assert (await agent.diagnose()).authenticated
        if stage != "thread":
            await agent.open(channel, "from-catalog", None, DEFAULTS)
        if stage == "next_turn":
            await agent.turn("one")
        config = state.root / ".codex" / "config.toml"
        if drift == "new_skill":
            state.entry.skills.append(external_skill(state.personal, 1))
        elif drift == "setting":
            state.override["web_search"] = "live"
        elif drift == "rules":
            with config.open("a") as stream:
                stream.write("\n# changed\n")
        else:
            original = config.rename(config.with_name("original"))
            config.write_bytes(original.read_bytes())
        if stage == "thread":
            with pytest.raises(ValueError, match="^isolation$"):
                await agent.open(channel, "from-catalog", None, DEFAULTS)
            client.thread_start.assert_not_called()
        else:
            result = await lab_worker._turn(
                agent, channel, lab_worker.cases["H02-AUTO"], "from-catalog"
            )
            assert (result["verdict"], result["reason"]) == ("FAIL", "isolation")
            assert result["tokens"] is None and MARKER not in json.dumps(result)
        assert not agent.ready
        await agent.close()

    asyncio.run(check())
    assert client.turn_start.call_count == int(stage == "next_turn")
    assert len(state.writes) == 1


def test_reader_exit_before_login(private_sdk):
    client = private_sdk.client
    # Reader exited just after the successful config/read and skills/list.
    client._reader_thread.is_alive = lambda: client.request.call_count < 2
    result = asyncio.run(lab_worker.sdk(private_sdk.root, private_sdk.job))
    assert result["problem"] == "transport_failed"
    assert client.request.call_count == 2
    client.account_login_start.assert_not_called()
    client.account_read.assert_not_called()
    client.model_list.assert_not_called()
    client.close.assert_called_once()


def test_explicit_login_only_after_isolation(private_sdk, capsys):
    client = private_sdk.client
    client.start.side_effect = lambda: "CODEX_API_KEY" not in os.environ or pytest.fail("inherited")
    client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
    skill = external_skill(private_sdk.personal)
    skill.enabled = False
    private_sdk.entry.skills = [skill]
    result = asyncio.run(lab_worker.sdk(private_sdk.root, private_sdk.job))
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
    config = private_sdk.constructor.call_args.args[0]
    assert "features.skills" not in str(config)
    assert 'cli_auth_credentials_store="ephemeral"' in config.config_overrides
    assert MARKER not in str((result, config, capsys.readouterr()))
    assert not any((private_sdk.root / ".codex").iterdir())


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
def test_unproven_isolation_never_authenticates(private_sdk, change, reason):
    state = private_sdk
    if change in ("file", "missing_store"):
        state.override["cli_auth_credentials_store"] = "file" if change == "file" else None
    elif change == "shell":
        state.override["features"] = {"shell_tool": True}
    elif change == "enabled":
        state.entry.skills = [NS(enabled=True, description=MARKER)]
    elif change == "error":
        state.entry.errors = [MARKER]
    elif change == "wrong_cwd":
        state.entry.cwd = str(state.root.parent)
    elif change == "missing":
        state.data = []
    elif change == "duplicate":
        state.data *= 2
    elif change == "incomplete":
        del state.entry.errors
    else:
        state.entry.skills = [NS(description=MARKER)]
    agent = state.agent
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
def test_codex_identity_no_fallback(monkeypatch, private_sdk, failure, reason):
    client = private_sdk.client
    if failure == "chatgpt":
        monkeypatch.delenv("CODEX_API_KEY")
    if failure == "login":
        client.account_login_start.side_effect = RuntimeError(MARKER)
    elif failure == "mode":
        client.account_login_start.return_value = NS(root=NS(type="chatgpt"))
    elif failure in ("absent", "chatgpt"):
        client.account_read.return_value = NS(account=None)
    elif failure == "catalog":
        client.account_read.return_value = NS(account=NS(root=NS(type="apiKey")))
        client.model_list.side_effect = RuntimeError(MARKER)
    result = asyncio.run(lab_worker.sdk(private_sdk.root, private_sdk.job))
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
def test_worker_retains_safe_primary_reason(monkeypatch, capsys, private_sdk, exc, reason):
    client = private_sdk.client
    client.initialize.side_effect = exc
    client.close.side_effect = RuntimeError(MARKER)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(private_sdk.job)))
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

    # The real integration module may already have imported the submodule
    # used by diagnose(). Mask it as well as the package for this test only.
    if provider == "codex":
        monkeypatch.setitem(sys.modules, "openai_codex.client", None)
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
