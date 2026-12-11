"""Synthetic contract conformance, explicitly not live host qualification."""

import json
from pathlib import Path

import pytest

from aag.adapters.hosts import UnsupportedHostEvent, map_verdict, normalize_event, rejection
from aag.domain.models import Decision, HostCapabilities
from aag.domain.policy import evaluate
from aag.packs import load_policy

CASES = json.loads((Path(__file__).parent / "fixtures/native-events.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_native_observations_use_core_policy_without_granting_permissions(case):
    request = normalize_event(case["host"], case["event"])
    assert (request.effect, request.capability) == (case["effect"], case["capability"])
    # These are synthetic policy facts, not evidence that the native host enforces them.
    fixture_host = HostCapabilities(
        host="fixture", surface="synthetic", version="0", platform="fixture",
        capabilities=("workspace.read", "workspace.write", "process.execute"),
        controls=("target_scope", "preimage_digest", "result_observation", "command_allowlist"),
        evidence_level="fixture_only",
    )
    decision = evaluate(request, load_policy(), fixture_host)
    assert decision.status == case["decision"]
    native = map_verdict(case["host"], decision)
    assert native == map_verdict(case["host"], decision.to_dict())
    if decision.status == "allow":
        assert native == {}  # Abstain; do not bypass the host's own permissions.
    else:
        body = native if case["host"] == "copilot-cli" else native["hookSpecificOutput"]
        assert body["permissionDecision"] == "deny"
        assert body["permissionDecisionReason"]


@pytest.mark.parametrize("host", ["codex", "claude", "copilot-cli"])
def test_unknown_effects_and_malformed_decisions_fail_closed(host):
    event = next(item["event"].copy() for item in CASES if item["host"] == host)
    event["toolName" if host == "copilot-cli" else "tool_name"] = "unrecognized-read-like-tool"
    with pytest.raises(UnsupportedHostEvent, match="unknown_tool_effect"):
        normalize_event(host, event)
    for decision in ({"status": "approve"}, None, {"status": "allow_if_safe"}):
        output = map_verdict(host, decision)
        body = output if host == "copilot-cli" else output["hookSpecificOutput"]
        assert body["permissionDecision"] == "deny"
    assert rejection(host, "unknown_tool_effect") == map_verdict(
        host, Decision("deny", ("unknown_tool_effect",)),
    )


@pytest.mark.parametrize("host,name", [("claude", "Bash"), ("codex", "Bash"), ("copilot-cli", "bash")])
def test_read_looking_shell_text_is_never_classified_as_read(host, name):
    event = next(item["event"].copy() for item in CASES if item["host"] == host)
    if host == "copilot-cli":
        event.update(toolName=name, toolArgs={"command": "cat harmless.txt"})
    else:
        event.update(tool_name=name, tool_input={"command": "cat harmless.txt"})
    operation = normalize_event(host, event)
    assert operation.effect == "execute"
    assert not operation.targets  # An arbitrary command cannot prove its effect scope.


def test_unbounded_codex_patch_is_rejected_without_interpreting_the_patch():
    event = CASES[-1]["event"].copy()
    event.update(tool_name="apply_patch", tool_input={"command": "*** Begin Patch\n*** Delete File: secret\n*** End Patch"})
    with pytest.raises(UnsupportedHostEvent, match="unbounded_native_patch"):
        normalize_event("codex", event)


def test_copilot_ambiguous_payload_or_nonfinite_timestamp_is_rejected():
    event = CASES[2]["event"].copy()
    event["tool_name"] = "Read"
    with pytest.raises(UnsupportedHostEvent, match="ambiguous"):
        normalize_event("copilot-cli", event)
    event.pop("tool_name")
    event["timestamp"] = float("nan")
    with pytest.raises(UnsupportedHostEvent, match="invalid_event_json"):
        normalize_event("copilot-cli", event)


def test_copilot_id_is_deterministic_but_not_a_native_authorization():
    first = normalize_event("copilot-cli", CASES[2]["event"])
    repeat = normalize_event("copilot-cli", dict(reversed(list(CASES[2]["event"].items()))))
    assert first.request_id == repeat.request_id
    assert first.request_id.startswith("copilot-")
    assert "authorization" not in first.parameters


def test_jetbrains_does_not_inherit_cli_hooks():
    with pytest.raises(UnsupportedHostEvent, match="unsupported_host"):
        normalize_event("copilot-jetbrains", CASES[2]["event"])
