"""Private reviews use a separate bounded channel and a real terminal, never stdio pipes."""

import io
import json
import os
import socket
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from aag.adapters.lab import private, process, terminal
from aag.application.lab import DEFAULTS
from aag.domain.lab import METERS
from aag.domain.lab_review import rubric, valid_human

FACTS = dict(scope="A", op="list", outcome="empty", count=0, more=False, references=[])
PROMPT = ("H03", "Quais demandas?", "Dado transitório", FACTS, rubric("H03"))


@pytest.fixture
def console(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    tty = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(terminal, "sys", SimpleNamespace(stdin=tty, stderr=tty))
    state = SimpleNamespace(keys=[], screen=io.StringIO(), closed=False)

    def poll():
        if state.keys:
            value = state.keys.pop(0)
            if isinstance(value, BaseException):
                raise value
            return value

    @contextmanager
    def device():
        try:
            yield state.screen, poll
        finally:
            state.closed = True

    monkeypatch.setattr(terminal, "_console", device)
    return state


@pytest.mark.parametrize(
    "keys,status,decision,reason",
    [
        ("11", "completed", "correct", "matches"),
        ("21", "completed", "incorrect", "contradiction"),
        ("22", "completed", "incorrect", "incomplete"),
        ("31", "inconclusive", "inconclusive", "uncertain"),
        ("32", "inconclusive", "inconclusive", "insufficient"),
        ("4", "declined", None, None),
        ("?", "declined", None, None),
        ("19", "declined", None, None),
        ("1\x03", "cancelled", None, None),
        ([KeyboardInterrupt()], "cancelled", None, None),
        ([OSError("console detached")], "unavailable", None, None),
    ],
)
def test_blind_review_uses_only_categories(console, keys, status, decision, reason, capsys):
    console.keys = list(keys)
    result = terminal.review(*PROMPT)
    assert console.closed and valid_human(result)
    assert (result["status"], result["decision"], result["reason"]) == (status, decision, reason)
    screen = console.screen.getvalue()
    assert all(
        x in screen for x in ("H03", "Quais demandas?", "Dado transitório", "count", "pagination")
    )
    assert all(x not in screen for x in ("PASS", "FAIL", "NOT_VERIFIED"))
    assert "transitório" not in str(result)
    assert capsys.readouterr() == ("", "")


def test_noninteractive_never_displays_or_waits(console, monkeypatch):
    monkeypatch.setenv("CI", "true")
    assert terminal.review(*PROMPT)["status"] == "unavailable"
    monkeypatch.delenv("CI")
    terminal.sys.stderr = SimpleNamespace(isatty=lambda: False)
    assert terminal.review(*PROMPT)["status"] == "unavailable"
    assert not console.screen.getvalue()


def test_review_timeout_and_external_cancellation(console):
    assert terminal.review(*PROMPT, timeout=0.001)["status"] == "expired"
    assert console.closed
    console.closed = False
    stops = iter([False, True])
    assert terminal.review(*PROMPT, cancelled=lambda: next(stops))["status"] == "cancelled"
    assert console.closed


def test_terminal_data_inert_and_bounded(console):
    console.keys = list("11")
    raw = "\x1b]8;;https://example.invalid\x07\x1b[2J\r\n\x9b\u202e" + "x" * 20_000 + "hidden"
    result = terminal.review("H03", "?", raw, FACTS, rubric("H03"))
    assert result["status"] == "declined"
    shown = console.screen.getvalue()
    assert len(shown) < 6000
    assert not any(
        t in shown for t in ("\x1b", "\x07", "\r", "\u202e", "\x9b", "hidden", "https://")
    )


def test_partial_evidence_only_supports_abstention(console):
    console.keys = list("32")
    result = terminal.review(*PROMPT, truncated=True)
    assert result["status"] == "inconclusive" and result["reason"] == "insufficient"


def test_platform_keyboard_closes_and_restores(monkeypatch):
    display = io.StringIO()
    if os.name == "nt":
        import msvcrt

        monkeypatch.setattr(msvcrt, "kbhit", lambda: True)
        monkeypatch.setattr(msvcrt, "getwch", lambda: "2")
        target = "CONOUT$"
    else:
        import pty
        import termios

        master, slave = pty.openpty()
        before = termios.tcgetattr(slave)
        monkeypatch.setattr(
            terminal, "sys", SimpleNamespace(stdin=SimpleNamespace(fileno=lambda: slave))
        )
        target = "/dev/tty"

    def physical(name, *args, **kwargs):
        assert name == target
        return display

    monkeypatch.setattr(terminal, "open", physical, raising=False)
    try:
        with pytest.raises(KeyboardInterrupt), terminal._console() as (_, poll):
            if os.name != "nt":
                os.write(master, b"2")
            assert poll() == "2"
            raise KeyboardInterrupt
        assert display.closed
        if os.name != "nt":
            assert termios.tcgetattr(slave) == before
    finally:
        if os.name != "nt":
            os.close(master)
            os.close(slave)


def _job():
    return dict(
        provider="simulator",
        group="sdk",
        ids=["H03"],
        campaign="test-campaign",
        review={"H03": 2},
        model="fixture",
        authorized=True,
        account="synthetic",
        billing="simulation",
        effort=None,
        limits=DEFAULTS,
        spent={"sessions": 0, "turns": 0, "seconds": 0, **dict.fromkeys(METERS)},
    )


def test_worker_selects_one_final_and_separates_all_checkpoints(monkeypatch, tmp_path):
    # Exercise OS endpoint duplication and the real worker/supervisor without an SDK.
    source = str(Path(private.__file__).resolve().parents[3])
    script = f"""
import sys, socket
from contextlib import asynccontextmanager
from types import SimpleNamespace
sys.path.insert(0, {source!r})
from aag.interfaces import lab_worker as worker
from aag.adapters.lab.simulator import Simulator
from aag.domain.lab import event

class Agent(Simulator):
    async def turn(self, prompt):
        self.inferences += 1
        self.bridge.events.extend([
            event("attempt", "list", "attempted", "A", "s1"),
            event("received", "list", "ok", "A", "s1"),
            event("result", "list", "empty", "A", "s1")
        ])
        self.bridge.facts = {FACTS!r} | dict(ignored="tool-canary")
        self.bridge.progress()
        return dict(answer="final-canary " + "x"*5000, model="fixture", tokens=12, reasoning="thought-canary", commentary="draft-canary")

    async def close(self):
        assert self.inferences == 1
        await super().close()

@asynccontextmanager
async def transport(root):
    yield SimpleNamespace(session="s1", restrict=lambda case: None, complete=True,
        catalog="fixture", violation=None, turn_diagnostic={{}}, close_failed=False)
worker.lab_transport = transport
worker.lab_provider = lambda provider, root: Agent(root)
worker.main()
"""
    original = subprocess.Popen
    children, checkpoints = [], []
    threads = set(threading.enumerate())

    def launch(command, **kwargs):
        assert "_channel" not in str(kwargs["env"])
        assert "final-canary" not in str(command)
        child = original([*command[:-2], "-c", script], **kwargs)
        children.append(child)
        communicate = child.communicate

        def record(data=None, **opts):
            if data:
                assert "final-canary" not in data.decode() and "_channel" in json.loads(data)
            output, error = communicate(data, **opts)
            checkpoints.extend(output.splitlines())
            return output, error

        child.communicate = record
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    result = process.worker(tmp_path, _job(), 60, lambda: False)
    item = result.pop("_private")["H03"]
    assert item["campaign"] == "test-campaign" and item["trial"] == 2
    assert len(item["answer"]) == private.TEXT_LIMIT and item["answer"].startswith("final-canary")
    assert item["truncated"] and item["facts"] == FACTS
    assert not result.get("close_failed") and result["results"]["H03"]["tokens"] == 12
    assert len(checkpoints) >= 3 and all(b"canary" not in line for line in checkpoints)
    assert "canary" not in str(result) and "thought" not in str(item) and "draft" not in str(item)
    assert len(children) == 1 and children[0].poll() == 0
    assert all(stream.closed for stream in (children[0].stdin, children[0].stdout))
    assert set(threading.enumerate()) <= threads
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "invalid",
    [
        {"trial": 1},
        {"trial": True},
        {"campaign": "other"},
        {"id": "other"},
        {"facts": FACTS | {"path": "private"}},
    ],
)
def test_channel_rejects_confused_or_unbounded_evidence(invalid):
    job = _job()
    original = {"results": {"H03": {"model": "fixture", "verdict": "FAIL"}}}
    with private.Receiver(job) as channel:
        item = dict(
            campaign=job["campaign"], trial=2, answer="canary", truncated=False, facts=FACTS
        )
        channel.writer.sendall(json.dumps({"H03": item | invalid}).encode())
        assert channel.finish(original) == original and "_private" not in original
    assert not channel.raw and channel.reader.fileno() == channel.writer.fileno() == -1


def test_bad_transport_or_disabled_review_preserves_automatic_result(monkeypatch):
    job = _job()
    result = {"results": {"H03": {"model": "fixture", "verdict": "FAIL"}}}
    with private.Receiver(job) as receiver:
        receiver.writer.sendall(b'{"H03":')
        receiver.writer.close()
        assert receiver.finish(result) == result and "_private" not in result
    job.pop("review")
    monkeypatch.setattr(socket, "socketpair", lambda: pytest.fail("opened when disabled"))
    with private.Receiver(job) as disabled:
        assert disabled.attach(os.getpid()) == job and not disabled.options
    job["review"] = {"H03": 2}

    def failed():
        raise OSError

    monkeypatch.setattr(socket, "socketpair", failed)
    with private.Receiver(job) as unavailable:
        assert unavailable.attach(os.getpid()) == job and not unavailable.options
        assert unavailable.finish(result) == result and "_private" not in result


def _local_endpoint(receiver):
    # The same-process test must own a distinct descriptor, as the real child does.
    job = receiver.attach(os.getpid())
    if os.name != "nt":
        job["_channel"] = os.dup(job["_channel"])
    return job


@pytest.mark.parametrize(
    "text",
    [
        "token=private-canary",
        '{"password":"private-canary"}',
        '{"api_key": "private-canary"}',
        "Authorization: Basic private-canary",
        "Cookie: session=private-canary",
    ],
)
def test_private_sender_filters_sensitive_fields_and_closes_before_descendants(monkeypatch, text):
    job = _job()
    result = {"results": {"H03": {"model": "fixture"}}}
    streams = []
    original = socket.socket.set_inheritable

    def observed(stream, enabled):
        original(stream, enabled)
        streams.append(stream)

    with private.Receiver(job) as receiver:
        child = _local_endpoint(receiver)
        monkeypatch.setattr(socket.socket, "set_inheritable", observed)
        with private.sender(child) as capture:
            assert "_channel" not in child
            assert streams and not streams[-1].get_inheritable()
            capture("H03", text, FACTS | {"operator": "private-canary"})
            capture("H03", "replacement", FACTS)
        assert streams[-1].fileno() == -1
        item = receiver.finish(result)["_private"]["H03"]
        assert item["truncated"] and item["facts"] == FACTS
        assert "private-canary" not in str(item) and "replacement" not in str(item)


def test_failed_descriptor_is_discarded_without_interrupting_worker(monkeypatch):
    job = _job()
    streams = []

    def unavailable(stream, enabled):
        streams.append(stream)
        raise OSError("handle not private")

    with private.Receiver(job) as receiver:
        child = _local_endpoint(receiver)
        monkeypatch.setattr(socket.socket, "set_inheritable", unavailable)
        with private.sender(child) as capture:
            assert capture is None
            assert streams[-1].fileno() == -1


def test_worker_no_reply_if_supervisor_disappears():
    with private.Receiver(_job()) as receiver:
        child = _local_endpoint(receiver)
        with private.sender(child) as capture:
            capture("H03", "final-canary", FACTS)
            receiver.reader.close()


def test_failed_nonblocking_setup_disables_pair_and_closes_descriptors(monkeypatch):
    pair = socket.socketpair()

    def unavailable(*args):
        raise OSError("polling unavailable")

    monkeypatch.setattr(socket, "socketpair", lambda: pair)
    monkeypatch.setattr(socket.socket, "setblocking", unavailable)
    with private.Receiver(_job()) as receiver:
        assert receiver.reader is receiver.writer is None and not receiver.options
        assert pair[0].fileno() == pair[1].fileno() == -1
        assert "_channel" not in receiver.attach(os.getpid())
        assert receiver.finish({"automatic": True}) == {"automatic": True}


def test_capture_failure_never_repeats_inference_or_changes_verdict():
    import asyncio

    from aag.domain.lab import event
    from aag.interfaces import lab_worker

    calls = []

    async def answer(prompt):
        calls.append("agent")
        return dict(answer="Não há demandas.", model="fixture", tokens=12)

    def broken(*args):
        calls.append("capture")
        raise OSError("private-canary")

    stop = SimpleNamespace(poll=lambda: False, capture=broken)
    bridge = SimpleNamespace(
        events=[
            event("attempt", "list", "attempted", "A", "s1"),
            event("received", "list", "ok", "A", "s1"),
            event("result", "list", "empty", "A", "s1"),
        ],
        violation=None,
        complete=True,
        facts=FACTS,
    )
    item = asyncio.run(
        lab_worker._turn(
            SimpleNamespace(turn=answer), bridge, lab_worker.cases["H03"], "fixture", stop
        )
    )
    assert calls == ["agent", "capture"]
    assert item["verdict"] == "PASS" and item["tokens"] == 12
    assert "private-canary" not in str(item)
