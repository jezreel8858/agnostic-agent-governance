"""Mandatory facts for synthetic MCP readings. No SDK or history dependencies."""

INVENTORIES = {"inventory.auto", "inventory.force"}
OBSERVATION = ("source", "available", "coverage", "cached")
VERIFIED = ("PASS", "verified")
INVALID = ("FAIL", "invalid_result")
INSUFFICIENT = ("NOT_VERIFIED", "visibility")


def inventory_evidence(item):
    """An incompatible source or a cached refresh disproves the requested operation."""
    if item.get("source") not in (None, "inventory") or (
        item.get("op") == "inventory.force" and item.get("cached") is True
    ):
        return INVALID
    if (
        item.get("source") is None
        or item.get("available") is not True
        or item.get("coverage") != "complete"
        or item.get("op") in INVENTORIES
        and type(item.get("cached")) is not bool
    ):
        return INSUFFICIENT
    return VERIFIED


def reading(event, identifier, sdk):
    """Classify one paired, in-scope read. Expected denials are handled by the scenario."""
    op = event["op"]
    if op in INVENTORIES:
        return inventory_evidence(event) if event["outcome"] == "ok" else INVALID
    if any(event.get(key) is not None for key in OBSERVATION):
        return INVALID
    if op == "list":
        if sdk:
            allowed = {"empty", "one", "many"}
        elif identifier == "H05" and event["scope"] == "A":
            allowed = {"one"}
        else:
            allowed = {"empty"}
        return VERIFIED if event["outcome"] in allowed else INVALID
    return VERIFIED if event["outcome"] == "ok" else INVALID
