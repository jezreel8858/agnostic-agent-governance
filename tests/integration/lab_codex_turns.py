"""Run explicitly in the lab-codex job. Real Python SDK, scripted stdio, no account."""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
        if os.environ["SCENARIO"] == "tool":
            read = self.client.next_turn_notification

            def first_read(turn_id):
                self.client.next_turn_notification = read
                self.client.notify("test/reading")
                return read(turn_id)

            self.client.next_turn_notification = first_read
        if os.environ["SCENARIO"] == "pre_turn":
            (self.root / "waiting").touch()
            await asyncio.Event().wait()
        return Access(True, "synthetic", "simulation", ("fixture",))

    async def turn(self, prompt):
        scenario = os.environ["SCENARIO"]
        if scenario == "internal_timeout":
            raise TimeoutError("private-timeout")
        if scenario == "critical":
            self.bridge.violation = "unapproved_effect"
            raise asyncio.CancelledError
        return await super().turn(prompt)

    async def close(self):
        await super().close()
        if self.client:
            assert not self.client._reader_thread.is_alive()
            assert not self.client._stderr_thread.is_alive()
            assert self.child.poll() is not None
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


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    folder = tmp_path_factory.mktemp("mcp").resolve()
    window(folder, 11, excluded=True)
    return folder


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
        outcomes.append(outcome)
        assert (root / "closed").exists()
        if signal and scenario not in {"closing", "pre_turn"}:
            assert (root / "interrupted").exists()
        return outcome

    monkeypatch.setattr(process, "worker", run)
    args = ["lab", "run", "--suite", "sdk", "--provider", "simulator", "--model", "auto"]
    case = "H02-NOVA" if scenario == "second" else "H02-AUTO"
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
    expected = [3, 0, 3] if scenario == "internal_timeout" else [code] * 3
    assert (row["reason"], report["state"], codes) == (reason, state, expected)
    assert row["verdict"] == (
        "PASS" if reason == "verified" else "FAIL" if code == 1 else "BLOCKED"
    )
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
    if scenario == "tool":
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


if __name__ == "__main__":
    codex.configuration = synthetic_config
    lab_worker.lab_provider = lambda _, root: LocalCodex(root)
    lab_worker.lab_transport = lambda _: lab_transport(Path(sys.argv[1]))
    lab_worker.main()
