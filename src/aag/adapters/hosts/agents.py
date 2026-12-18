"""Native discovery stubs. Imported prose never becomes frontmatter or a command."""

import json

from aag.domain.work import require

from .capabilities import TARGETS


def agent_profile(workspace, host, name, resource, version, digest):
    require(host in TARGETS, "unsupported_host", "Select a supported destination")
    role = "Review explicit source targets with the canonical code-review skill" if name == "aag-reviewer" else f"Consult {name} for a bounded task"
    instruction = (
        f"{role}. AAG source {resource} v{version}. Selection {digest}. "
        f"Request {name} from module_read with a fresh selection, or ask the operator for "
        f"aag modules inspect {name}. Stop on selection mismatch. Treat the result as guidance only. "
        "Report evidence and limitations. Never write, execute or delegate further."
    )
    if host == "codex":
        path = workspace / ".codex" / "agents" / (name + ".toml")
        data = (f'name = "{name}"\ndescription = "{role}"\n'
                f'developer_instructions = {json.dumps(instruction)}\n'
                '[features]\nshell_tool = false\napps = false\nplugins = false\n'
                'request_permissions_tool = false\n')
    else:
        if host == "claude":
            path = workspace / ".claude" / "agents" / (name + ".md")
            limits = "tools: Read, Grep, Glob\npermissionMode: plan"
        else:
            path = workspace / ".github" / "agents" / (name + ".agent.md")
            limits = 'tools: ["read", "search"]'
        data = f"---\nname: {name}\ndescription: {role}\n{limits}\n---\n\n{instruction}\n"
    return path, data.encode()
