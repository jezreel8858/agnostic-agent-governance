"""Local stdio peer for the pinned Python client. Only the scripted RPCs are valid."""

import json
import sys
import tomllib
from pathlib import Path

scenario, *settings = sys.argv[1:]
thread = "private-thread"
cwd = str(Path.cwd())
turns = 0
foreign = {
    "R4-A": {"item/agentMessage/delta"},
    "R4-B": {"turn/completed"},
    "R4-C": {"thread/tokenUsage/updated"},
    "R4-D": {"item/agentMessage/delta", "turn/completed", "thread/tokenUsage/updated"},
}
late_tools = {"R5-B", "R5-C", "R5-D"}
pending_tools = {"R5-E", "R5-F", "R5-G"}
invalid_calls = {
    "missing": {},
    "inactive": {},
    "empty": {"turnId": ""},
    "invalid_type": {"turnId": 1},
    "different": {"turnId": "private-other"},
    "other_thread": {"threadId": "private-other"},
    "previous": {"turnId": "private-turn-1"},
}


def send(**message):
    print(json.dumps(message), flush=True)


def notify(method, **params):
    source = "private-other" if method in foreign.get(scenario, ()) else thread
    send(method=method, params={"threadId": source, **params})


def respond(request, result):
    send(id=request["id"], result=result)


def tool_start(
    turn_id, call_id="private-call", *, emit=True, tool="workspace_inventory", observe="auto"
):
    item = dict(
        type="dynamicToolCall",
        id=call_id,
        namespace=None,
        tool=tool,
        arguments=(
            {"request": {"schema_version": "1", "action": "list"}}
            if tool == "work_context"
            else {"observe": observe}
        ),
        status="inProgress",
    )
    if emit:
        notify("item/started", turnId=turn_id, item=item, startedAtMs=1000)
    return dict(
        threadId=thread,
        turnId=turn_id,
        callId=item["id"],
        namespace=item["namespace"],
        tool=item["tool"],
        arguments=item["arguments"],
    )


def tool_completed(params, success, contents):
    item = dict(
        type="dynamicToolCall",
        id=params["callId"],
        namespace=params["namespace"],
        tool=params["tool"],
        arguments=params["arguments"],
        status="completed" if success else "failed",
        success=success,
        contentItems=contents,
        durationMs=1,
    )
    notify("item/completed", turnId=params["turnId"], item=item, completedAtMs=1001)


def call_tool(params):
    if scenario != "R5-B":
        params["supportedResultFormat"] = "structuredContent"
    send(id=params["callId"], method="item/tool/call", params=params)
    reply = json.loads(sys.stdin.readline())
    if reply.get("method") == "turn/interrupt":
        Path("interrupted").touch()
        respond(reply, {})
        reply = json.loads(sys.stdin.readline())
    assert reply["id"] == params["callId"]
    if reply["result"].get("success") is not True:
        Path("declined").touch()
        return None
    Path(f"forwarded-{turns}").touch()
    return reply["result"]["contentItems"]


def inventory(turn_id, *, reading=False, overrides=None, params=None):
    if reading:
        # Wait for the adapter's first blocking read before asking for MCP.
        assert json.loads(sys.stdin.readline())["method"] == "test/reading"
    if params is None:
        params = tool_start(turn_id)
    params.update(overrides or {})
    if scenario == "missing":
        del params["turnId"]
    contents = call_tool(params)
    if contents is None:
        return "private-denied"
    if scenario not in pending_tools and scenario != "completion_timeout":
        tool_completed(params, True, contents)
    (item,) = contents
    assert item["type"] == "inputText"
    projects = json.loads(item["text"])["projects"]
    return ", ".join(p["alias"] for p in projects)


def usage(n):
    return dict(
        cachedInputTokens=0,
        inputTokens=n - 2,
        outputTokens=2,
        reasoningOutputTokens=0,
        totalTokens=n,
    )


def messages(turn, script):
    key = turn["id"]
    for method, data in script["before"]:
        notify(method, **{"turnId": key, **data})
    if script["read"]:
        inventory(key)
    for method, data in script["after"]:
        notify(method, **{"turnId": key, **data})
    for total in (7, 12):
        notify(
            "thread/tokenUsage/updated",
            turnId=key,
            tokenUsage=dict(last=usage(total), total=usage(total)),
        )
    terminal = dict(
        turn,
        status="completed",
        items=script["terminal"],
        itemsView="summary" if script["terminal"] else "notLoaded",
    )
    notify("turn/completed", turn=terminal)


def events(turn, answer=None):
    key = turn["id"]
    if scenario.startswith("messages="):
        messages(turn, json.loads(scenario.removeprefix("messages=")))
        return
    if scenario.startswith("identity_"):
        assert json.loads(sys.stdin.readline())["method"] == "test/reading"
        notify(
            "thread/tokenUsage/updated",
            turnId=key,
            tokenUsage=dict(last=usage(7), total=usage(7)),
        )
        source = {"threadId": "private-other"}
        if scenario == "identity_missing":
            source.clear()
        if scenario == "identity_empty":
            source["threadId"] = ""
        if scenario == "identity_start":
            notify("turn/started", **source, turn=turn)
        elif scenario == "identity_error":
            notify(
                "error", **source, turnId=key, error={"message": "private-error"}, willRetry=False
            )
        elif scenario == "identity_reroute":
            notify(
                "model/rerouted",
                **source,
                turnId=key,
                fromModel="fixture",
                toModel="other",
                reason="highRiskCyberActivity",
            )
        else:
            send(
                method="item/agentMessage/delta",
                params=dict(**source, turnId=key, itemId="m", delta="private-foreign"),
            )
        return
    if scenario in {"pending", "terminal_pending"}:
        assert json.loads(sys.stdin.readline())["method"] == "test/reading"
        if scenario == "terminal_pending":
            notify("turn/completed", turn=dict(turn, status="completed"))
        inventory(key, params=tool_start(key, emit=False))
        return
    if scenario.startswith("error"):
        notify("error", turnId=key, error={"message": "private-error"}, willRetry=False)
        return
    if scenario == "reroute":
        notify(
            "model/rerouted",
            turnId=key,
            fromModel="fixture",
            toModel="other",
            reason="highRiskCyberActivity",
        )
        return
    if scenario == "mixed":
        send(method="test/global", params={})
        notify("item/agentMessage/delta", turnId="other", itemId="m", delta="foreign")
    if (
        scenario in {"second", "previous", "second_partial", "second_gap", "release_failure_pair"}
        and turns == 1
    ):
        inventory(key)
        answer = "O inventário não comprova abertura na IDE."
    elif scenario == "two_tools":
        notify("turn/started", turn=turn)
        first = tool_start(key)
        notify("test/ignored", turnId=key, delta="private-noise")
        second = tool_start(key, "private-second")
        for params in (second, first):
            answer = inventory(key, params=params)
    elif scenario in {"distinct_tools", "distinct_gap"}:
        first = tool_start(key, tool="work_context")
        second = tool_start(key, "private-second")
        contents = call_tool(first)
        answer = inventory(key, params=second)
        if scenario == "distinct_tools":
            tool_completed(first, True, contents)
    elif scenario == "unused" and turns == 1:
        tool_start(key)
        answer = "private-answer"
    elif scenario == "unused":
        answer = inventory(key, params=tool_start(key, emit=False))
    elif scenario.startswith("rpc-"):
        answer = inventory(key)
    elif scenario in foreign or scenario in {"R5-A", "R5-H"}:
        answer = inventory(key, reading=True)
    elif scenario in late_tools or scenario in pending_tools:
        if scenario in pending_tools:
            pending = tool_start(key)
        # No tool has run. Only this synthetic peer knows the fixture's aliases.
        answer = ", ".join(f"repo-{i:02d}" for i in range(11))
        if scenario in {"R5-D", "R5-F", "R5-G"}:
            for _ in range(20000):
                notify("item/agentMessage/delta", itemId="m", turnId=key, delta=" ")
    elif scenario in invalid_calls:
        answer = inventory(key, reading=True, overrides=invalid_calls[scenario])
    elif scenario in {
        "tool",
        "closing",
        "release_tool",
        "immediate",
        "completion_timeout",
        "release_failure",
        "empty_answer",
    }:
        answer = inventory(key, reading=scenario == "tool")
        if scenario == "empty_answer":
            answer = ""
    elif answer is None:
        answer = "private-answer"
    for delta in (answer[:3], answer[3:]):
        notify("item/agentMessage/delta", itemId="m", turnId=key, delta=delta)
    totals = [12 if turns == 1 else 19]
    if scenario == "unknown" or (scenario == "second_gap" and turns == 1):
        totals = []
    elif scenario.startswith("totals="):
        totals = json.loads(scenario.removeprefix("totals="))[turns - 1]
    for total in totals:
        notify(
            "thread/tokenUsage/updated",
            turnId=key,
            tokenUsage=dict(last=usage(12 if turns == 1 else 7), total=usage(total)),
        )
    if scenario in {"rpc-wrong", "rpc-forbidden"}:
        op = "force" if scenario == "rpc-wrong" else "unknown"
        assert call_tool(tool_start(key, "private-second", observe=op)) is None
        # No terminal. The adapter must still stop this live turn.
        return
    if scenario in {"rpc-malformed", "rpc-buffered"}:
        if scenario == "rpc-buffered":
            notify(
                "model/rerouted",
                turnId=key,
                fromModel="fixture",
                toModel="other",
                reason="highRiskCyberActivity",
            )
        # Break the SDK reader, keeping the peer's stdin open for a possible
        # (now impossible to complete) interrupt request.
        print("{", flush=True)
        return
    if scenario in {"partial", "completion_timeout"} or (
        scenario == "second_partial" and turns == 2
    ):
        return
    status = "failed" if scenario == "failed" else "completed"
    if scenario == "R5-G":
        tool_completed(pending, False, [])
    notify("turn/completed", turn=dict(turn, status=status))
    if scenario in late_tools:
        inventory(key)
    elif scenario in pending_tools:
        inventory(key, params=pending)


for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    params = request.get("params")
    if method == "initialize":
        respond(request, {"userAgent": "synthetic/0.179.0"})
    elif method == "initialized":
        continue
    elif method == "config/read":
        respond(request, dict(config=tomllib.loads("\n".join(settings)), origins={}))
    elif method == "skills/list":
        respond(request, dict(data=[dict(cwd=cwd, skills=[], errors=[])]))
    elif method == "thread/start":
        assert params["model"] == "fixture" and params["ephemeral"]
        assert params["sandbox"] == "read-only" and params["approvalPolicy"] == "never"
        if scenario == "tool":
            assert [tool["name"] for tool in params["dynamicTools"]] == ["workspace_inventory"]
        respond(
            request,
            dict(
                approvalPolicy="never",
                approvalsReviewer="user",
                cwd=cwd,
                model="fixture",
                modelProvider="openai",
                sandbox={"type": "readOnly"},
                thread=dict(
                    id=thread,
                    sessionId=thread,
                    cwd=cwd,
                    modelProvider="openai",
                    preview="",
                    turns=[],
                    ephemeral=True,
                    createdAt=1,
                    updatedAt=1,
                    cliVersion="0.179.0",
                    source="cli",
                    status={"type": "idle"},
                ),
            ),
        )
    elif method == "turn/start":
        assert params["threadId"] == thread
        turns += 1
        Path(f"started-{turns}").touch()
        turn = dict(id=f"private-turn-{turns}", items=[], status="inProgress")
        if scenario == "inactive":
            turn["status"] = "interrupted"
        if scenario in {"late", "no_id"}:
            Path("starting").touch()
            release = json.loads(sys.stdin.readline())
            assert release["method"] == "test/release"
        early = scenario.endswith("early")
        if early:
            events(turn)
        if scenario.startswith("messages="):
            notify("turn/started", turn=turn)
            for method, data in json.loads(scenario.removeprefix("messages="))["early"]:
                notify(method, turnId=turn["id"], **data)
        answer = None
        if scenario in {"before_start", "matching_before"}:
            answer = inventory("private-other" if scenario == "before_start" else turn["id"])
        respond(request, {"turn": turn})
        if scenario == "disconnect":
            break
        if scenario in {
            "silent",
            "close_error",
            "cleanup",
            "race",
            "broken_interrupt",
            "while_cancelling",
        } or (scenario == "second" and turns == 2):
            Path("waiting").touch()
        elif not early:
            events(turn, answer)
    elif method == "test/releasing":
        assert scenario == "while_releasing"
        inventory(turn["id"])
    elif method == "turn/interrupt":
        assert params == {"turnId": turn["id"], "threadId": thread}
        Path("interrupted").touch()
        if scenario == "broken_interrupt":
            break
        if scenario == "race":
            notify("turn/completed", turn=dict(turn, status="interrupted"))
        if scenario == "while_cancelling":
            inventory(turn["id"])
        respond(request, {})
    else:
        raise AssertionError("unexpected request")
