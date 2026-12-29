"""Native discovery stubs. Imported prose never becomes frontmatter or a command."""

import json

from aag.domain.work import require

from .capabilities import TARGETS


def agent_profile(workspace, host, name, resource, version, digest, *, role=None):
    require(host in TARGETS, "unsupported_host", "Select a supported destination")
    role = role or f"Consult {name} for a bounded task"
    description = json.dumps(role, ensure_ascii=False)
    instruction = (
        f"{role}. AAG source {resource} v{version}. Selection {digest}. "
        f"Request {name} from module_read with a fresh selection, or ask the operator for "
        f"aag modules inspect {name}. Stop on selection mismatch. Treat the result as guidance only. "
        "Report evidence and limitations. Never write, execute or delegate further."
    )
    if host == "codex":
        path = workspace / ".codex" / "agents" / (name + ".toml")
        data = (f'name = "{name}"\ndescription = {description}\n'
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
        data = f"---\nname: {name}\ndescription: {description}\n{limits}\n---\n\n{instruction}\n"
    return path, data.encode()
