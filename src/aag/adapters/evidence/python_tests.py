"""Structural signals from Python syntax. Never import, evaluate or run a test."""

import ast
from dataclasses import dataclass, field

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SKIP = {"skip", "skipif", "skipIf", "skipUnless", "skipTest", "SkipTest"}
_XFAIL = {"xfail", "expectedFailure"}


def _name(node):
    return getattr(node, "id", getattr(node, "attr", ""))


@dataclass
class Case:
    path: str
    line: int
    name: str
    signature: str
    assertions: int = 0
    specific: int = 0
    parameters: int = 0
    signals: list = field(default_factory=list)


def _case(path, node, owner):
    # Ignore location, name and comments for a move/rename within the selected set.
    name = node.name
    node.name = "test"
    signature = ast.dump(node)
    node.name = name
    case = Case(path, node.lineno, f"{owner}.{name}", signature)
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            case.assertions += 1
            if isinstance(child.test, ast.Compare):
                case.specific += 1
            elif isinstance(child.test, ast.Constant) and child.test.value:
                case.signals.append(("constant_assertion", child.lineno))
        elif isinstance(child, ast.Call):
            method = _name(child.func)
            if method.startswith("assert") or method in {"raises", "fail"}:
                case.assertions += 1
                if method not in {"assertTrue", "assertFalse", "fail"}:
                    case.specific += 1
            if method == "parametrize" and len(child.args) >= 2:
                values = child.args[1]
                if isinstance(values, (ast.List, ast.Tuple)):
                    case.parameters += len(values.elts)
            if method in _SKIP | _XFAIL:
                case.signals.append(("new_skip" if method in _SKIP else "new_xfail", child.lineno))
            if method == "suppress":
                case.signals.append(("failure_suppressed", child.lineno))
        elif isinstance(child, ast.ExceptHandler) and all(
            isinstance(statement, (ast.Pass, ast.Return, ast.Continue)) for statement in child.body
        ):
            case.signals.append(("failure_suppressed", child.lineno))
    for decorator in node.decorator_list:
        if _name(decorator) in _SKIP | _XFAIL:
            case.signals.append(("new_skip" if _name(decorator) in _SKIP else "new_xfail", decorator.lineno))
    return case


def parse_tests(path, text):
    tree = ast.parse(text)
    if sum(1 for _ in ast.walk(tree)) > 20000:
        raise ValueError("AST limit")
    cases, module_signals = [], []
    for item in tree.body:
        owner = item.name if isinstance(item, ast.ClassDef) else ""
        if owner:
            for decorator in item.decorator_list:
                marker = _name(decorator.func if isinstance(decorator, ast.Call) else decorator)
                if marker in _SKIP | _XFAIL:
                    module_signals.append(("new_skip" if marker in _SKIP else "new_xfail", decorator.lineno))
        if isinstance(item, ast.Assign):
            if (any(_name(t) == "__test__" for t in item.targets)
                    and isinstance(item.value, ast.Constant) and item.value.value is False):
                module_signals.append(("collection_disabled", item.lineno))
            if any(_name(t) == "pytestmark" for t in item.targets):
                for marker in ast.walk(item.value):
                    if _name(marker) in _SKIP | _XFAIL:
                        key = "new_skip" if _name(marker) in _SKIP else "new_xfail"
                        module_signals.append((key, marker.lineno))
        if isinstance(item, ast.Expr) and isinstance(item.value, ast.Call):
            if _name(item.value.func) in _SKIP:
                module_signals.append(("new_skip", item.lineno))
        for node in item.body if owner else [item]:
            if isinstance(node, _DEFINITIONS) and node.name.startswith("test"):
                cases.append(_case(path, node, owner))
    return cases, module_signals
