"""Check discovered Lab read schemas locally, separately from bundled v1 contracts."""

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable


def supports_argument(public, name, shape, example):
    """Check the bound envelope and the minimal call, including public oneOf rules."""
    if not isinstance(public, dict):
        return False
    try:
        Draft202012Validator.check_schema(public)
        # An empty registry permits local references only. Never fetch a discovered schema.
        validator = Draft202012Validator(public, registry=Registry())
        if not validator.is_valid({name: example}):
            return False
    except (SchemaError, Unresolvable, RecursionError, TypeError, ValueError):
        return False

    argument = public.get("properties", {}).get(name)
    if (
        public.get("type") != "object"
        or public.get("required") != [name]
        or not isinstance(argument, dict)
        or argument.get("type") != "object"
        or set(argument.get("required", [])) != set(shape["required"])
        or not shape["properties"].keys() <= argument.get("properties", {}).keys()
    ):
        return False

    # list has a single valid request. Inventory values vary across projects and windows.
    # The public context summary can omit canonical constraints, never add narrower ones.
    for key, expected in shape["properties"].items():
        field = argument["properties"][key]
        if not isinstance(field, dict) or not ({"type", "const", "enum"} & field.keys()):
            return False
        if name == "work_context" and any(
            rule not in expected or expected[rule] != value
            for rule, value in field.items()
            if rule not in {"title", "description", "default", "examples"}
        ):
            return False
    return True
