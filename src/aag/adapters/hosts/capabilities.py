"""Evidence-aware compatibility reports, separate from execution authority."""

from __future__ import annotations

import platform
from typing import Any

from aag.domain.errors import GovernanceError
from aag.domain.models import HostCapabilities

TARGETS = ("codex", "claude", "copilot-jetbrains", "copilot-cli", "copilot-vscode")

SOURCES = {
    "codex": [
        "https://learn.chatgpt.com/docs/hooks",
        "https://learn.chatgpt.com/docs/agent-configuration/subagents",
        "https://learn.chatgpt.com/docs/extend/mcp",
        "https://learn.chatgpt.com/docs/agent-configuration/agents-md",
    ],
    "claude": [
        "https://code.claude.com/docs/en/hooks",
        "https://code.claude.com/docs/en/memory",
        "https://code.claude.com/docs/en/sub-agents",
        "https://code.claude.com/docs/en/mcp",
        "https://code.claude.com/docs/en/sandboxing",
    ],
    "copilot-jetbrains": [
        "https://docs.github.com/en/copilot/reference/copilot-feature-matrix?tool=jetbrains",
        "https://docs.github.com/en/copilot/reference/customization-cheat-sheet",
        "https://docs.github.com/en/copilot/reference/custom-agents-configuration",
        "https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=jetbrains",
    ],
    "copilot-cli": [
        "https://docs.github.com/en/copilot/reference/hooks-reference",
        "https://docs.github.com/en/copilot/reference/custom-agents-configuration",
        "https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers",
        "https://docs.github.com/en/copilot/reference/customization-cheat-sheet",
    ],
    "copilot-vscode": [
        "https://code.visualstudio.com/updates/v1_143/",
        "https://code.visualstudio.com/docs/agent-customization/custom-instructions",
        "https://code.visualstudio.com/docs/agents/reference/agent-skills-reference",
        "https://code.visualstudio.com/docs/agent-customization/custom-agents",
        "https://code.visualstudio.com/docs/agents/reference/mcp-configuration",
    ],
}


def compatibility_report(
    target: str, host_version: str = "unknown", os_name: str | None = None,
) -> dict[str, Any]:
    """Describe adapter behavior without asserting an unobserved live host."""
    if target not in TARGETS:
        raise GovernanceError("unsupported_host_target", "Choose an explicitly supported target.")
    if not isinstance(host_version, str) or not host_version.strip():
        raise GovernanceError("invalid_host_version", "host_version must be a non-empty string.")
    system = os_name or platform.system() or "unknown"
    host, surface = {
        "codex": ("codex", "cli"),
        "claude": ("claude-code", "cli"),
        "copilot-jetbrains": ("github-copilot", "jetbrains"),
        "copilot-cli": ("github-copilot", "cli"),
        "copilot-vscode": ("github-copilot", "vscode"),
    }[target]
    native = HostCapabilities(
        host=host, surface=surface, version=host_version, platform=system,
        capabilities=(), controls=(), evidence_level="unverified",
    )
    operations: list[dict[str, Any]] = []

    def claim(operation: str, mode: str, support: str, evidence: str, detail: str) -> None:
        operations.append({
            "operation": operation, "mode": mode, "support": support,
            "evidence": evidence, "detail": detail,
        })

    claim("instructions", "artifact", "supported", "implementation_and_fixtures",
          "Canonical pack content is projected; loading and obedience in a session are unverified.")
    claim("skills", "artifact", "supported", "implementation_and_fixtures",
          "Explicit manifest skill paths are copied; no dynamic discovery or downloads.")
    claim("agent_profile", "artifact", "supported", "implementation_and_fixtures",
          "Native profile syntax is rendered; a profile is not a separate security sandbox.")
    claim("mcp_stdio", "artifact", "supported", "implementation_and_fixtures",
          "A host-specific launch configuration is rendered, never installed or started.")
    claim("mcp_stdio", "native_session", "unknown", "not_observed",
          "A live client handshake has not been observed for this host, version and OS.")
    if target == "copilot-vscode":
        claim("pre_tool_use", "native_session", "unknown", "not_observed",
              "No VS Code hook delivery has been observed.")
        claim("pre_tool_use", "event_translation", "unsupported", "implementation",
              "No VS Code event adapter is provided.")
    elif target == "copilot-jetbrains":
        claim("pre_tool_use", "native_session", "unsupported", "vendor_documentation",
              "The documented JetBrains surface does not support hooks; no CLI parity is assumed.")
        claim("pre_tool_use", "event_translation", "unsupported", "implementation",
              "No JetBrains event adapter or interception claim is provided.")
    else:
        claim("pre_tool_use", "event_translation", "supported", "implementation_and_fixtures",
              "Only covered event shapes and tool names are translated; unknown effects are denied.")
        claim("pre_tool_use", "native_session", "unknown", "not_observed",
              "Documented hooks exist, but no hook is installed and delivery is not qualified.")
    for operation in ("workspace.read", "workspace.write", "process.execute"):
        claim(operation, "native_enforcement", "unknown", "not_observed",
              "The host's native tools are outside the AAG service boundary.")
    claim("approval", "mcp", "unsupported", "implementation",
          "No approval tool exists. Authorization belongs to the trusted local operator path.")
    claim("global_process_isolation", "native_session", "unknown", "not_observed",
          "Neither MCP nor a projected agent profile establishes process or filesystem isolation.")
    if target == "claude" and system.casefold() == "windows":
        claim("bash_sandbox", "native_session", "unsupported", "vendor_documentation",
              "Claude's documented Bash sandbox is unavailable on native Windows; WSL2 is distinct.")
    limits = [
        "Fixtures validate translation and generated files; they do not qualify live host sessions.",
        "Instructions and skills are cooperative guidance, not execution authority.",
        "A native shell or another tool outside the AAG service can bypass the service boundary.",
        "No hooks are activated by this bundle; no host-wide interception guarantee is made.",
        "An allow decision preserves the host's native permissions; it does not auto-approve them.",
    ]
    if target == "codex":
        limits += [
            "Custom agents inherit parent permissions and MCP; sandbox_mode in a profile cannot isolate them.",
            "Some hook errors and unsupported outputs can fail open; native delivery needs separate validation.",
            "Bash is an execution effect; arbitrary apply_patch text is rejected as unbounded.",
        ]
    elif target == "claude":
        limits += [
            "Parent permission modes may override a subagent's permissionMode.",
            "Failure behavior depends on hook type, onFailure configuration and Claude version.",
            "The native Bash sandbox does not cover all file tools, MCP servers or hook commands.",
        ]
    elif target == "copilot-cli":
        limits += [
            "Only documented camelCase preToolUse payloads are translated; other harness formats are rejected.",
            "Hook timeouts can fail open; a generic native enforcement guarantee is unavailable.",
            "The event digest is a correlation identifier, never authorization evidence.",
        ]
    elif target == "copilot-vscode":
        limits += [
            "Use the Copilot harness with root .mcp.json or user mcp-config.json as projected.",
            "Review variable expansion and workspace trust in the actual execution environment.",
        ]
    else:
        limits += [
            "The MCP snippet must be reviewed and merged using the IDE's Add MCP Tools configuration.",
            "Custom agents and skills may be preview features; their availability is version-dependent.",
        ]
    return {
        "schema_version": "1", "target": target, "host": host, "surface": surface,
        "host_version": host_version, "os": system, "live_verified": False,
        "evidence_level": "fixture_only", "native_capabilities": native.to_dict(),
        "operations": operations, "limitations": limits, "sources": SOURCES[target],
    }
