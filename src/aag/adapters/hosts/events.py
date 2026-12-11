"""Translate documented host events; this module does not authorize execution.

Only the explicit, covered native operations below are classified. Shell text is
always an execution effect, and an unfamiliar tool is never guessed to be safe.
The translations are fixture-tested, not live host qualification.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from aag.domain.models import OperationRequest

EVENT_TARGETS = ("codex", "claude", "copilot-cli")


class UnsupportedHostEvent(ValueError):
    """A host event cannot be classified using a documented, covered contract."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise UnsupportedHostEvent(f"invalid_{field}")
    return value


def normalize_event(host: str, event: Mapping[str, Any]) -> OperationRequest:
    """Return an operation observation, never an approval or an execution ticket.

    Native edit/command parameters retain their native semantics. They are not a
    shortcut to the reference executor's bounded content/named-check API. Callers
    must obtain a policy decision and a service-owned run before any AAG execution.
    """
    if host not in EVENT_TARGETS or not isinstance(event, Mapping):
        raise UnsupportedHostEvent("unsupported_host")
    try:
        payload = json.dumps(dict(event), sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise UnsupportedHostEvent("invalid_event_json") from exc
    if host == "copilot-cli":
        if any(key in event for key in ("tool_name", "tool_input", "session_id")):
            raise UnsupportedHostEvent("ambiguous_or_unsupported_event_format")
        if event.get("hook_event_name", "preToolUse") != "preToolUse":
            raise UnsupportedHostEvent("unsupported_event")
        name = _text(event.get("toolName"), "tool_name")
        arguments = event.get("toolArgs")
        session = _text(event.get("sessionId"), "session_id")
        timestamp = event.get("timestamp")
        if not isinstance(timestamp, (int, float)) or isinstance(timestamp, bool):
            raise UnsupportedHostEvent("invalid_timestamp")
        # Native camelCase events have no documented call ID. This digest is
        # correlation only; it must not be used as evidence of authorization.
        request_id = "copilot-" + hashlib.sha256(payload.encode()).hexdigest()[:24]
        read, write, edit, commands = {"view"}, {"create"}, {"edit", "str_replace_editor"}, {"bash", "powershell"}
        path_key = "path"
    else:
        if any(key in event for key in ("toolName", "toolArgs", "sessionId")):
            raise UnsupportedHostEvent("ambiguous_or_unsupported_event_format")
        if event.get("hook_event_name") != "PreToolUse":
            raise UnsupportedHostEvent("unsupported_event")
        name = _text(event.get("tool_name"), "tool_name")
        arguments = event.get("tool_input")
        session = _text(event.get("session_id"), "session_id")
        request_id = _text(event.get("tool_use_id"), "tool_use_id")
        if host == "claude":
            read, write, edit, commands = {"Read"}, {"Write"}, {"Edit"}, {"Bash", "PowerShell"}
            path_key = "file_path"
        else:
            # Codex canonical native hooks expose Bash and apply_patch. Hosted
            # tools and arbitrary MCP function names are outside this adapter.
            read, write, edit, commands = set(), set(), set(), {"Bash"}
            path_key = "file_path"
    if not isinstance(arguments, Mapping):
        raise UnsupportedHostEvent("tool_arguments_must_be_object")
    _text(event.get("cwd"), "cwd")
    if name in read:
        capability, effect = "workspace.read", "read"
        targets = (_text(arguments.get(path_key), "target"),)
        controls = ("target_scope",)
    elif name in write or name in edit:
        capability, effect = "workspace.write", "write"
        targets = (_text(arguments.get(path_key), "target"),)
        controls = ("target_scope", "preimage_digest", "result_observation")
    elif name in commands:
        _text(arguments.get("command"), "command")
        capability, effect = "process.execute", "execute"
        targets = ()
        controls = ("command_allowlist", "result_observation")
    elif host == "codex" and name == "apply_patch":
        _text(arguments.get("command"), "patch")
        # Arbitrary patch grammars, deletion and move semantics need their own
        # adapter. Do not infer a bounded write scope from a text substring.
        raise UnsupportedHostEvent("unbounded_native_patch")
    else:
        raise UnsupportedHostEvent("unknown_tool_effect")
    parameters = {
        "native_tool": name,
        "native_arguments": dict(arguments),
        "host_session_id": session,
        "cwd": event["cwd"],
    }
    return OperationRequest(
        request_id=request_id,
        capability=capability,
        effect=effect,
        targets=targets,
        parameters=parameters,
        required_controls=controls,
    )


def map_verdict(host: str, decision: Any) -> dict[str, Any]:
    """Map a trusted core decision, preserving the host's own permission flow.

    An allow is an abstention, never native auto-approval. Every other outcome,
    including require_approval and malformed/unknown decisions, emits a denial.
    Native event fields or model-authored dictionaries are not trusted decisions.
    """
    if host not in EVENT_TARGETS:
        raise UnsupportedHostEvent("unsupported_host")
    value = decision.to_dict() if hasattr(decision, "to_dict") else decision
    if not isinstance(value, Mapping):
        value = {}
    if value.get("status") == "allow":
        return {}
    reasons = value.get("reasons")
    reason = "; ".join(str(item) for item in reasons[:8]) if isinstance(reasons, (list, tuple)) else ""
    if value.get("status") == "require_approval":
        reason = "Trusted local operator authorization is required. " + reason
    if not reason:
        reason = "AAG did not produce an executable authorization."
    output = {"permissionDecision": "deny", "permissionDecisionReason": reason[:2000]}
    if host == "copilot-cli":
        return output
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **output}}


def rejection(host: str, reason: str) -> dict[str, Any]:
    """Fail closed when normalization fails, without interpreting unknown effects."""
    return map_verdict(host, {"status": "deny", "reasons": [reason]})
