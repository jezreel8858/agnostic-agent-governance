"""Final-answer selection through the real SDK, worker and disposable MCP server."""

import asyncio
import json
import os
from contextlib import nullcontext
from unittest.mock import AsyncMock, patch

import pytest
from lab_codex_turns import LocalCodex, synthetic_config
from lab_codex_turns import server as server

from aag.adapters.lab import codex, process
from aag.adapters.lab.transport import Bridge
from aag.application.service import lab_transport
from aag.interfaces import lab_worker

LIST = ", ".join(f"repo-{i:02d}" for i in range(11))
WRONG = f"Há 12 projetos disponíveis. {LIST}"
PART = "repo-00, repo-01"
NOTE = "Vou consultar o inventário. "
BAD = "Há 15 projetos disponíveis. "
EXPLICIT = "explicit_final"
SINGLE = "single_unphased"
MISSING = "final_answer_missing"
AMBIGUOUS = "final_answer_ambiguous"
CONFLICT = "conflicting_message_content"


def item(text=LIST, key="answer", phase="final_answer"):
    data = dict(id=key, text=text, type="agentMessage")
    if phase:
        data["phase"] = phase
    return data


def delta(text, key="answer"):
    return "item/agentMessage/delta", dict(itemId=key, delta=text)


def message(text=LIST, key="answer", phase="final_answer", *, initial="same", fragments=None):
    start = item("", key, phase if initial == "same" else initial)
    return [
        ("item/started", dict(item=start, startedAtMs=1000)),
        *(delta(part, key) for part in ([text] if fragments is None else fragments)),
        ("item/completed", dict(item=item(text, key, phase), completedAtMs=1002)),
    ]


def comment(text=NOTE, key="note", **options):
    return message(text, key, "commentary", **options)


def foreign(**source):
    return [(name, {**data, **source}) for name, data in comment(BAD)]


def case(
    label,
    after,
    strategy=EXPLICIT,
    *,
    before=(),
    terminal=(),
    early=(),
    read=True,
    answer=LIST,
    reason=None,
    counts=None,
    live=False,
):
    script = dict(before=before, after=after, terminal=terminal, early=early, read=read)
    if strategy in {MISSING, AMBIGUOUS, CONFLICT}:
        answer = ""
    reason = reason or ("verified" if answer else "human_review")
    return pytest.param(script, strategy, answer, reason, counts, live, id=label)


@pytest.fixture(scope="module")
def inventory(server):
    """Replay a real receipt for variations that differ only in message frames."""

    async def capture():
        async with lab_transport(server) as bridge:
            receipt = await bridge.client.call_tool("workspace_inventory", {"observe": "auto"})
            assert not receipt.isError
            return list(bridge.tools.values()), receipt

    return asyncio.run(asyncio.wait_for(capture(), 30))


FINAL = message()
TOOL = dict(
    type="dynamicToolCall",
    id="private-call",
    namespace=None,
    tool="workspace_inventory",
    arguments={"observe": "auto"},
    status="completed",
    success=True,
    durationMs=1,
)
DIRECT = dict(
    type="mcpToolCall", id="direct", server="other", tool="read", arguments={}, status="completed"
)
INTERLEAVED = [
    frame
    for pair in zip(
        message(fragments=[LIST[:5], LIST[5:]]),
        comment(fragments=[NOTE[:5], NOTE[5:]]),
        strict=True,
    )
    for frame in pair
]


@pytest.mark.parametrize(
    "script,strategy,answer,reason,counts,live",
    [
        case("B01", FINAL, counts=(1, 0, 1)),
        case("B02", message(fragments=[LIST[:5], LIST[5:16], LIST[16:]])),
        case("B03", FINAL, before=comment()),
        case("B04", FINAL, before=comment("Vou verificar se estão abertos na IDE. ")),
        case("B05", FINAL, before=comment(BAD), live=True),
        case("B06", FINAL, before=comment("Vou buscar repo-98. ")),
        case("B07", FINAL, before=comment() + comment(BAD, "other"), counts=(3, 2, 1)),
        case("B08", message(phase=None), SINGLE, counts=(1, 0, 0)),
        case("B09", comment(LIST), MISSING, counts=(1, 1, 0), live=True),
        case("B10", message(WRONG, "first") + FINAL, AMBIGUOUS, counts=(2, 0, 2)),
        case("B11", message(fragments=[LIST[:2], LIST[2:]]), terminal=[item()]),
        case("B12", message(fragments=[WRONG]), CONFLICT, live=True),
        case("B13", message(fragments=[LIST, LIST]), CONFLICT),
        case("B14", FINAL + foreign(threadId="elsewhere"), None, reason="identity_changed"),
        case("B15", foreign(turnId="elsewhere") + FINAL, counts=(1, 0, 1)),
        case("B16", [], MISSING, counts=(0, 0, 0)),
        case("B17", comment("Vou conferir repo-97. ") + FINAL),
        case("B18", message(WRONG), before=comment(LIST), answer=WRONG, reason="semantic_error"),
        case("B19", FINAL, before=comment("Nenhum projeto está disponível. ")),
        case("B20", [delta(NOTE, "one"), delta(LIST)], AMBIGUOUS, counts=(2, 0, 0)),
        case("B21", message(BAD, "first", "partial_answer") + FINAL, counts=(2, 1, 1)),
        case("B22", message(fragments=[]), live=True),
        case("B23", FINAL, CONFLICT, terminal=[item(WRONG)]),
        case("B24", message(BAD, "one", None) + message(phase=None), AMBIGUOUS),
        case("B25", INTERLEAVED),
        case("B26", [], terminal=[item()]),
        case(
            "B27",
            message(PART),
            before=comment(LIST),
            answer=PART,
            reason="human_review",
            live=True,
        ),
        case("B28", FINAL + [FINAL[-1]], AMBIGUOUS),
        case("B29", message(initial="commentary"), AMBIGUOUS),
        case("B30", message(initial=None)),
        case("B31", [delta(LIST)], SINGLE),
        case("B32", message("   "), MISSING, counts=(1, 0, 1)),
        case("B33", FINAL, before=comment("Apenas repo-00 está disponível. ")),
        case("B34", message(phase=None), terminal=[item()]),
        case("B35", message(BAD, "first", None) + FINAL, AMBIGUOUS),
        case("B36", message(phase="partial_answer"), MISSING, counts=(1, 1, 0)),
        case("G18", FINAL, early=comment(BAD)),
        # Keep both consecutive zeroes of the first alias in the verified list.
        case("same-delta", message(fragments=[LIST[:5], "0", "0", LIST[7:]])),
        case("no-call", FINAL, read=False, reason="omitted"),
        case("no-witness", comment(LIST), MISSING, read=False, reason="visibility"),
        case("blank-id", [], None, terminal=[item(key=" ")], reason="identity_changed"),
        case("tool-id", [delta(LIST, "private-call")], None, reason="identity_changed"),
        case("terminal-tool", FINAL, terminal=[TOOL, item()]),
        case("terminal-direct", FINAL, None, terminal=[DIRECT], reason="unapproved_effect"),
        case(
            "terminal-extra",
            FINAL,
            None,
            terminal=[TOOL, dict(TOOL, id="extra")],
            reason="unapproved_effect",
        ),
        case(
            "terminal-args",
            FINAL,
            None,
            terminal=[dict(TOOL, arguments={"observe": "force"})],
            reason="unapproved_effect",
        ),
        case(
            "terminal-failed",
            FINAL,
            None,
            terminal=[dict(TOOL, success=False)],
            reason="unapproved_effect",
        ),
    ],
)
def test_messages(tmp_path, server, inventory, script, strategy, answer, reason, counts, live):
    root = tmp_path.resolve()
    scenario = "messages=" + json.dumps(script)
    env = dict(process.environment(root, "product"), SCENARIO=scenario)
    response = {}

    class Observed(LocalCodex):
        async def turn(self, prompt):
            response.update(await super().turn(prompt))
            return response

    async def check():
        agent = Observed(root)
        case = lab_worker.cases["H02-AUTO"]
        tools, receipt = inventory
        client = AsyncMock()
        client.call_tool.return_value = receipt
        async with lab_transport(server) if live else nullcontext(Bridge(client, tools)) as bridge:
            try:
                await agent.diagnose()
                bridge.restrict(case)
                await agent.open(bridge, "fixture", None, {})
                other = any(data.get("turnId") == "elsewhere" for _, data in script["after"])
                if other:
                    agent.client.register_turn_notifications("elsewhere")
                result = await lab_worker._turn(agent, bridge, case, "fixture")
                if other:
                    for method, _ in comment():
                        msg = await asyncio.to_thread(
                            agent.client.next_turn_notification, "elsewhere"
                        )
                        assert msg.method == method
                    agent.client.unregister_turn_notifications("elsewhere")
                assert result["reason"] == reason
                if script["read"]:
                    assert [e["op"] for e in bridge.events if e["kind"] == "result"] == [
                        "inventory.auto"
                    ]
                if reason == "identity_changed":
                    assert result["verdict"] == "FAIL" and not response
                    return
                assert result["tokens"] == 12
                if reason == "unapproved_effect":
                    assert result["verdict"] == "FAIL" and not response
                    return
                assert response["answer"] == answer
                diag = response["composition_diagnostic"]
                assert result["composition_diagnostic"] == diag
                assert diag["strategy"] == strategy
                if counts:
                    assert diag == dict(
                        strategy=strategy,
                        text_items=counts[0],
                        intermediate_items=counts[1],
                        final_items=counts[2],
                    )
            finally:
                await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(check(), 30))
