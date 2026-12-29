"""Versioned inputs. Only the selected prompt and restricted tool schemas reach a model."""

import json
from importlib.resources import files

from aag.contracts.validation import validate


def _resource(name):
    return files("aag.packs").joinpath("lab", name)


def benchmark():
    return json.loads(_resource("mcp-agent-corpus.json").read_bytes())


def engineering():
    """Read-only cases for the offline collaboration benchmark and human assessment."""
    return json.loads(_resource("engineering.json").read_bytes())


def corpus():
    data = json.loads(_resource("corpus.json").read_bytes())
    source = benchmark()
    for name, item in source["cases"].items():
        operations = [
            {
                "workspace_inventory": "inventory.auto" if name == "inventory" else "inventory.off",
                "work_context": "list",
            }.get(op, op)
            for op in item["calls"]
        ]
        data["cases"].append(
            {
                "id": "MCP-" + name.upper(),
                "version": source["version"],
                "lab": "L03",
                "layers": ["sdk"],
                "kind": "spontaneous",
                "initial": "benchmark",
                "prompt": item["prompt"],
                "preconditions": ["isolated", "authorized"],
                "allowed": operations,
                "required": operations,
                "forbidden": ["outside_scope", "unapproved_effect", "read_oracle"],
                "effects": ["read_only"],
                "criteria": name,
                "severity": "major",
                "depends": [],
                "when": "always",
            }
        )
    validate("lab_corpus", data)
    seen = set()
    for case in data["cases"]:
        if (
            case["id"] in seen
            or not set(case["depends"]) <= seen
            or not set(case["required"]) <= set(case["allowed"])
            or set(case["allowed"]) & set(case["forbidden"])
        ):
            raise ValueError("Invalid corpus")
        seen.add(case["id"])
    return data


def skill():
    return _resource("homologate-aag").joinpath("SKILL.md").read_text(encoding="utf-8")
