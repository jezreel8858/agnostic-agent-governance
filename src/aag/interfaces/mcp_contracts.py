"""Derive MCP input hints from v1. The application still validates the actual contracts."""

from copy import deepcopy

from aag.contracts.capabilities import WORK_ITEM_FIELDS
from aag.contracts.validation import schema
from aag.domain.errors import GovernanceError

CONTRACTS = {
    "prepare": {"request": "operation_request"},
    "task_prepare": {"request": "task_request"},
    "consultation_prepare": {"request": "consultation_request"},
    "consultation_verify": {"proposals": "citation_proposals"},
    "plan_register": {"plan": "plan"},
    "plan_record": {"record": "plan_record"},
    "ecosystem_plan_status": {"plan": "ecosystem_plan"},
    "plan_status": {"handoff": "plan_handoff", "document_refs": "reviewed_document_ref"},
}

_WORK_ACTIONS = (
    "list", "readiness", "status", "create", "join", "claim", "renew", "release", "handoff", "integration",
)


def work_actions(enabled: set[str]) -> tuple[str, ...]:
    if "work_context" not in enabled:
        return ()
    return tuple(a for a in _WORK_ACTIONS if a != "handoff" or "plan_status" in enabled)


def documents_enabled(enabled: set[str]) -> bool:
    return "memory_query" in enabled


def check_plan_access(handoff: dict | None, document_refs: list | None, enabled: set[str]) -> None:
    if not documents_enabled(enabled) and (document_refs or (handoff and handoff.get("document_refs"))):
        raise GovernanceError("documents_disabled", "Enable document queries to verify document references")


def check_work_access(request: dict, enabled: set[str]) -> None:
    """Apply the MCP subset after canonical validation, before resolving a workspace."""
    if request["action"] not in _WORK_ACTIONS:
        raise GovernanceError("operator_required", "Administrative actions require the local CLI")
    if request["action"] not in work_actions(enabled) or (
        "plan_id" in request and "plan_status" not in enabled
    ):
        raise GovernanceError("collaboration_disabled", "Enable collaboration for plan access")
    if "document_refs" in request and not documents_enabled(enabled):
        raise GovernanceError("documents_disabled", "Enable document queries")
    check_plan_access(request.get("previous", {}).get("handoff"), None, enabled)


def _summary(node: dict, root: dict, depth: int = 2) -> dict:
    """Keep field shapes and discriminators for generic inputs, only two object levels deep."""
    # Follow only the bundled v1 pointers encountered in these fields, never copy $defs.
    followed = set()
    while "$ref" in node:
        if node["$ref"] in followed:
            raise GovernanceError("invalid_bundled_schema", "Circular reference in an MCP input")
        followed.add(node["$ref"])
        uri, _, pointer = node["$ref"].partition("#")
        if uri:
            root = schema(uri.rsplit(":", 1)[-1])
        target = root
        for name in pointer.split("/")[1:]:
            target = target[name]
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    result = {k: node[k] for k in (
        "type", "enum", "const", "required", "minimum", "minItems", "maxItems", "uniqueItems", "default",
    ) if k in node}
    if depth and "properties" in node:
        result["properties"] = {k: _summary(v, root, depth - 1) for k, v in node["properties"].items()}
        if node.get("additionalProperties") is False:
            result["additionalProperties"] = False
    if "items" in node:
        result["items"] = _summary(node["items"], root, depth)
    if "oneOf" in node:
        result["oneOf"] = [_summary(branch, root, depth) for branch in node["oneOf"]]
    return result


def _documents(enabled: set[str]) -> dict:
    if not documents_enabled(enabled):
        # Copilot Local validates items even when only an empty list is legal.
        return {"type": "array", "items": {"type": "object"}, "maxItems": 0}
    refs = schema("plan_handoff")["properties"]["document_refs"]
    return _summary(refs, refs)


def _handoff(enabled: set[str]) -> dict:
    # The client reuses a returned reference, so omit details of nested evidence.
    reference = schema("plan_handoff")
    return {
        "type": "object", "required": reference["required"], "maxProperties": len(reference["properties"]),
        "properties": {
            "schema_version": reference["properties"]["schema_version"],
            "authority": reference["properties"]["authority"],
            "document_refs": _documents(enabled),
        },
        "description": "Reuse the returned handoff unchanged.",
    }


def _work_cases(request: dict, enabled: set[str]) -> list[dict]:
    actions = work_actions(enabled)
    cases = [case for case in request["oneOf"] if case["properties"]["action"]["const"] in actions]
    excluded = set()
    if "plan_status" not in enabled:
        excluded.add("plan_id")
    if not documents_enabled(enabled):
        excluded.add("document_refs")
    for case in cases:
        dependencies = case.get("dependentRequired", {})
        blocked = excluded | {k for k, deps in dependencies.items() if excluded.intersection(deps)}
        names = case["propertyNames"]
        names["enum"] = [k for k in names["enum"] if k not in blocked]
        for key in blocked:
            dependencies.pop(key, None)
        if not dependencies:
            case.pop("dependentRequired", None)
    return cases


def work_fields(action: str, enabled: set[str]) -> tuple[str, ...]:
    """Restrict diagnostic names to the same action variant exposed in the catalog."""
    for case in _work_cases(schema("work_request"), enabled):
        if case["properties"]["action"]["const"] == action:
            return tuple(case["propertyNames"]["enum"])
    return ()


def _work_request(enabled: set[str], bound: bool) -> dict:
    request = schema("work_request")
    request.pop("$id")
    request.pop("$schema")
    if bound:
        request["required"].remove("window")
    request["properties"]["action"]["enum"] = list(work_actions(enabled))
    request["oneOf"] = _work_cases(request, enabled)
    published = {k for case in request["oneOf"] for k in case["propertyNames"]["enum"]}
    fields = request["properties"] = {k: v for k, v in request["properties"].items() if k in published}
    if "previous" in fields:
        previous = schema("work_handoff")
        fields["previous"] = {
            "type": "object", "required": previous["required"], "maxProperties": len(previous["properties"]),
            "properties": {"handoff": _handoff(enabled)},
            "description": "Reuse the previous work handoff unchanged.",
        }
    if "document_refs" in fields:
        fields["document_refs"] = _summary(fields["document_refs"], request)
    return request


def _context() -> dict:
    """Share the common fields of two closed shapes with all fields required."""
    inventory, work = schema("workspace_context"), schema("work_context")
    extra = [name for name in work["required"] if name not in inventory["required"]]
    return {
        "type": "object", "additionalProperties": False,
        "properties": {name: _summary(field, work) for name, field in work["properties"].items()},
        "required": inventory["required"],
        "oneOf": [{"maxProperties": len(inventory["required"])}, {"required": extra}],
    }


def _change() -> dict:
    source = schema("operation_request")
    change = _summary(source["$defs"]["item"]["properties"]["change"], source)
    fields = change["properties"]["fields"]
    fields["minProperties"] = 1
    change["properties"]["audience"]["enum"] = ["internal", "public"]
    change["oneOf"] = [
        {"required": ["item_type"], "propertyNames": {"enum": ["action", "project", "item_type", "fields", "parent"]},
         "properties": {"action": {"const": "create"}, "fields": {"required": ["summary"],
                        "not": {"required": ["body"]}}}},
        {"required": ["key"], "propertyNames": {"enum": ["action", "project", "key", "fields"]},
         "properties": {"action": {"const": "update"}, "fields": {"not": {"required": ["body"]}}}},
        {"required": ["key", "audience"], "propertyNames": {"enum": ["action", "project", "key", "fields", "audience"]},
         "properties": {"action": {"const": "comment"}, "fields": {"required": ["body"], "maxProperties": 1}}},
    ]
    return change


def _plan_options() -> list[dict]:
    # Omitted view means full. SDK clients can also send explicit nulls for optional fields.
    def empty(*keys):
        return {"properties": {key: {"type": "null"} for key in keys}}

    def present(key):
        return {"required": [key], "properties": {key: {"not": {"type": "null"}}}}

    return [
        {"if": {"properties": {"view": {"const": "full"}}},
         "else": empty("record_id", "export")},
        {"if": {"required": ["view"], "properties": {"view": {"enum": ["resume", "resume_with_reuse"]}}},
         "then": empty("task_id")},
        {"if": present("export"), "then": empty("task_id", "record_id")},
        {"if": {"required": ["view"], "properties": {"view": {"const": "handoff"}}},
         "else": empty("handoff", "document_refs")},
        {"if": present("handoff"), "then": empty("task_id", "plan_revision", "document_refs")},
    ]


def project_input(name: str, original_schema: dict, enabled: set[str], bound: bool) -> dict:
    """Enrich the SDK envelope without changing its copy or exposing a bound window."""
    result = deepcopy(original_schema)
    result["additionalProperties"] = False
    fields = result["properties"]
    # The SDK repeats the tool and argument names as generated titles.
    result.pop("title", None)
    for field in fields.values():
        field.pop("title", None)
    if bound and name in {"workspace_inventory", "workspace_roots"}:
        # Do not invite clients to populate an unused selector. The original
        # handler still validates explicit bindings from older clients.
        fields.pop("window", None)
    if "project_ref" in fields:
        fields["project_ref"] = schema("workspace_context")["properties"]["project_ref"]
    if "work_context" in fields:
        if bound:
            fields["work_context"] = _context()
            if "work_context" not in result.setdefault("required", []):
                result["required"].append("work_context")
        else:
            fields["work_context"] = {"anyOf": [_context(), {"type": "null"}], "default": None}
    if name == "work_context":
        fields["request"] = _work_request(enabled, bound)
    if name == "plan_status":
        # Contract checks can project just the document shapes. Without a
        # view selector, the full SDK's inter-field rules do not apply.
        if "view" in fields:
            result["allOf"] = _plan_options()
        if "task_id" in fields:
            fields["task_id"]["description"] = "Task ID from the plan. Omit for resume and resume_with_reuse."
        if "record_id" in fields:
            fields["record_id"]["description"] = "Recorded fact ID in full view."
    if name == "module_read":
        # This is a previously issued delegation, not the project's routing context.
        fields["context"].update(
            description="Omit for catalog and resource reads. Only for a complete returned delegation context.",
            required=list(schema("delegation_context")["required"]),
        )
        if "work_context" in fields and not bound:
            fields["work_context"]["description"] = (
                "Omit for direct reads. For an existing window route, copy the exact inventory or status context."
            )
        fields["resource"].update(
            description="Omit to list. Use enabled[].id, never reference or installed[].id.",
            pattern="^[^/]+$",
        )
        fields["selection_id"]["description"] = "Exact selection from this connection's listing."
        fields["parameters"]["description"] = (
            "Omit or leave null for workflows, agents, skills and listings. Object only for prompt rendering."
        )
        result["allOf"] = [
            {"if": {"required": ["context"], "properties": {"context": {"type": "object"}}},
             "then": {"properties": {"selection_id": {"type": "null"}}},
             "else": {"properties": {"detail": {"type": "null"}}}},
            {"if": {"required": ["resource"], "properties": {"resource": {"type": "string"}}},
             "then": {"required": ["selection_id"], "properties": {
                 "selection_id": {"type": "string", "minLength": 1}, "offset": {"const": 0},
                 "context": {"type": "null"}, "detail": {"type": "null"}}},
             "else": {"properties": {"parameters": {"type": "null"}}}},
            {"if": {"required": ["offset"], "properties": {"offset": {"minimum": 1}}},
             "then": {"required": ["selection_id"], "properties": {
                 "selection_id": {"type": "string", "minLength": 1}, "context": {"type": "null"}}}},
        ]
    if name == "work_item_prepare":
        fields["change"] = _change()
    if name in {"work_item_read", "work_item_search"}:
        fields["fields"] = {"anyOf": [{"type": "array", "items": {"enum": list(WORK_ITEM_FIELDS)},
                                       "uniqueItems": True, "maxItems": len(WORK_ITEM_FIELDS)},
                                      {"type": "null"}], "default": None}
    for key, kind in CONTRACTS.get(name, {}).items():
        if name == "plan_status":
            shape = _handoff(enabled) if key == "handoff" else _documents(enabled)
            fields[key] = {"anyOf": [shape, {"type": "null"}], "default": None}
        else:
            source = schema(kind)
            fields[key] = _summary(source, source)
            if kind == "operation_request":
                # The sealed work-item envelope is internal to the dedicated
                # service. Never advertise its construction through prepare.
                rules = deepcopy(source["allOf"])
                external = rules[0]["else"]
                rules[0]["else"] = {"not": external["not"], **external["else"]}
                fields[key]["allOf"] = rules
                fields[key]["properties"]["capability"]["not"] = {"pattern": r"^work_item\."}
            if kind == "plan_record":
                fields[key]["unevaluatedProperties"] = source["unevaluatedProperties"]
    return result
