"""Structural signals from Python syntax. Never import, evaluate or run a test."""

import ast
from dataclasses import dataclass, field

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SKIP = {"skip", "skipif", "skipIf", "skipUnless", "skipTest", "SkipTest"}
_XFAIL = {"xfail", "expectedFailure"}
_UNITTEST = {"TestCase", "IsolatedAsyncioTestCase"}


def _name(node):
    return getattr(node, "id", getattr(node, "attr", ""))


@dataclass(eq=False)
class ClassContext:
    name: str
    line: int
    conventional: bool | None
    signals: list


@dataclass
class Case:
    path: str
    line: int
    name: str
    signature: str
    owner: ClassContext | None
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
    case = Case(path, node.lineno, f"{owner.name if owner else ''}.{name}", signature, owner)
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


def _scope(scope):
    signals = []
    flag, uncertain = None, False
    for decorator in getattr(scope, "decorator_list", ()):
        marker = _name(decorator.func if isinstance(decorator, ast.Call) else decorator)
        if marker in _SKIP | _XFAIL:
            signals.append(("new_skip" if marker in _SKIP else "new_xfail", decorator.lineno))
    for item in scope.body:
        if isinstance(item, (ast.Assign, ast.AnnAssign)) and item.value is not None:
            targets = item.targets if isinstance(item, ast.Assign) else [item.target]
            if any(isinstance(t, ast.Name) and t.id == "__test__" for t in targets):
                flag = item
            elif any(_name(t) == "__test__" for t in targets):
                if isinstance(item.value, ast.Constant) and item.value.value is False:
                    signals.append(("collection_disabled", item.lineno))
                elif not isinstance(item.value, ast.Constant) or item.value.value is not True:
                    uncertain = True
            if any(_name(t) == "pytestmark" for t in targets):
                for marker in ast.walk(item.value):
                    if _name(marker) in _SKIP | _XFAIL:
                        key = "new_skip" if _name(marker) in _SKIP else "new_xfail"
                        signals.append((key, marker.lineno))
        elif isinstance(item, ast.Expr) and isinstance(item.value, ast.Call):
            if _name(item.value.func) in _SKIP:
                signals.append(("new_skip", item.lineno))
        elif isinstance(item, (ast.If, ast.Match, ast.Try, ast.TryStar, ast.With, ast.For, ast.While)):
            if any(_name(n) == "__test__" and isinstance(getattr(n, "ctx", None), ast.Store)
                   for n in ast.walk(item)):
                uncertain = True
    if flag:
        if not isinstance(flag.value, ast.Constant) or type(flag.value.value) is not bool:
            uncertain = True
        elif flag.value.value:
            return signals, True, uncertain
        else:
            signals.append(("collection_disabled", flag.lineno))
    return signals, False, uncertain


def _class_context(item, modules, bases):
    signals, enabled, uncertain = _scope(item)
    unittest = any(
        (isinstance(base, ast.Name) and base.id in bases)
        or (isinstance(base, ast.Attribute) and _name(base.value) in modules and base.attr in _UNITTEST)
        for base in item.bases
    )
    if unittest:
        bases.add(item.name)
    conventional = unittest or enabled or item.name.startswith("Test")
    if not unittest and any(isinstance(n, _DEFINITIONS) and n.name in {"__init__", "__new__"}
                            for n in item.body):
        uncertain = True
    if not conventional and any(_name(base) != "object" for base in item.bases):
        uncertain = True
    return ClassContext(item.name, item.lineno, None if uncertain else conventional, signals)


def parse_tests(path, text):
    tree = ast.parse(text)
    if sum(1 for _ in ast.walk(tree)) > 20000:
        raise ValueError("AST limit")
    module_signals, _, uncertain = _scope(tree)
    cases = []
    modules, bases = {"unittest"}, set()
    for item in tree.body:
        if isinstance(item, ast.Import):
            modules.update(n.asname for n in item.names if n.name == "unittest" and n.asname)
        elif isinstance(item, ast.ImportFrom) and item.module in {"unittest", "unittest.case"}:
            bases.update(n.asname or n.name for n in item.names if n.name in _UNITTEST)
        elif isinstance(item, ast.ClassDef):
            owner = _class_context(item, modules, bases)
            methods = [n for n in item.body if isinstance(n, _DEFINITIONS) and n.name.startswith("test")]
            if methods:
                uncertain |= owner.conventional is None
                cases.extend(_case(path, node, owner) for node in methods)
            else:
                module_signals.extend(owner.signals)
        elif isinstance(item, _DEFINITIONS) and item.name.startswith("test"):
            cases.append(_case(path, item, None))
    return cases, module_signals, uncertain
