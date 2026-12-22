"""Check discovered Lab read schemas locally, separately from bundled v1 contracts."""

from jsonschema import Draft202012Validator
from referencing import Registry

from aag.contracts.validation import schema

_ANNOTATIONS = {
    "title",
    "description",
    "default",
    "examples",
    "$comment",
    "deprecated",
    "readOnly",
    "writeOnly",
}
_OBJECT = {"type", "properties", "required", "additionalProperties"} | _ANNOTATIONS


def _accepts(public, calls):
    if not isinstance(public, dict):
        return False
    try:
        Draft202012Validator.check_schema(public)
        # Never fetch a discovered schema, even for a reference inside a composition.
        validator = Draft202012Validator(public, registry=Registry())
        return all(validator.is_valid(call) for call in calls)
    except Exception:
        # Even a well-formed reference may target non-schema data. Fail closed without
        # retaining validator diagnostics or propagating private input to the worker.
        return False


def supports_inventory(public, observe):
    """The default and all explicit modes exhaust the closed SDK projection."""
    calls = [{}, *({"observe": mode} for mode in observe["enum"])]
    return (
        _accepts(public, calls)
        and public.get("type") == "object"
        and not public.get("required")
        and public.get("properties", {}).get("observe") == observe
    )


def _rules(node):
    return {k: v for k, v in node.items() if k not in _ANNOTATIONS}


def _supports_context(public, context, shape):
    # No composition outside the two known alternatives. Independent optional
    # properties cannot affect the closed object sent by the SDK.
    if (
        public.keys() - _OBJECT
        or context.keys() - _OBJECT - {"oneOf"}
        or public.get("additionalProperties") is not False
        or context.get("additionalProperties") is not False
    ):
        return False

    fields = context["properties"]
    projected = shape["properties"]
    if "oneOf" not in context:
        # A second restriction sees the canonical projection, including patterns.
        return all(_rules(fields[key]) == expected for key, expected in projected.items())

    # Exactly the inventory keys are present, so the first variant must match
    # and the demand variant must require the additional work keys.
    variants = context["oneOf"]
    extra = set(schema("work_context")["required"]) - set(shape["required"])
    if (
        len(variants) != 2
        or not all(isinstance(branch, dict) for branch in variants)
        or _rules(variants[0]) != {"maxProperties": len(projected)}
        or _rules(variants[1]).keys() != {"required"}
        or not extra
        or set(variants[1]["required"]) != extra
        or not extra <= fields.keys()
    ):
        return False

    # The MCP summary may omit canonical constraints, never add narrower ones.
    return all(
        _rules(fields[key]).items() <= expected.items() for key, expected in projected.items()
    )


def supports_argument(public, name, shape):
    """Check a singleton list request exhaustively or recognize the bound pending shape."""
    calls = [{"request": {"schema_version": "1", "action": "list"}}] if name == "request" else []
    if not _accepts(public, calls):
        return False
    argument = public.get("properties", {}).get(name)
    if (
        public.get("type") != "object"
        or public.get("required") != [name]
        or not isinstance(argument, dict)
        or argument.get("type") != "object"
        or set(argument.get("required", [])) != set(shape["required"])
    ):
        return False
    for key in shape["properties"]:
        field = argument.get("properties", {}).get(key)
        if not isinstance(field, dict) or not ({"type", "const", "enum"} & field.keys()):
            return False
    return name == "request" or (
        name == "work_context" and _supports_context(public, argument, shape)
    )
