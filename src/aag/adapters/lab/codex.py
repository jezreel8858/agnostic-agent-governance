"""Local Codex app-server through the pinned Python SDK, with dynamic tools."""

import asyncio
import json
import os
import re
from concurrent.futures import CancelledError as FutureCancelled
from hashlib import sha256
from pathlib import Path

from aag.adapters.lab.codex_messages import Messages
from aag.adapters.lab.codex_skills import SkillIsolation
from aag.domain.lab import INSTRUCTIONS, Access

SETTINGS = {
    "model_provider": "openai",
    "features.shell_tool": False,
    "features.multi_agent": False,
    "features.apps": False,
    "features.plugins": False,
    "features.hooks": False,
    "features.unified_exec": False,
    "web_search": "disabled",
    "analytics.enabled": False,
    "project_doc_max_bytes": 0,
    "history.persistence": "none",
    "skills.bundled.enabled": False,
    "skills.include_instructions": False,
    "cloud.skills.enabled": False,
}


def configuration(root, *, api_key):
    from openai_codex import CodexConfig

    settings = dict(SETTINGS)
    if api_key:
        settings["cli_auth_credentials_store"] = "ephemeral"
    return CodexConfig(
        cwd=str(root),
        experimental_api=True,
        config_overrides=tuple(f"{key}={json.dumps(value)}" for key, value in settings.items()),
    )


def _matches(config, key, expected):
    for part in key.split("."):
        if not isinstance(config, dict) or part not in config:
            return False
        config = config[part]
    return type(config) is type(expected) and config == expected


def _isolated(entries, root):
    if len(entries) != 1:
        return False
    entry = entries[0]
    return (
        Path(entry.cwd) == root
        and entry.errors == []
        and isinstance(entry.skills, list)
        and all(skill.enabled is False for skill in entry.skills)
    )


def _failure(exc, stage):
    from openai_codex.errors import TransportClosedError

    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, TransportClosedError):
        # The pinned client appends stderr. Only the fatal CLI diagnostic is a signal.
        if stage == "initialization_failed" and re.search(
            r"(?:^|\n|stderr_tail=)Error: unknown configuration field `[^`\n]+`", str(exc)
        ):
            return "configuration_incompatible"
        return "transport_failed"
    if isinstance(exc, (BrokenPipeError, EOFError, ConnectionError)):
        return "transport_failed"
    return stage


def _identifier(value):
    return isinstance(value, str) and bool(value.strip())


def _belongs(message, thread, turn):
    """Only typed, scoped payloads are evidence, even on the SDK's turn queue."""
    payload = message.payload
    thread_id = getattr(payload, "thread_id", None)
    if not _identifier(thread_id) or thread_id != thread:
        return False
    if message.method in {"turn/started", "turn/completed"}:
        turn_id = getattr(getattr(payload, "turn", None), "id", None)
    else:
        turn_id = getattr(payload, "turn_id", None)
    if not _identifier(turn_id) or turn_id != turn:
        return False
    if message.method == "item/agentMessage/delta":
        return _identifier(getattr(payload, "item_id", None))
    if message.method in {"item/started", "item/completed"}:
        item = getattr(getattr(payload, "item", None), "root", None)
        return _identifier(getattr(item, "id", None))
    return True


class _ToolCall:
    """One dynamic item in this turn, from authorization to the SDK's receipt."""

    def __init__(self, start):
        self.start = start
        self.request = None
        self.output = None
        self.completion = None

    def finish(self, item):
        if self.completion is not None or not self.matches_result(item):
            return False
        self.completion = item
        return True

    def matches_result(self, item):
        if (
            self.output is None
            or not _matches_call(item, self.request)
            or item.status.value != "completed"
            or item.success is False
        ):
            return False
        # If the SDK echoes our content, it must be the single text block we sent.
        contents = item.content_items
        if contents is not None and not (
            len(contents) == 1
            and contents[0].root.type == "inputText"
            and contents[0].root.text == self.output
        ):
            return False
        return True

    @property
    def confirmed(self):
        return self.completion is not None and self.completion.success is True


class _ToolStarts:
    """One ordered stream. Keep spent IDs until the terminal revokes them all."""

    def __init__(self):
        self.items = {}
        self.changed = asyncio.Event()
        self.closed = False
        self.terminal = False

    def observe(self, method, item):
        # This session offers MCP only through individually approved dynamic calls.
        if item.type == "mcpToolCall":
            return False
        if method == "item/completed":
            call = self.items.get(item.id)
            if item.type == "dynamicToolCall":
                return call is not None and call.finish(item)
            if call is not None:
                return False
            self.items[item.id] = None
        elif item.id in self.items:
            return False
        elif item.type == "dynamicToolCall":
            if item.status.value != "inProgress" or item.success is not None:
                return False
            self.items[item.id] = _ToolCall(item)
        else:
            self.items[item.id] = None
        self.changed.set()
        return True

    async def take(self, call_id, params):
        while not self.closed and call_id not in self.items:
            self.changed.clear()
            await self.changed.wait()
        if not self.closed:
            call = self.items[call_id]
            if call and call.request is None and _matches_call(call.start, params):
                call.request = params
                return call

    @property
    def complete(self):
        return all(call is None or call.confirmed for call in self.items.values())

    def matches_terminal(self, items):
        # A summary can omit calls. It cannot authorize another operation or
        # replace the mandatory item/completed receipt.
        seen = set()
        for entry in items:
            item = entry.root
            call = self.items.get(item.id)
            if item.type == "dynamicToolCall":
                if call is None or item.id in seen or not call.matches_result(item):
                    return False
                seen.add(item.id)
            elif call is not None or item.type == "mcpToolCall":
                return False
        return True

    def close(self, *, terminal):
        self.closed = True
        self.terminal = terminal
        self.items.clear()
        self.changed.set()


def _matches_call(item, params):
    # Lab registers only unnamespaced tools. Compare JSON with its types
    # intact (Python considers True and 1 equal), independent of key order.
    return (
        item is not None
        and item.namespace is None
        and "namespace" in params
        and params["namespace"] is None
        and _identifier(item.tool)
        and item.tool == params.get("tool")
        and "arguments" in params
        and json.dumps(item.arguments, sort_keys=True)
        == json.dumps(params["arguments"], sort_keys=True)
    )


class Codex:
    def __init__(self, root, *, private_profile=None):
        self.root = root
        self.private_profile = private_profile
        self.diagnostic = {}
        self.isolation = None
        self.ready = False
        self.client = self.thread = self.current = self.bridge = None
        self._total = None
        self._turn_ids = set()
        self._active = self._start_task = self._tool = self._starts = None
        self._closed = self._release_failed = False
        self._refused = False

    def _mark(self, **fields):
        self.bridge.turn_diagnostic.update(fields)
        if self.bridge.progress:
            self.bridge.progress()

    async def _rpc(self, operation, *args, **kwargs):
        from openai_codex.errors import TransportClosedError

        def invoke():
            # SDK 0.179.0 exposes no reader status. A buffered event can
            # precede its terminal exception even after the one-shot wakeup
            # of RPC waiters. Check in the executor, immediately before use.
            if self._closed or not self.client._reader_thread.is_alive():
                raise TransportClosedError("Reader stopped")
            return operation(*args, **kwargs)

        try:
            return await asyncio.to_thread(invoke)
        except (TransportClosedError, ConnectionError, EOFError):
            self.ready = False
            raise

    def _authorized_turn(self, params, start):
        return (
            start is not None
            and start is self._start_task
            and start.done()
            and not start.cancelled()
            and start.exception() is None
            and self.ready
            and self._active is not None
            and not self._active.cancelling()
            and params.get("threadId") == self.thread
            and self.current is not None
            and params.get("turnId") == self.current
        )

    async def _invoke(self, params, start):
        # The SDK's sole reader is inside this callback. Only the start reply
        # and item events already routed can arrive. Share one bounded wait.
        call_id = params.get("callId")
        if start is None or start is not self._start_task or not _identifier(call_id):
            self.bridge.violation = "unapproved_effect"
            return None
        if self.bridge.violation:
            return None
        starts = self._starts
        try:
            async with asyncio.timeout(0.5):
                if not start.done():
                    await starts.changed.wait()
                call = (
                    await starts.take(call_id, params)
                    if self._authorized_turn(params, start)
                    else None
                )
        except TimeoutError:
            call = None
        # An interrupted wait is not evidence of a forbidden operation.
        if self.bridge.violation or (starts.closed and not starts.terminal):
            return None
        if not self._authorized_turn(params, start) or call is None:
            self.bridge.violation = "unapproved_effect"
            return None
        self._tool = asyncio.current_task()
        try:
            self._mark(tool_requested=True)
            value = await self.bridge.invoke(params["tool"], params["arguments"])
            if value is not None:
                call.output = json.dumps(value)
            return call.output
        except ValueError as exc:
            if not self.bridge.violation or exc.args != (self.bridge.violation,):
                raise
            # A recorded denial is a negative tool result. Raising it from
            # handle would kill the SDK's sole reader before turn/interrupt.
            # Wake a local read even if the peer never sends another event.
            self._refused = True
            self._unsubscribe(self.current)
            return None
        finally:
            self._tool = None

    def handle(self, method, params):
        if method != "item/tool/call" or self.bridge is None or not isinstance(params, dict):
            if self.bridge is not None:
                self.bridge.violation = "unapproved_effect"
            return {"decision": "decline"}
        request = asyncio.run_coroutine_threadsafe(
            self._invoke(params, self._start_task), self.loop
        )
        try:
            value = request.result(60)
        except FutureCancelled:
            # Release the reader so it can still deliver the interrupt reply.
            value = None
        except TimeoutError:
            request.cancel()
            raise
        if value is None:
            return {"contentItems": [], "success": False}
        return {"contentItems": [{"type": "inputText", "text": value}], "success": True}

    async def initialize(self, *, api_key):
        """Prove isolation without credentials, account discovery or model calls."""
        from openai_codex.client import CodexClient

        if self._closed:
            return "transport_failed"
        self.isolation = SkillIsolation(self.root, api_key, self.private_profile)
        self.diagnostic = self.isolation.diagnostic
        stage = "skills_not_isolated"
        try:
            self.isolation.check_profile(fresh=True)
            stage = "initialization_failed"
            config = configuration(self.root, api_key=api_key)
            self.client = CodexClient(config, approval_handler=self.handle)
            await asyncio.to_thread(self.client.start)
            await self._rpc(self.client.initialize)
        except Exception as exc:
            return _failure(exc, stage)
        return await self._verify(initial=True)

    async def _disable(self, paths):
        from openai_codex.generated.v2_all import SkillsConfigWriteResponse

        guard = self.isolation
        if not guard.api_key or guard.written:
            raise ValueError("isolation")
        for path in paths:
            guard.check_candidate(path)
            guard.check_profile()
            guard.diagnostic["reason"] = "disable_failed"
            response = await self._rpc(
                self.client.request,
                "skills/config/write",
                {"path": path, "enabled": False},
                response_model=SkillsConfigWriteResponse,
            )
            guard.diagnostic["reason"] = "disable_unconfirmed"
            if (
                not isinstance(response, SkillsConfigWriteResponse)
                or response.effective_enabled is not False
            ):
                raise ValueError
            guard.check_profile(written=path)

    async def _verify(self, *, initial=False):
        from openai_codex.generated.v2_all import ConfigReadResponse, SkillsListResponse

        guard = self.isolation
        stage = "skills_not_isolated"
        try:
            guard.check_profile()
            stage = "configuration_incompatible"
            response = await self._rpc(
                self.client.request,
                "config/read",
                {"cwd": str(self.root)},
                response_model=ConfigReadResponse,
            )
            effective = response.config.model_dump(mode="json")
            if not all(_matches(effective, key, value) for key, value in SETTINGS.items()):
                return stage
            if guard.api_key and not _matches(effective, "cli_auth_credentials_store", "ephemeral"):
                return "isolated_auth_unavailable"
            stage = "skills_not_isolated"
            guard.check_effective(effective)
            guard.diagnostic["reason"] = "inventory_query_failed"
            inventory = await self._rpc(
                self.client.request,
                "skills/list",
                {"cwds": [str(self.root)], "forceReload": True},
                response_model=SkillsListResponse,
            )
            guard.diagnostic["reason"] = "inventory_incomplete"
            enabled = guard.classify(inventory.data)
            if initial and guard.api_key and enabled:
                await self._disable(enabled)
                return await self._verify()
            if not _isolated(inventory.data, self.root):
                guard.diagnostic["reason"] = "still_enabled"
                return stage
            guard.check_profile()
        except Exception as exc:
            return _failure(exc, stage)

    async def _require_isolation(self):
        problem = await self._verify()
        if problem:
            self.ready = False
            if problem == "timeout":
                raise TimeoutError
            raise ValueError("isolation")

    async def diagnose(self):
        self.ready = False
        api = os.environ.pop("CODEX_API_KEY", None)
        if api is not None and not api.strip():
            return Access(False, None, None, (), problem="unauthenticated")
        problem = await self.initialize(api_key=bool(api))
        if problem:
            return Access(False, None, None, (), problem=problem)
        stage = "unauthenticated"
        try:
            if api:
                stage = "credential_unconfirmed"
                login = await self._rpc(
                    self.client.account_login_start, {"type": "apiKey", "apiKey": api}
                )
                if login.root.type != "apiKey":
                    return Access(False, None, None, (), problem=stage)
            result = await self._rpc(self.client.account_read, {"refreshToken": False})
            if not result.account:
                return Access(False, None, None, (), problem=stage)
            account = result.account.root
            if account.type == "apiKey" and api:
                name = "key-" + sha256(api.encode()).hexdigest()[:12]
            elif account.type == "chatgpt" and not api and account.email:
                name = account.email
            else:
                return Access(False, None, None, (), problem="identity_changed")
        except Exception as exc:
            return Access(False, None, None, (), problem=_failure(exc, stage))
        try:
            catalog = await self._rpc(self.client.model_list)
            models = tuple(m.model for m in catalog.data if not m.hidden)
        except Exception as exc:
            return Access(
                True,
                name,
                account.type,
                (),
                source="app-server",
                problem=_failure(exc, "catalog_unavailable"),
            )
        self.ready = bool(models)
        return Access(
            True,
            name,
            account.type,
            models,
            source="app-server",
            problem=None if models else "catalog_unavailable",
        )

    async def open(self, bridge, model, effort, limits):
        if not self.ready:
            raise ValueError("isolated_auth_unavailable")
        self.loop = asyncio.get_running_loop()
        self.bridge = bridge
        self.effort = effort
        tools = [
            dict(type="function", name=k, description=t.description, inputSchema=t.inputSchema)
            for k, t in bridge.tools.items()
        ]
        await self._require_isolation()
        result = await self._rpc(
            self.client.thread_start,
            dict(
                dynamicTools=tools,
                ephemeral=True,
                model=model,
                modelProvider="openai",
                cwd=str(self.root),
                developerInstructions=INSTRUCTIONS,
                sandbox="read-only",
                approvalPolicy="never",
            ),
        )
        self.thread = result.thread.id
        if (
            not _identifier(self.thread)
            or result.model != model
            or result.model_provider != "openai"
            or result.instruction_sources
        ):
            self.bridge.violation = "identity_changed"
            raise ValueError("identity_changed")
        self._total = 0
        self._turn_ids.clear()
        self.model = result.model
        self._mark(stage="thread_started")

    async def turn(self, prompt):
        if not self.ready or self._active:
            raise ValueError("isolation")
        self._active = asyncio.create_task(self._stream(prompt))
        try:
            return await self._active
        finally:
            self._active = None

    async def _start(self, prompt):
        if self._active.cancelling():
            return
        if self.bridge.violation:
            raise ValueError(self.bridge.violation)
        self._mark(stage="turn_requested")
        result = await self._rpc(
            self.client.turn_start,
            self.thread,
            prompt,
            {"effort": self.effort} if self.effort else {},
        )
        turn_id = result.turn.id
        if not _identifier(turn_id) or turn_id in self._turn_ids:
            # The SDK has already subscribed. Never interrupt an untrusted ID.
            self._unsubscribe(turn_id)
            self.bridge.violation = "unapproved_effect"
            raise ValueError("unapproved_effect")
        self._turn_ids.add(turn_id)
        self.current = turn_id
        if result.turn.status.value != "inProgress":
            # Still consume any buffered notifications, but never authorize tools.
            self._start_task = None
        self._mark(stage="turn_started")

    async def _stream(self, prompt):
        from openai_codex.errors import TransportClosedError

        if self.bridge.turn_diagnostic.get("stage") != "thread_started":
            self.bridge.turn_diagnostic = {}
            self._mark(stage="thread_started")
        await self._require_isolation()
        # Cancellation of to_thread does not stop the RPC. Keep its result (and
        # the SDK's automatically registered subscription) until we can release it.
        self._starts = _ToolStarts()
        self._refused = False
        self._start_task = pending = asyncio.create_task(self._start(prompt))
        interruptible = True
        response = None
        baseline, self._total = self._total, None
        try:
            await asyncio.shield(pending)
            self._starts.changed.set()
            messages = Messages()
            tokens = usage = None
            regressed = False
            first = True
            while True:
                if self._refused:
                    raise ValueError(self.bridge.violation)
                pending = asyncio.create_task(
                    asyncio.to_thread(self.client.next_turn_notification, self.current)
                )
                try:
                    message = await asyncio.shield(pending)
                except Exception:
                    if self._refused:
                        raise ValueError(self.bridge.violation) from None
                    # Any exception delivered through the SDK subscription,
                    # including malformed JSON, may be the reader's final event.
                    self.ready = interruptible = False
                    raise
                if message.method not in {
                    "turn/started",
                    "turn/completed",
                    "item/started",
                    "item/completed",
                    "item/agentMessage/delta",
                    "thread/tokenUsage/updated",
                    "model/rerouted",
                    "error",
                }:
                    continue
                if not _belongs(message, self.thread, self.current):
                    self.bridge.violation = "identity_changed"
                    raise ValueError("identity_changed")
                if first:
                    self._mark(stage="first_notification")
                    first = False
                payload = message.payload
                if message.method == "turn/started" and payload.turn.status.value != "inProgress":
                    self.bridge.violation = "sdk_error"
                    raise ValueError("sdk_error")
                if message.method in {"item/started", "item/completed"}:
                    if not self._starts.observe(message.method, payload.item.root):
                        self.bridge.violation = "unapproved_effect"
                        raise ValueError("unapproved_effect")
                    messages.observe(message.method, payload.item.root)
                elif message.method == "thread/tokenUsage/updated":
                    total = payload.token_usage.total.total_tokens
                    previous = usage if usage is not None else baseline
                    if (
                        type(total) is not int
                        or total < 0
                        or (previous is not None and total < previous)
                    ):
                        regressed = True
                    usage = None if regressed else total
                    tokens = (
                        usage - baseline if usage is not None and baseline is not None else None
                    )
                    self.bridge.measure(tokens=tokens)
                elif message.method == "item/agentMessage/delta":
                    messages.delta(payload.item_id, payload.delta)
                elif message.method in {"model/rerouted", "error"}:
                    self.bridge.violation = (
                        "identity_changed" if message.method == "model/rerouted" else "sdk_error"
                    )
                    raise ValueError("sdk_error")
                elif message.method == "turn/completed":
                    interruptible = False
                    items = getattr(payload.turn, "items", ())
                    if any(not _identifier(item.root.id) for item in items):
                        self.bridge.violation = "identity_changed"
                        raise ValueError("identity_changed")
                    if not self._starts.matches_terminal(items):
                        self.bridge.violation = "unapproved_effect"
                        raise ValueError("unapproved_effect")
                    # The reader can serve a callback while this terminal is still
                    # queued. A real MCP receipt alone cannot establish that order.
                    if not self._starts.complete:
                        self.bridge.complete = False
                    self._starts.close(terminal=True)
                    completed = payload.turn.status.value == "completed"
                    self._mark(stage="turn_completed" if completed else "turn_failed")
                    if not completed:
                        raise ValueError("incomplete_turn")
                    for item in items:
                        messages.observe(message.method, item.root)
                    if not messages.valid_identity:
                        self.bridge.violation = "identity_changed"
                        raise ValueError("identity_changed")
                    break
            # A missing or inconsistent total invalidates the next delta. A
            # fresh total can establish a baseline even when this delta is unknown.
            self._total = usage
            answer, diagnostic = messages.select()
            response = dict(
                model=self.model, answer=answer, tokens=tokens, composition_diagnostic=diagnostic
            )
        except (TransportClosedError, ConnectionError, EOFError):
            # The transport's reader has exited. A new RPC would have no reader.
            self.ready = interruptible = False
            raise
        finally:
            self._start_task = None
            if not self._starts.closed:
                self._starts.close(terminal=False)
            self._starts = None
            release = asyncio.create_task(self._finish(pending, interruptible))
            try:
                await asyncio.shield(release)
            except asyncio.CancelledError as exc:
                await release
                # The worker owns the supervisor signal and stops the session.
                # Only a complete answer can still be adjudicated at this point.
                if (
                    not response
                    or not response["answer"].strip()
                    or exc.args not in (("timeout",), ("cancelled",), ("interrupted",))
                ):
                    raise
                self.ready = False
        return response

    async def _finish(self, pending, interruptible):
        try:
            await self._release(pending, interruptible)
        except Exception:
            self._release_failed = True
        if self._release_failed:
            self.bridge.close_failed = True
            await self._disconnect()

    async def _drain(self, task):
        # Closing a live transport releases existing SDK waiters. Cancelling
        # to_thread cannot prove that its blocking operation has returned.
        if not task.done():
            await asyncio.wait({task}, timeout=0.5)
        if not task.done():
            await self._disconnect()
            await asyncio.wait({task}, timeout=0.5)
        if not task.done():
            self._release_failed = True
            self.bridge.close_failed = True
            # Only the outer worker supervisor can contain a stuck executor.
        await asyncio.gather(task, return_exceptions=True)

    def _unsubscribe(self, turn_id):
        try:
            # This public, local operation also wakes next_turn_notification.
            self.client.unregister_turn_notifications(turn_id)
        except Exception:
            self._release_failed = True

    async def _release(self, pending, interruptible):
        if self._tool:
            tool = self._tool
            tool.cancel()
            await self._drain(tool)
        if self.current is None and not pending.done():
            # A late start can still provide an interruptible ID. A silent start
            # has no subscription to unregister. Closing stdio wakes its waiter.
            await self._drain(pending)
        if self.current is not None:
            if not self._refused:
                # Supervisor cancellation can race delivery of a reader error.
                if pending.done() and not pending.cancelled() and pending.exception():
                    self.ready = interruptible = False
                self._unsubscribe(self.current)
            if interruptible and not self._closed:
                interrupt = asyncio.create_task(
                    self._rpc(self.client.turn_interrupt, self.thread, self.current)
                )
                await self._drain(interrupt)
            self.current = None
        await self._drain(pending)

    async def cancel(self):
        active = self._active
        if active and not active.done():
            if not active.cancelling():
                active.cancel()
            await asyncio.wait({active}, timeout=2)

    async def _disconnect(self):
        if self.client and not self._closed:
            self.ready = False
            self._closed = True
            try:
                await asyncio.to_thread(self.client.close)
            except Exception:
                self._release_failed = True

    async def close(self):
        self.ready = False
        self.isolation = None
        await self.cancel()
        await self._disconnect()
        if self._release_failed:
            raise RuntimeError("provider_close_failed")
