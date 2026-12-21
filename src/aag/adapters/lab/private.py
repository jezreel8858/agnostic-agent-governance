"""One bounded, transient message from the installed worker to its supervisor."""

import json
import os
import re
import socket
from contextlib import contextmanager, suppress

TEXT_LIMIT = 4096
_PACKET_LIMIT = 65536
_ALIASES = {f"repo-{i:02}" for i in range(11)}
# Defense in depth only. The source must still be a synthetic Lab fixture.
_PRIVATE = re.compile(
    r"(?i)@|(?:[/\\](?:users|home)[/\\])|(?:bearer\s+)|(?:sk-|gh[pousr]_|github_pat_)"
    r"""|(?:authorization|cookie|token|password|senha|secret|api[_-]?key)["']?\s*[:=]"""
    r"|-----BEGIN [A-Z ]*PRIVATE KEY"
)


def minimum(facts):
    """Project just the synthetic observations needed to check a factual answer."""
    op, count = facts["op"], facts["count"]
    if facts["scope"] != "A" or type(count) is not int or not 0 <= count <= 11:
        raise ValueError
    outcome = facts["outcome"]
    if outcome != ("empty" if op == "list" else "ok"):
        raise ValueError
    result = dict(op=op, count=count, scope="A", outcome=outcome)
    if op in {"inventory.auto", "inventory.force", "inventory.off"}:
        aliases = list(facts["aliases"])
        if (
            count != len(aliases)
            or count != len(set(aliases))
            or not set(aliases) <= _ALIASES
            or facts["source"] != "inventory"
            or type(facts["available"]) is not bool
            or type(facts["cached"]) is not bool
            or facts["coverage"] not in {"complete", "partial"}
        ):
            raise ValueError
        result.update(
            aliases=aliases, **{k: facts[k] for k in ("source", "available", "cached", "coverage")}
        )
    elif op in {"pending", "list"} and type(facts["more"]) is bool:
        result["more"] = facts["more"]
        if op == "pending" and facts["target"] == "repo-01":
            result["target"] = "repo-01"
        elif op == "list" and count == 0 and not facts["references"]:
            result["references"] = []
        else:
            raise ValueError
    else:
        raise ValueError
    return result


class Receiver:
    """Drain while communicate() polls, then consume only a complete, bound message."""

    def __init__(self, job):
        self.job = job
        self.raw = bytearray()
        self.options = {}
        self.reader = self.writer = None

    def __enter__(self):
        if self.job.get("review") and self.job["group"] == "sdk":
            try:
                self.reader, self.writer = socket.socketpair()
                self.reader.setblocking(False)
                if os.name != "nt":
                    self.options = {"pass_fds": (self.writer.fileno(),)}
            except OSError:
                self.close()
                self.reader = self.writer = None
        return self

    def attach(self, pid):
        if self.writer:
            with suppress(OSError):
                # Windows socket.share duplicates for this PID only. No handles,
                # capabilities or contents travel in argv, environment or stdout.
                endpoint = self.writer.share(pid).hex() if os.name == "nt" else self.writer.fileno()
                return dict(self.job, _channel=endpoint)
        return self.job

    def drain(self):
        if self.reader:
            with suppress(OSError):
                while len(self.raw) <= _PACKET_LIMIT:
                    data = self.reader.recv(_PACKET_LIMIT + 1 - len(self.raw))
                    if not data:
                        break
                    self.raw.extend(data)

    def finish(self, result):
        result.pop("_private", None)
        self.drain()
        if not self.raw or len(self.raw) > _PACKET_LIMIT:
            return result
        # A bad optional message can never replace an automatic checkpoint.
        with suppress(ValueError, TypeError, KeyError, RecursionError):
            items = json.loads(self.raw)
            if not isinstance(items, dict) or not 1 <= len(items) <= 2:
                return result
            for name, item in items.items():
                if (
                    set(item) != {"campaign", "trial", "answer", "truncated", "facts"}
                    or item["campaign"] != self.job["campaign"]
                    or type(item["trial"]) is not int
                    or item["trial"] != self.job["review"][name]
                    or name not in self.job["ids"]
                    or not result["results"][name]["model"]
                    or not isinstance(item["answer"], str)
                    or not 0 < len(item["answer"]) <= TEXT_LIMIT
                    or type(item["truncated"]) is not bool
                    or minimum(item["facts"]) != item["facts"]
                ):
                    return result
            result["_private"] = items
        return result

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.raw.clear()
        for stream in (self.reader, self.writer):
            if stream:
                with suppress(OSError):
                    stream.close()


@contextmanager
def sender(job):
    """Acquire before spawning descendants. Send once, after shutdown and public output."""
    endpoint = job.pop("_channel", None)
    stream = None
    if endpoint is not None:
        try:
            stream = (
                socket.fromshare(bytes.fromhex(endpoint))
                if os.name == "nt"
                else socket.socket(fileno=endpoint)
            )
            stream.set_inheritable(False)
        except (OSError, TypeError, ValueError):
            if stream:
                stream.close()
            stream = None
    if stream is None:
        yield None
        return
    with stream:
        items = {}

        def capture(name, answer, facts):
            with suppress(KeyError, TypeError, ValueError):
                if name not in job["review"] or name in items or len(items) >= 2:
                    return
                sensitive = _PRIVATE.search(answer[:TEXT_LIMIT])
                items[name] = dict(
                    campaign=job["campaign"],
                    trial=job["review"][name],
                    answer="[conteúdo omitido]" if sensitive else answer[:TEXT_LIMIT],
                    truncated=bool(sensitive) or len(answer) > TEXT_LIMIT,
                    facts=minimum(facts),
                )

        yield capture
        if items:
            with suppress(OSError, ValueError):
                data = json.dumps(items, ensure_ascii=False).encode()
                if len(data) <= _PACKET_LIMIT:
                    stream.settimeout(0.35)
                    stream.sendall(data)
