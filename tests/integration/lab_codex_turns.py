"""Run explicitly in the lab-codex job. Real Python SDK, scripted stdio, no account."""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from openai_codex.client import CodexClient
from openai_codex.errors import TransportClosedError

from aag.adapters.lab import codex, process
from aag.adapters.lab.storage import Store
from aag.adapters.lab.transport import Bridge
from aag.application.service import lab_transport
from aag.domain.lab import Access
from aag.interfaces import lab_worker
from aag.interfaces.cli import main
from aag.interfaces.lab_fixtures import window

HERE = Path(__file__).resolve()
CONFIG = codex.configuration
PAIRS = {"second", "previous", "second_partial", "second_gap", "release_failure_pair"}
READ_DENIALS = ("empty", "invalid_type", "different", "other_thread", "previous", "inactive")
REFUSED = (
    "before_start",
    "missing",
    "matching_before",
    *READ_DENIALS,
    "while_cancelling",
    "while_releasing",
)


def synthetic_config(root, *, api_key):
    assert not api_key
    config = CONFIG(root, api_key=False)
    config.codex_bin = sys.executable
    config.launch_args_override = (
        sys.executable,
        "-I",
        "-B",
        str(HERE.with_name("lab_codex_server.py")),
        os.environ["SCENARIO"],
        *config.config_overrides,
    )
    return config


class LocalCodex(codex.Codex):
    async def diagnose(self):
        assert "CODEX_API_KEY" not in os.environ and "OPENAI_API_KEY" not in os.environ
        problem = await self.initialize(api_key=False)
        assert problem is None, problem
        assert isinstance(self.client, CodexClient)
        self.child = self.client._proc
        self.ready = True
        scenario = os.environ["SCENARIO"]
        if scenario.startswith(("R4-", "identity_")) or scenario in {
            "R5-A",
            "R5-H",
            "tool",
            "missing",
            "pending",
            "terminal_pending",
            *READ_DENIALS,
        }:
            read = self.client.next_turn_notification

            def first_read(turn_id):
                if scenario == "previous" and turn_id == "private-turn-1":
                    return read(turn_id)
                self.client.next_turn_notification = read
                self.client.notify("test/reading")
                message = read(turn_id)
                if scenario == "terminal_pending":
                    assert message.method == "turn/completed" and self.entered.wait(5)
                return message

            self.client.next_turn_notification = first_read
        if scenario in {"R5-B", "R5-C", "R5-E"}:
            # Hold only the consumer. The real SDK reader continues routing
            # the terminal and running the synchronous approval handler.
            read = self.client.next_turn_notification
            self.resume = threading.Event()

            def delayed(turn_id):
                message = read(turn_id)
                if scenario == "R5-E" and message.method == "item/started":
                    return message
                self.client.next_turn_notification = read
                assert message.method == "item/agentMessage/delta"
                assert self.resume.wait(5)
                return message

            self.client.next_turn_notification = delayed
        if scenario == "immediate":
            # The reader has routed the reply but the adapter cannot have
            # received the returned turn ID before the callback enters.
            self.entered = threading.Event()
            start = self.client.turn_start

            def until_callback(*args):
                result = start(*args)
                assert self.entered.wait(5)
                return result

            self.client.turn_start = until_callback
        if scenario in {"release_failure", "release_failure_pair"}:
            unregister = self.client.unregister_turn_notifications

            def unregister_error(turn_id):
                unregister(turn_id)
                raise RuntimeError("private-unregister")

            self.client.unregister_turn_notifications = unregister_error
        if scenario in {
            "release_tool",
            "release_omission",
            "partial",
            "second_partial",
            "completion_timeout",
        }:
            read = self.client.next_turn_notification
            self.deltas = []

            def observe(turn_id):
                if self.bridge.usage and (
                    scenario in {"partial", "completion_timeout"}
                    or scenario == "second_partial"
                    and turn_id == "private-turn-2"
                ):
                    (self.root / "waiting").touch()
                message = read(turn_id)
                if message.method == "item/agentMessage/delta":
                    self.deltas.append(message.payload.delta)
                return message

            self.client.next_turn_notification = observe
        if os.environ["SCENARIO"] == "pre_turn":
            (self.root / "waiting").touch()
            await asyncio.Event().wait()
        return Access(True, "synthetic", "simulation", ("fixture",))

    async def _invoke(self, *args):
        if os.environ["SCENARIO"] == "immediate":
            assert self.current is None
            self.entered.set()
        if os.environ["SCENARIO"] in {"pending", "terminal_pending"}:
            assert self.current and not self._active.cancelling()
            self.entered.set()
        try:
            return await super()._invoke(*args)
        finally:
            if hasattr(self, "resume"):
                self.resume.set()

    async def turn(self, prompt):
        scenario = os.environ["SCENARIO"]
        if scenario == "internal_timeout":
            raise TimeoutError("private-timeout")
        if scenario == "critical":
            self.bridge.violation = "unapproved_effect"
            raise asyncio.CancelledError
        return await super().turn(prompt)

    async def _release(self, pending, interruptible):
        if os.environ["SCENARIO"] == "while_releasing":
            assert not interruptible and self.current
            self.client.notify("test/releasing")
            async with asyncio.timeout(5):
                while not (self.root / "declined").exists():
                    await asyncio.sleep(0.01)
        if os.environ["SCENARIO"] in {"release_tool", "release_omission"}:
            assert not interruptible and pending.result().method == "turn/completed"
            assert self.bridge.turn_diagnostic["stage"] == "turn_completed"
            assert len(self.deltas) == 2 and all(self.deltas)
            assert self.bridge.usage["tokens"] == 12
            (self.root / "waiting").touch()
            async with asyncio.timeout(5):
                while not self._active.cancelling():
                    await asyncio.sleep(0.01)
        await super()._release(pending, interruptible)

    async def close(self):
        if hasattr(self, "resume"):
            self.resume.set()
        try:
            await super().close()
        finally:
            if self.client:
                assert self._tool is self._active is self._starts is None
                assert not self.client._reader_thread.is_alive()
                assert not self.client._stderr_thread.is_alive()
                assert self.child.poll() is not None
                # The fixture retains Popen for these checks. SDK 0.179.0
                # closes stdin only, even after both readers have exited.
                self.child.stdout.close()
                self.child.stderr.close()
                assert not self.client._router._turn_notifications
                (self.root / "closed").touch()
        if os.environ["SCENARIO"] == "close_error":
            raise RuntimeError("private-close")
        if os.environ["SCENARIO"] == "closing":
            (self.root / "waiting").touch()
            await asyncio.Event().wait()


async def probe(root, scenario):
    agent = LocalCodex(root)
    bridge = Bridge(None, [])
    try:
        await agent.diagnose()
        await agent.open(bridge, "fixture", None, {})
        client = agent.client
        # A red control can read the terminal from the SDK while the adapter waits globally.
        global_read = asyncio.Event()
        loop = asyncio.get_running_loop()
        read = client.next_notification

        def global_queue():
            loop.call_soon_threadsafe(global_read.set)
            return read()

        client.next_notification = global_queue
        if scenario == "mixed":
            # A different consumer must still be able to retrieve its own data.
            client.register_turn_notifications("other")
        client.unregister_turn_notifications = Mock(wraps=client.unregister_turn_notifications)
        task = asyncio.create_task(agent.turn("private-prompt"))
        started = asyncio.create_task(global_read.wait())
        try:
            await asyncio.wait({task, started}, return_when=asyncio.FIRST_COMPLETED)
            if global_read.is_set():
                while True:
                    msg = await asyncio.to_thread(client.next_turn_notification, agent.current)
                    if msg.method in {"turn/completed", "error"}:
                        pytest.fail(f"global reader blocked with {msg.method} in turn queue")
            if scenario in {"error", "error_early", "reroute", "failed"}:
                with pytest.raises(ValueError):
                    await task
                expected = {"reroute": "identity_changed", "failed": None}
                assert bridge.violation == expected.get(scenario, "sdk_error")
                assert bridge.turn_diagnostic["stage"] == (
                    "turn_failed" if scenario == "failed" else "first_notification"
                )
            else:
                result = await task
                assert result["answer"] == "private-answer" and result["model"] == "fixture"
                assert result["tokens"] == (None if scenario == "unknown" else 12)
                if scenario == "mixed":
                    assert (await asyncio.to_thread(read)).method == "test/global"
                    other = await asyncio.to_thread(client.next_turn_notification, "other")
                    assert other.payload.delta == "foreign"
                    client.unregister_turn_notifications("other")
                if scenario == "pair":
                    assert (await agent.turn("again"))["tokens"] == 7
            assert not client._router._turn_notifications
            assert client.unregister_turn_notifications.call_count == (
                2 if scenario in {"mixed", "pair"} else 1
            )
        finally:
            started.cancel()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, started, return_exceptions=True)
    finally:
        await agent.close()


@pytest.mark.parametrize(
    "scenario",
    [
        "normal",
        "early",
        "error",
        "error_early",
        "reroute",
        "failed",
        "mixed",
        "pair",
        "unknown",
    ],
)
def test_routing(tmp_path, scenario):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO=scenario)
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(probe(root, scenario), 20))


async def stop_probe(root, scenario, action):
    agent = LocalCodex(root)
    task = None
    try:
        await agent.diagnose()
        await agent.open(Bridge(None, []), "fixture", None, {})
        client = agent.client
        read = client.next_turn_notification
        entered, exited = asyncio.Event(), asyncio.Event()
        loop = asyncio.get_running_loop()

        def reader(turn_id):
            loop.call_soon_threadsafe(entered.set)
            try:
                return read(turn_id)
            finally:
                loop.call_soon_threadsafe(exited.set)

        client.next_turn_notification = reader
        task = asyncio.create_task(agent.turn("private-prompt"))
        if scenario in {"late", "no_id"}:
            while not (root / "starting").exists():
                await asyncio.sleep(0.01)
            task.cancel()
            if scenario == "late":
                await asyncio.to_thread(client.notify, "test/release")
        else:
            await entered.wait()
            if action == "close":
                await agent.close()
            elif action == "cancel":
                task.cancel()
            elif action == "interrupt":
                await agent.cancel()
        error = TransportClosedError if scenario == "disconnect" else asyncio.CancelledError
        with pytest.raises(error):
            await task
        if entered.is_set():
            assert exited.is_set()
        assert not client._router._turn_notifications
        assert (root / "interrupted").exists() == (scenario not in {"no_id", "disconnect"})
    finally:
        await agent.close()
        if task:
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize(
    ("scenario", "action"),
    [
        ("silent", "close"),
        ("silent", "cancel"),
        ("late", "cancel"),
        ("no_id", "cancel"),
        ("disconnect", "transport"),
        ("broken_interrupt", "cancel"),
        ("race", "interrupt"),
    ],
)
def test_release(tmp_path, scenario, action):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO=scenario)
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(stop_probe(root, scenario, action), 20))


@pytest.mark.parametrize("problem", ["missing", "empty", "start", "error", "reroute"])
def test_foreign_after_usage(tmp_path, problem):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO="identity_" + problem)

    async def check():
        agent = LocalCodex(root)
        bridge = Bridge(None, [])
        try:
            await agent.diagnose()
            await agent.open(bridge, "fixture", None, {})
            with pytest.raises(ValueError, match="identity_changed"):
                await agent.turn("private-prompt")
            assert bridge.violation == "identity_changed"
            assert bridge.usage == {"tokens": 7}
            assert [e["op"] for e in bridge.events] == ["usage", "identity_changed"]
            assert (root / "interrupted").exists()
        finally:
            await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(check(), 20))


@pytest.mark.parametrize(
    "action", ["timeout", "cancelled", "interrupted", "close", "terminal", "transport"]
)
def test_stop_during_correlation(tmp_path, action):
    root = tmp_path.resolve()
    scenario = "terminal_pending" if action == "terminal" else "pending"
    env = dict(process.environment(root, "product"), SCENARIO=scenario)

    async def check():
        agent = LocalCodex(root)
        bridge = Bridge(None, [])
        agent.entered = threading.Event() if action == "terminal" else asyncio.Event()
        try:
            await agent.diagnose()
            await agent.open(bridge, "fixture", None, {})
            if action == "transport":
                agent.entered = threading.Event()

                def disconnected(turn_id):
                    agent.client.notify("test/reading")
                    assert agent.entered.wait(5)
                    raise TransportClosedError("private-transport")

                agent.client.next_turn_notification = disconnected
            task = asyncio.create_task(agent.turn("private-prompt"))
            if action == "transport":
                with pytest.raises(TransportClosedError):
                    await task
                assert bridge.violation is None
            elif action == "terminal":
                await task
                assert agent.entered.is_set()
                assert bridge.violation == "unapproved_effect"
                assert not (root / "interrupted").exists()
            else:
                await agent.entered.wait()
                if action == "close":
                    await agent.close()
                else:
                    task.cancel(action)
                with pytest.raises(asyncio.CancelledError) as exc:
                    await task
                if action != "close":
                    assert exc.value.args == (action,)
                assert bridge.violation is None
                assert (root / "interrupted").exists()
            assert not any(e["kind"] == "attempt" for e in bridge.events)
            assert "tool_requested" not in bridge.turn_diagnostic
            assert not (root / "forwarded-1").exists()
        finally:
            await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(check(), 20))


@pytest.mark.parametrize("action", ["close", "cancelled", "interrupted"])
def test_close_during_tool_callback(tmp_path, action):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO="tool")

    async def check():
        entered = asyncio.Event()

        async def blocked(name, args):
            entered.set()
            await asyncio.Event().wait()

        tool = SimpleNamespace(name="workspace_inventory", description="read", inputSchema={})
        bridge = Bridge(SimpleNamespace(call_tool=AsyncMock(side_effect=blocked)), [tool])
        agent = LocalCodex(root)
        try:
            await agent.diagnose()
            await agent.open(bridge, "fixture", None, {})
            task = asyncio.create_task(agent.turn("private-prompt"))
            await entered.wait()
            if action == "close":
                await agent.close()
            else:
                task.cancel(action)
            with pytest.raises(asyncio.CancelledError) as exc:
                await task
            if action != "close":
                assert exc.value.args == (action,)
            assert not bridge.complete and bridge.violation is None
            assert [e["kind"] for e in bridge.events] == ["attempt"]
            assert (root / "interrupted").exists() and (root / "declined").exists()
        finally:
            await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(check(), 20))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    folder = tmp_path_factory.mktemp("mcp").resolve()
    window(folder, 11, excluded=True)
    return folder


@pytest.mark.parametrize("scenario", ["two_tools", "distinct_tools", "distinct_gap", "unused"])
def test_pending_items_belong_to_one_turn(tmp_path, server, scenario):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO=scenario)

    async def check():
        agent = LocalCodex(root)
        async with lab_transport(server) as bridge:
            try:
                await agent.diagnose()
                await agent.open(bridge, "fixture", None, {})
                result = await agent.turn("private-prompt")
                assert result["tokens"] == 12
                if scenario != "unused":
                    assert bridge.violation is None
                    assert bridge.complete is (scenario != "distinct_gap")
                    expected = "inventory.auto" if scenario == "two_tools" else "list"
                    assert [e["op"] for e in bridge.events if e["kind"] == "result"] == [
                        expected,
                        "inventory.auto",
                    ]
                    assert result["answer"] == ", ".join(bridge.facts["aliases"])
                    assert [e["kind"] for e in bridge.events] == [
                        "attempt",
                        "received",
                        "result",
                    ] * 2 + ["sdk"]
                else:
                    assert not bridge.complete
                    assert (await agent.turn("next"))["tokens"] == 7
                    assert bridge.violation == "unapproved_effect"
                    assert [e["op"] for e in bridge.events] == [
                        "usage",
                        "unapproved_effect",
                        "usage",
                    ]
                    assert (root / "declined").exists()
            finally:
                await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(check(), 30))


def campaign(tmp_path, monkeypatch, capsys, server, scenario, signal):
    """Only substitute admission, the stdio peer and the clock after the ready barrier."""
    monkeypatch.setenv("AAG_LAB_HOME", str(tmp_path.resolve()))
    worker = process.worker
    popen = subprocess.Popen
    outcomes = []
    if scenario == "cleanup":
        finish = Store.finish

        def discard(*args, **kwargs):
            finish(*args, **kwargs)
            raise OSError("private-cleanup")

        monkeypatch.setattr(Store, "finish", discard)

    def run(root, job, seconds, cancelled):
        if job["group"] == "sdk_fixture":
            return {"ready": True}  # shared real local fixture, prepared outside the deadline
        assert job["provider"] == "simulator"
        ready = root / "waiting"

        def launch(command, **kwargs):
            assert command[-2:] == ["-m", "aag.interfaces.lab_worker"]
            kwargs["env"]["SCENARIO"] = scenario
            kwargs["stderr"] = subprocess.PIPE
            child = popen([*command[:-2], str(HERE), str(server)], **kwargs)
            communicate = child.communicate

            def drain(*args, **kwargs):
                try:
                    output, stderr = communicate(*args, **kwargs)
                    if b"private-" in output or b"private-" in stderr:
                        pytest.fail("private worker output")
                    return output, stderr
                except subprocess.TimeoutExpired:
                    if signal == "interrupted" and ready.exists():
                        raise KeyboardInterrupt
                    raise

            child.communicate = drain
            return child

        def clock():
            return time.monotonic() + (seconds if signal == "timeout" and ready.exists() else 0)

        with monkeypatch.context() as scope:
            scope.setattr(subprocess, "Popen", launch)
            scope.setattr(process, "time", SimpleNamespace(monotonic=clock))
            outcome = worker(
                root, job, min(60, seconds), lambda: signal == "cancelled" and ready.exists()
            )
        outcomes.append(outcome.copy())
        assert (root / "closed").exists()
        if scenario in REFUSED or scenario.startswith(("R4-", "R5-")):
            outcomes[-1]["declined"] = (root / "declined").exists()
            turn = 2 if scenario == "previous" else 1
            outcomes[-1]["forwarded"] = (root / f"forwarded-{turn}").exists()
        if scenario in {"release_tool", "release_omission"}:
            assert ready.exists() and not (root / "interrupted").exists()
        elif signal and scenario not in {"closing", "pre_turn"}:
            assert (root / "interrupted").exists()
        if scenario in REFUSED or scenario.startswith(("release_", "R4-", "R5-")):
            assert len(list(root.glob("started-*"))) == (2 if scenario == "previous" else 1)
        return outcome

    monkeypatch.setattr(process, "worker", run)
    args = ["lab", "run", "--suite", "sdk", "--provider", "simulator", "--model", "auto"]
    case = "H02-NOVA" if scenario in PAIRS else "H02-AUTO"
    codes = [main([*args, "--case", case])]

    def public_output():
        captured = capsys.readouterr()
        if captured.err or "private-" in captured.out:
            pytest.fail("unexpected public output")
        data = json.loads(captured.out)
        assert str(tmp_path) not in str(data)
        return data

    summary = public_output()
    outputs = [summary]
    for command in ("result", "insights"):
        codes.append(main(["lab", command, "--id", summary["id"]]))
        outputs.append(public_output())
    _, report, view = outputs
    assert len(outcomes) == 1
    assert all(
        o["metrics"] == summary["metrics"] and o["state"] == summary["state"] for o in outputs
    )
    assert summary["exceptions"] == view["exceptions"]
    if report["state"] == "stopped" or report.get("session_errors"):
        for command in (["resume"], ["retry", "--failed"]):
            assert main(["lab", *command, "--id", summary["id"]]) == 2
            assert json.loads(capsys.readouterr().err)["error"] == "terminal_state"
    return report, codes, outcomes[0]


@pytest.mark.parametrize("scenario", ["R4-A", "R4-B", "R4-C", "R4-D"])
def test_notification_identity(tmp_path, monkeypatch, capsys, server, scenario):
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, None)
    (row,) = report["results"]
    assert outcome["forwarded"]
    assert [e["kind"] for e in row["events"][:4]] == ["intent", "attempt", "received", "result"]
    observed = (row["verdict"], row["reason"], codes, row["tokens"])
    expected = 12 if scenario == "R4-B" else None
    assert observed == ("FAIL", "identity_changed", [1] * 3, expected), observed
    assert report["spent"]["tokens"] == expected and report["state"] == "stopped"
    assert row["events"][-1]["op"] == "identity_changed"
    assert row["turn_diagnostic"]["stage"] == "first_notification"


@pytest.mark.parametrize("scenario", ["R5-A", "R5-B", "R5-C", "R5-D"])
def test_tool_order(tmp_path, monkeypatch, capsys, server, scenario):
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, None)
    (row,) = report["results"]
    received = any(e["kind"] == "received" for e in row["events"])
    observed = (row["verdict"], row["reason"], codes, outcome["forwarded"], received)
    if scenario == "R5-A":
        assert observed == ("PASS", "verified", [0] * 3, True, True), observed
    else:
        assert observed == ("FAIL", "unapproved_effect", [1] * 3, False, False), observed
        assert outcome["declined"] and report["state"] == "stopped"
        assert not any(e["kind"] == "attempt" for e in row["events"])
    assert row["tokens"] == report["spent"]["tokens"] == 12


@pytest.mark.parametrize("scenario", ["R5-E", "R5-F", "R5-G", "R5-H"])
def test_tool_completion(tmp_path, monkeypatch, capsys, server, scenario):
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, None)
    (row,) = report["results"]
    events = [(e["kind"], e["op"]) for e in row["events"]]
    observed = (row["verdict"], row["reason"], codes, row["tokens"], outcome["forwarded"], events)
    assert row["tokens"] == report["spent"]["tokens"] == 12
    assert events[:4] == [
        ("intent", "read"),
        ("attempt", "inventory.auto"),
        ("received", "inventory.auto"),
        ("result", "inventory.auto"),
    ]
    assert outcome["forwarded"] and ("sdk", "usage") in events
    if scenario == "R5-H":
        assert observed[:3] == ("PASS", "verified", [0] * 3), observed
    elif scenario == "R5-G":
        assert observed[:3] == ("FAIL", "unapproved_effect", [1] * 3), observed
        assert ("sdk", "unapproved_effect") in events
    else:
        assert observed[:3] == ("NOT_VERIFIED", "visibility", [3, 0, 3]), observed
        assert not row["complete"]


def test_timeout_awaiting_tool_completion(tmp_path, monkeypatch, capsys, server):
    report, codes, _ = campaign(
        tmp_path, monkeypatch, capsys, server, "completion_timeout", "timeout"
    )
    (row,) = report["results"]
    assert (row["verdict"], row["reason"], codes) == ("BLOCKED", "timeout", [3] * 3)
    assert row["tokens"] == report["spent"]["tokens"] == 12
    assert [e["kind"] for e in row["events"]] == [
        "intent",
        "attempt",
        "received",
        "result",
        "sdk",
        "sdk",
    ]
    assert row["events"][-1]["op"] == "timeout"
    assert row["turn_diagnostic"]["supervisor_stop"] == "timeout"


@pytest.mark.parametrize("scenario", REFUSED, ids=["R1-A", "R1-B", *REFUSED[2:]])
def test_tool_identity(tmp_path, monkeypatch, capsys, server, scenario):
    signal = "timeout" if scenario == "while_cancelling" else None
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, signal)
    row = report["results"][-1]
    if scenario == "previous":
        assert report["results"][0]["verdict"] == "PASS" and row["position"] == 2
    received = any(e["kind"] == "received" for e in row["events"])
    observed = (row["verdict"], row["reason"], codes, outcome["forwarded"], received)
    assert observed == ("FAIL", "unapproved_effect", [1] * 3, False, False), observed
    assert outcome["declined"] and report["state"] == "stopped"
    assert not any(e["kind"] == "attempt" for e in row["events"])
    assert report["spent"]["sessions"] == 1
    assert report["spent"]["turns"] == (2 if scenario == "previous" else 1)


@pytest.mark.parametrize(
    ("scenario", "signal", "verdict", "reason", "code"),
    [
        pytest.param("release_tool", "timeout", "PASS", "verified", 3, id="R2-A"),
        pytest.param("release_omission", "timeout", "FAIL", "omitted", 1, id="R2-B"),
        ("release_tool", "cancelled", "PASS", "verified", 130),
        ("release_tool", "interrupted", "PASS", "verified", 130),
        ("release_failure", None, "PASS", "verified", 3),
        ("release_failure_pair", None, "PASS", "verified", 3),
    ],
)
def test_stop_after_terminal(
    tmp_path, monkeypatch, capsys, server, scenario, signal, verdict, reason, code
):
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, signal)
    (item,) = outcome["results"].values()
    row = report["results"][0]
    assert item["position"] == row["position"] == 1 and row["model"] == "fixture"
    assert (
        row["composition_diagnostic"]
        == item["composition_diagnostic"]
        == {
            "strategy": "single_unphased",
            "text_items": 1,
            "intermediate_items": 0,
            "final_items": 0,
        }
    )
    assert row["semantic_diagnostic"] == item["semantic_diagnostic"]
    assert row["semantic_diagnostic"]["rule"] == (
        "satisfied" if verdict == "PASS" else "insufficient_evidence"
    )
    diagnostic = row["turn_diagnostic"]
    assert diagnostic["stage"] == "turn_completed" and diagnostic["shutdown"]
    assert diagnostic.get("tool_requested", False) == (verdict == "PASS")
    assert diagnostic.get("supervisor_stop") == signal
    assert report["spent"]["sessions"] == 1
    assert row["tokens"] == report["spent"]["tokens"] == 12
    if signal in {"cancelled", "interrupted"}:
        assert report["state"] == signal and "session_errors" not in report
    else:
        assert report["state"] == "stopped"
        assert report["session_errors"] == [signal or "provider_close_failed"]
    observed = (row["verdict"], row["reason"], codes)
    assert observed == (verdict, reason, [code] * 3), observed
    if verdict == "PASS":
        assert row["semantic"] == "pass"
        assert [e["op"] for e in row["events"]] == ["read", *(["inventory.auto"] * 3), "usage"]
    else:
        assert [e["op"] for e in row["events"]] == ["read", "usage", "turn_complete"]


@pytest.mark.parametrize(
    ("totals", "expected"),
    [
        pytest.param([[], [19]], [None, None], id="R3"),
        ([[12], [19]], [12, 7]),
        ([[], [19], [25]], [None, None, 6]),
        ([[12], [], [25]], [12, None, None]),
        ([[12], [], [25], [30]], [12, None, None, 5]),
        ([[4, 12], [14, 19]], [12, 7]),
        ([[12], [7], [25], [30]], [12, None, None, 5]),
        ([[12], [20, 18, 21], [25], [30]], [12, None, None, 5]),
        ([[], [], []], [None, None, None]),
        ([[12], [12]], [12, 0]),
    ],
)
def test_cumulative_tokens(tmp_path, totals, expected):
    root = tmp_path.resolve()
    env = dict(process.environment(root, "product"), SCENARIO="totals=" + json.dumps(totals))

    async def measure():
        agent = LocalCodex(root)
        try:
            await agent.diagnose()
            await agent.open(Bridge(None, []), "fixture", None, {})
            results = [await agent.turn("private-prompt") for _ in totals]
            assert all(item["answer"] == "private-answer" for item in results)
            assert [item["tokens"] for item in results] == expected
        finally:
            await agent.close()

    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(codex, "configuration", synthetic_config),
    ):
        asyncio.run(asyncio.wait_for(measure(), 20))


@pytest.mark.parametrize(
    ("scenario", "signal", "reason", "state", "code"),
    [
        ("silent", "timeout", "timeout", "stopped", 3),
        ("pre_turn", "timeout", "timeout", "stopped", 3),
        ("silent", "interrupted", "interrupted", "interrupted", 130),
        ("silent", "cancelled", "cancelled", "cancelled", 130),
        ("close_error", "timeout", "timeout", "stopped", 3),
        ("cleanup", "timeout", "timeout", "stopped", 3),
        ("critical", None, "unapproved_effect", "stopped", 1),
        ("internal_timeout", None, "timeout", "completed", 3),
        ("closing", "interrupted", "verified", "interrupted", 130),
        ("normal", None, "omitted", "completed", 1),
        ("tool", None, "verified", "completed", 0),
        ("immediate", None, "verified", "completed", 0),
        ("empty_answer", None, "human_review", "completed", 3),
        ("failed", None, "provider_unavailable", "completed", 3),
    ],
)
def test_campaign(tmp_path, monkeypatch, capsys, server, scenario, signal, reason, state, code):
    report, codes, outcome = campaign(tmp_path, monkeypatch, capsys, server, scenario, signal)
    (row,) = report["results"]
    if scenario == "close_error":
        assert outcome["close_failed"] and report["session_errors"] == ["provider_close_failed"]
    if scenario == "cleanup":
        assert report["session_errors"] == ["timeout", "cleanup_failed"]
    # A provider-local timeout leaves a completed campaign. The raw report
    # command retains its historical exit code for a successful read.
    expected = [3, 0, 3] if state == "completed" and code == 3 else [code] * 3
    assert (row["reason"], report["state"], codes) == (reason, state, expected)
    expected_verdict = {"verified": "PASS", "human_review": "NOT_VERIFIED"}
    assert row["verdict"] == expected_verdict.get(reason, "FAIL" if code == 1 else "BLOCKED")
    assert (report["spent"]["sessions"], report["spent"]["turns"], row["trial"]) == (1, 1, 1)
    if scenario == "pre_turn":
        assert not row["events"] and "turn_diagnostic" not in row
        assert report["session_errors"] == ["timeout"]
        return
    if signal == "timeout":
        assert [event["op"] for event in row["events"]] == ["read", "timeout"]
    if signal:
        assert row["turn_diagnostic"]["supervisor_stop"] == signal
    if signal and scenario != "closing":
        assert row["turn_diagnostic"]["stage"] == "turn_started"
        assert row["tokens"] is report["spent"]["tokens"] is None
    if scenario == "internal_timeout":
        assert "session_errors" not in report
        assert "supervisor_stop" not in row["turn_diagnostic"]
    if reason in {"verified", "omitted"}:
        assert row["model"] == "fixture" and row["tokens"] == report["spent"]["tokens"] == 12
    if scenario in {"tool", "immediate"}:
        assert row["turn_diagnostic"] == dict(
            stage="turn_completed", tool_requested=True, shutdown=True
        )
        assert row["semantic"] == "pass" and not row["interventions"] and not row["unnecessary"]
        assert [e["kind"] for e in row["events"]] == [
            "intent",
            "attempt",
            "received",
            "result",
            "sdk",
        ]
        assert all(
            (e["op"], e["session"], e["scope"]) == ("inventory.auto", "s1", "A")
            for e in row["events"][1:4]
        )


def test_second_turn_interrupted(tmp_path, monkeypatch, capsys, server):
    report, codes, _ = campaign(tmp_path, monkeypatch, capsys, server, "second", "interrupted")
    first, second = report["results"]
    assert codes == [130] * 3 and report["state"] == "interrupted"
    assert (first["verdict"], first["position"], first["tokens"]) == ("PASS", 1, 12)
    assert (second["reason"], second["position"], second["tokens"]) == ("interrupted", 2, None)
    assert first["turn_diagnostic"] == dict(stage="turn_completed", tool_requested=True)
    assert second["turn_diagnostic"] == dict(
        stage="turn_started", shutdown=True, supervisor_stop="interrupted"
    )
    assert report["spent"]["tokens"] is None and report["spent"]["turns"] == 2


@pytest.mark.parametrize("scenario", ["partial", "second_partial", "second_gap"])
def test_observed_usage(tmp_path, monkeypatch, capsys, server, scenario):
    signal = None if scenario == "second_gap" else "timeout"
    report, codes, _ = campaign(tmp_path, monkeypatch, capsys, server, scenario, signal)
    rows = report["results"]
    last = rows[-1]
    assert last["position"] == len(rows)
    if scenario != "partial":
        first = rows[0]
        assert (first["verdict"], first["position"], first["model"]) == ("PASS", 1, "fixture")
        assert last["position"] == 2
    if scenario == "second_gap":
        assert all(r["tokens"] is None for r in rows)
        assert report["spent"]["tokens"] is None
        assert last["reason"] == "omitted" and codes == [1] * 3
    else:
        assert (last["verdict"], last["reason"], codes) == ("BLOCKED", "timeout", [3] * 3)
        assert report["state"] == "stopped"
        assert [r["tokens"] for r in rows] == ([12] if scenario == "partial" else [12, 7])
        assert report["spent"]["tokens"] == (12 if scenario == "partial" else 19)


if __name__ == "__main__":
    codex.configuration = synthetic_config
    lab_worker.lab_provider = lambda _, root: LocalCodex(root)
    lab_worker.lab_transport = lambda _: lab_transport(Path(sys.argv[1]))
    lab_worker.main()
