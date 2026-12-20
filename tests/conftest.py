"""Shared SDK doubles for the Lab adapter and campaign tests."""

import json
import os
import sys
import tomllib
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest


@pytest.fixture
def codex_server(monkeypatch):
    """Install the in-memory app-server contract for one disposable profile at a time."""
    return partial(_codex_server, monkeypatch)


def _codex_server(monkeypatch, root, closed_transport=ConnectionError):
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    client = Mock()
    client.account_login_start.return_value = NS(root=NS(type="apiKey"))
    client.account_read.return_value = NS(account=NS(root=NS(type="chatgpt", email="fixture")))
    client.model_list.return_value = NS(data=[NS(model="from-catalog", hidden=False)])
    client.thread_start.return_value = NS(
        thread=NS(id="thread"),
        model="from-catalog",
        model_provider="openai",
        instruction_sources=[],
    )
    client.turn_start.return_value = NS(turn=NS(id="turn", status=NS(value="inProgress")))
    client.next_turn_notification.return_value = NS(
        method="turn/completed",
        payload=NS(thread_id="thread", turn=NS(id="turn", status=NS(value="completed"))),
    )
    constructor = Mock(return_value=client)
    entry = NS(cwd=str(root), skills=[], errors=[])
    state = NS(
        client=client,
        constructor=constructor,
        entry=entry,
        data=[entry],
        override={},
        root=root,
    )
    state.request = dict(
        threadId="thread",
        turnId="turn",
        callId="call",
        namespace=None,
        tool="workspace_inventory",
        arguments={"observe": "auto"},
    )
    item = NS(
        type="dynamicToolCall",
        id="call",
        namespace=None,
        tool="workspace_inventory",
        arguments={"observe": "auto"},
        status=NS(value="inProgress"),
        success=None,
    )
    state.started = NS(
        method="item/started",
        payload=NS(thread_id="thread", turn_id="turn", item=NS(root=item), started_at_ms=1000),
    )
    completed = NS(
        **(vars(item) | dict(status=NS(value="completed"), success=True, content_items=None))
    )
    state.completed = NS(
        method="item/completed",
        payload=NS(
            thread_id="thread", turn_id="turn", item=NS(root=completed), completed_at_ms=1001
        ),
    )
    types = NS(ConfigReadResponse=object, SkillsListResponse=list, SkillsConfigWriteResponse=NS)
    state.writes = []

    def request(method, params, *, response_model):
        if method == "config/read":
            assert params == {"cwd": str(state.root)} and response_model is types.ConfigReadResponse
            options = constructor.call_args.args[0].config_overrides
            config = tomllib.loads("\n".join(options)) | state.override
            if state.writes:
                config["skills"]["config"] = [
                    {"path": path, "enabled": False} for path in state.writes
                ]
            return NS(config=NS(model_dump=lambda **kwargs: config))
        if method == "skills/config/write":
            assert response_model is types.SkillsConfigWriteResponse
            assert params == {"path": params["path"], "enabled": False}
            state.writes.append(params["path"])
            rules = "".join(
                f"[[skills.config]]\npath = {json.dumps(path)}\nenabled = false\n"
                for path in state.writes
            )
            (Path(os.environ["CODEX_HOME"]) / "config.toml").write_text(rules)
            return NS(effective_enabled=False)
        assert method == "skills/list" and response_model is types.SkillsListResponse
        assert params == {"cwds": [str(state.root)], "forceReload": True}
        if state.writes:
            skills = [
                NS(**(vars(s) | {"enabled": False})) if s.path.root in state.writes else s
                for s in entry.skills
            ]
            return NS(data=[NS(**(vars(entry) | {"skills": skills}))])
        return NS(data=state.data)

    client.request.side_effect = request
    monkeypatch.setitem(sys.modules, "openai_codex", NS(CodexConfig=NS))
    monkeypatch.setitem(sys.modules, "openai_codex.client", NS(CodexClient=constructor))
    monkeypatch.setitem(sys.modules, "openai_codex.generated.v2_all", types)
    monkeypatch.setitem(
        sys.modules, "openai_codex.errors", NS(TransportClosedError=closed_transport)
    )
    return state
