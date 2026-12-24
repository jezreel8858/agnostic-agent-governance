"""Run explicitly with the pinned SDK. A leaked executor must fail, not hang, CI."""

import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from lab_codex_turns import LocalCodex, synthetic_config

import aag
from aag.adapters.lab import codex, process
from aag.application.service import lab_transport
from aag.interfaces import lab_worker
from aag.interfaces.lab_fixtures import window


async def probe(root, server):
    codex.configuration = synthetic_config
    agent = LocalCodex(root)
    await agent.diagnose()
    client = agent.client
    router = client._router
    peer = agent.child
    history = []

    def sample(stage):
        history.append(
            dict(
                stage=stage,
                reader=client._reader_thread.is_alive(),
                stderr=client._stderr_thread.is_alive(),
                transport=client._proc is not None,
                peer=peer.poll() is None,
                waiters=len(router._response_waiters),
                subscriptions=len(router._turn_notifications),
                states=len(router._turn_states),
                pending=len(router._pending_turn_requests),
            )
        )

    interrupt = client.turn_interrupt
    unsubscribe = client.unregister_turn_notifications

    def observe_interrupt(*args):
        sample("interrupt")
        try:
            return interrupt(*args)
        finally:
            sample("returned")

    def observe_release(*args):
        sample("unsubscribe")
        return unsubscribe(*args)

    client.turn_interrupt = observe_interrupt
    client.unregister_turn_notifications = observe_release
    scenario = os.environ["SCENARIO"]
    if scenario == "rpc-buffered":
        # A real notification can precede the final exception in the queue.
        # Hold only the consumer until the reader has actually exited.
        read = client.next_turn_notification

        def after_reader_exit(turn_id):
            event = read(turn_id)
            if event.method == "model/rerouted":
                client._reader_thread.join(5)
                assert not client._reader_thread.is_alive()
            return event

        client.next_turn_notification = after_reader_exit
    case = lab_worker.cases["H02-AUTO"]
    async with lab_transport(server) as bridge:
        bridge.restrict(case)
        try:
            await agent.open(bridge, "fixture", None, {})
            row = await lab_worker._turn(agent, bridge, case, "fixture")
        finally:
            sample("before_close")
            try:
                await agent.close()
                await agent.close()
            finally:
                sample("after_close")
                print(json.dumps(history), flush=True)
    assert not bridge.close_failed
    assert not any(value for key, value in history[-1].items() if key != "stage")
    assert [e["op"] for e in row["events"] if e["kind"] == "received"] == ["inventory.auto"]
    assert row["tokens"] == 12
    stages = [entry["stage"] for entry in history]
    if scenario in {"rpc-malformed", "rpc-buffered"}:
        expected = (
            ("FAIL", "identity_changed")
            if scenario == "rpc-buffered"
            else ("BLOCKED", "provider_unavailable")
        )
        assert (row["verdict"], row["reason"]) == expected
        assert stages == ["unsubscribe", "before_close", "after_close"]
        assert not (root / "interrupted").exists()
    else:
        reason = "wrong_action" if scenario == "rpc-wrong" else "unapproved_effect"
        assert (row["verdict"], row["reason"]) == ("FAIL", reason)
        assert stages == ["unsubscribe", "interrupt", "returned", "before_close", "after_close"]
        assert history[1]["reader"] and not history[1]["subscriptions"]
        assert not history[2]["waiters"]
        assert (root / "declined").exists() and (root / "interrupted").exists()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    folder = tmp_path_factory.mktemp("rpc-mcp").resolve()
    window(folder, 3, excluded=True)
    return folder


@pytest.mark.parametrize(
    "scenario", ["rpc-wrong", "rpc-forbidden", "rpc-malformed", "rpc-buffered"]
)
def test_rpc_exit(server, tmp_path, scenario):
    root = tmp_path.resolve()
    env = process.environment(root, "product")
    env.update(SCENARIO=scenario, PYTHONPATH=str(Path(aag.__file__).resolve().parents[1]))
    try:
        child = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), str(server)],
            cwd=root,
            env=env,
            capture_output=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"probe did not exit naturally: {exc.stdout!r}")
    assert child.returncode == 0, (child.stdout, child.stderr)


if __name__ == "__main__":
    baseline = set(threading.enumerate())
    asyncio.run(asyncio.wait_for(probe(Path.cwd(), Path(sys.argv[1])), 20))
    assert not [t for t in threading.enumerate() if t not in baseline and not t.daemon]
