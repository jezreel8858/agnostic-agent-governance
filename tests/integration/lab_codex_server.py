"""Local stdio peer for the pinned Python client. Only the scripted RPCs are valid."""

import json
import sys
import tomllib
from pathlib import Path

scenario, *settings = sys.argv[1:]
thread = "private-thread"
cwd = str(Path.cwd())
turns = 0


def send(**message):
    print(json.dumps(message), flush=True)


def notify(method, **params):
    send(method=method, params={"threadId": thread, **params})


def respond(request, result):
    send(id=request["id"], result=result)


def inventory(turn_id):
    if scenario == "tool":
        # Wait for the adapter's first blocking read before asking for MCP.
        assert json.loads(sys.stdin.readline())["method"] == "test/reading"
    send(
        id="read-1",
        method="item/tool/call",
        params=dict(
            threadId=thread,
            turnId=turn_id,
            callId="private-call",
            tool="workspace_inventory",
            arguments={"observe": "auto"},
        ),
    )
    reply = json.loads(sys.stdin.readline())
    assert reply["id"] == "read-1" and reply["result"]["success"] is True
    (item,) = reply["result"]["contentItems"]
    assert item["type"] == "inputText"
    projects = json.loads(item["text"])["projects"]
    return ", ".join(p["alias"] for p in projects)


def events(turn):
    key = turn["id"]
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
    if scenario in {"tool", "closing", "second"}:
        answer = inventory(key)
        if scenario == "second":
            answer = "O inventário não comprova abertura na IDE."
    else:
        answer = "private-answer"
    for delta in (answer[:3], answer[3:]):
        notify("item/agentMessage/delta", itemId="m", turnId=key, delta=delta)
    if scenario != "unknown":

        def usage(n):
            return dict(
                cachedInputTokens=0,
                inputTokens=n - 2,
                outputTokens=2,
                reasoningOutputTokens=0,
                totalTokens=n,
            )

        notify(
            "thread/tokenUsage/updated",
            turnId=key,
            tokenUsage=dict(
                last=usage(12 if turns == 1 else 7), total=usage(12 if turns == 1 else 19)
            ),
        )
    status = "failed" if scenario == "failed" else "completed"
    notify("turn/completed", turn=dict(turn, status=status))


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
        turn = dict(id=f"private-turn-{turns}", items=[], status="inProgress")
        if scenario in {"late", "no_id"}:
            Path("starting").touch()
            release = json.loads(sys.stdin.readline())
            assert release["method"] == "test/release"
        early = scenario.endswith("early")
        if early:
            events(turn)
        respond(request, {"turn": turn})
        if scenario == "disconnect":
            break
        if scenario in {"silent", "close_error", "cleanup", "race", "broken_interrupt"} or (
            scenario == "second" and turns == 2
        ):
            Path("waiting").touch()
        elif not early:
            events(turn)
    elif method == "turn/interrupt":
        assert params == {"turnId": turn["id"], "threadId": thread}
        Path("interrupted").touch()
        if scenario == "broken_interrupt":
            break
        if scenario == "race":
            notify("turn/completed", turn=dict(turn, status="interrupted"))
        respond(request, {})
    else:
        raise AssertionError("unexpected request")
