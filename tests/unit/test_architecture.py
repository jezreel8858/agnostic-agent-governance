"""Static import boundaries for the installed package, including local imports."""

import ast
import sys
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

import pytest

_SOURCE = Path(__file__).resolve().parents[2] / "src"
_DOMAIN_STDLIB = {"__future__", "dataclasses", "hashlib", "json", "math", "re", "typing"}
_CORE = ("aag.domain", "aag.contracts")
_ALLOWED = {
    "aag.__main__": ("aag.interfaces.cli",),
    "aag.domain": ("aag.domain",),
    "aag.contracts": _CORE + ("jsonschema", "referencing"),
    "aag.packs": _CORE + ("aag.packs",),
    "aag.adapters": _CORE + ("aag.adapters", "aag.packs"),
    "aag.interfaces": (
        "aag.interfaces", "aag.application.service", "aag.contracts",
        "aag.domain.errors", "aag.domain.models", "aag.domain.tasks.MAX_PROPOSAL_REVISION",
    ),
    # Coordinators can use shared operations but cannot import one another or the facade.
    "aag.application": _CORE + ("aag.application.operations",),
    "aag.application.operations": _CORE,
    "aag.application.project": ("aag.domain", "aag.adapters.evidence.filesystem", "yaml"),
    "aag.application.service": _CORE + ("aag.application", "aag.adapters", "aag.packs"),
}
_ALLOWED["aag.interfaces.mcp"] = _ALLOWED["aag.interfaces"] + ("mcp", "pydantic")
_ALLOWED["aag.adapters.lab.transport"] = _ALLOWED["aag.adapters"] + ("mcp",)
_ALLOWED["aag.adapters.jira.transport"] = _ALLOWED["aag.adapters"] + ("mcp", "jsonschema")
for provider, sdk in (("copilot", "copilot"), ("codex", "openai_codex"), ("claude", "claude_agent_sdk")):
    _ALLOWED[f"aag.adapters.lab.{provider}"] = _ALLOWED["aag.adapters"] + (sdk,)
_ALLOWED["aag.adapters.knowledge.notebooklm"] = _ALLOWED["aag.adapters"] + ("mcp", "httpx")
_ALLOWED["aag.adapters.storage.paths"] = _ALLOWED["aag.adapters"] + ("platformdirs",)
_ALLOWED["aag.adapters.discovery.descriptor"] = _ALLOWED["aag.adapters"] + ("yaml",)
_ALLOWED["aag.adapters.discovery.jetbrains"] = _ALLOWED["aag.adapters"] + ("mcp", "httpx")


def _allowed(source, target, type_only):
    layer = ".".join(source.split(".")[:2])
    root = target.split(".")[0]
    if root in sys.stdlib_module_names:
        return layer != "aag.domain" or root in _DOMAIN_STDLIB
    if (type_only and source in {"aag.application.operations", "aag.application.tasks", "aag.application.plans"}
            and target == "aag.adapters.storage.sqlite.RunStore"):
        return True
    allowed = _ALLOWED.get(source, _ALLOWED.get(layer, ()))
    return any(target == name or target.startswith(name + ".") for name in allowed)


def _imports(code, package):
    tree = ast.parse(code)
    guards = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            guards.update(f"{a.asname or a.name}.TYPE_CHECKING" for a in node.names
                          if a.name == "typing")
        elif isinstance(node, ast.ImportFrom) and node.module == "typing" and not node.level:
            guards.update(a.asname or a.name for a in node.names if a.name == "TYPE_CHECKING")
    # An else, try or function body is a runtime edge unless itself explicitly guarded.
    type_only = {
        node
        for guard in ast.walk(tree)
        if isinstance(guard, ast.If) and ast.unparse(guard.test) in guards
        for statement in guard.body
        for node in ast.walk(statement)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, alias.name, node in type_only
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield node.lineno, base, f"{base}.{alias.name}", node in type_only


def _inspect(sources):
    graph = {key.removesuffix(".__init__"): set() for key in sources}
    violations = []
    for key, code in sources.items():
        source = key.removesuffix(".__init__")
        package = key.rpartition(".")[0]
        for line, base, target, type_only in _imports(code, package):
            if not _allowed(source, target, type_only):
                violations.append(f"{source}:{line} -> {target}")
            if type_only:
                continue
            # 'from pkg import module' loads the module and any enclosing package initializers.
            module = target if target in graph else base
            if module in graph:
                graph[source].add(module)
            parent = module.rpartition(".")[0]
            while parent and not (source == parent or source.startswith(parent + ".")):
                if parent in graph:
                    graph[source].add(parent)
                parent = parent.rpartition(".")[0]
    return violations, graph


def test_production_import_boundaries_and_runtime_cycles():
    sources = {
        ".".join(path.relative_to(_SOURCE).with_suffix("").parts): path.read_text(encoding="utf-8")
        for path in (_SOURCE / "aag").rglob("*.py")
    }
    violations, graph = _inspect(sources)
    assert not violations, "\n".join(violations)
    TopologicalSorter(graph).prepare()


@pytest.mark.parametrize("module,code", [
    ("domain.policy", "from ..application import service"),
    ("domain.policy", "import pathlib"),
    ("domain.policy", "import some_provider_sdk"),
    ("adapters.hosts.events", "from ...interfaces.cli import main"),
    ("adapters.execution.local", "import aag.application.operations"),
    ("interfaces.cli", "def doctor():\n    from ..adapters.execution import local"),
    ("interfaces.lab", "import copilot"),
    ("application.lab", "from openai_codex import Codex"),
    ("adapters.lab.transport", "import claude_agent_sdk"),
    ("adapters.lab.claude", "import copilot"),
    ("domain.lab", "import openai_codex"),
    ("interfaces.mcp", "from ..application.tasks import BoundedChange"),
    ("application.consultations", "from ..adapters.knowledge.notebooklm import NotebookLMClient"),
    ("application.consultations", "from ..adapters.evidence.sync import resolve_sources"),
    ("application.consultations", "from ..adapters.knowledge.config import load_connection"),
    ("application.consultations", "from .service import GovernanceService"),
    ("application.consultations", "from .tasks import BoundedChange"),
    ("application.operations", "from .consultations import Consultations"),
    ("application.operations", "import aag.adapters.knowledge.notebooklm"),
    ("domain.knowledge", "from ..adapters.evidence.sync import verify_citations"),
    ("adapters.knowledge.notebooklm", "import aag.application.consultations"),
    ("application.operations", "from . import tasks"),
    ("application.operations", "from .project import load_project"),
    ("application.tasks", "import aag.application.consultations as other"),
    ("application.plans", "from .tasks import BoundedChange"),
    ("application.plans", "from .service import GovernanceService"),
    ("application.ecosystem_plans", "from .service import Ecosystem"),
    ("application.ecosystem_plans", "from .plans import Plans"),
    ("application.ecosystem_plans", "from ..adapters.storage.sqlite import RunStore"),
    ("adapters.storage.ecosystems", "from ...application.service import GovernanceService"),
    ("interfaces.mcp", "from ..adapters.storage.ecosystems import Registry"),
    ("application.plans", "from aag.adapters.storage.sqlite import RunStore"),
    ("application.tasks", "from .plans import Plans"),
    ("domain.plans", "from ..adapters.evidence.manifest import observe_manifest"),
    ("application.tasks", "from aag.adapters.storage.sqlite import RunStore"),
    ("application.tasks", "from typing import TYPE_CHECKING\n"
                          "if TYPE_CHECKING:\n    from .service import GovernanceService"),
    ("application.tasks", "from typing import TYPE_CHECKING as TC\n"
                          "if TC:\n    from ..adapters.storage.sqlite import AnotherClass"),
    ("application.tasks", "from mcp import ClientSession"),
])
def test_rejects_reverse_dependencies_and_provider_imports(module, code):
    violations, _ = _inspect({"aag." + module: code})
    assert len(violations) == 1


@pytest.mark.parametrize("guard", [
    "import typing\nif typing.TYPE_CHECKING:",
    "from typing import TYPE_CHECKING as TC\nif TC:",
])
def test_only_runtime_imports_close_cycles_even_inside_functions_and_packages(guard):
    sources = {
        "aag.domain.first": "def f():\n    from .second.values import value",
        "aag.domain.second.__init__": "from . import nested",
        "aag.domain.second.values": "value = 1",
        "aag.domain.second.nested": guard + "\n    from .. import first",
    }
    violations, graph = _inspect(sources)
    assert not violations
    TopologicalSorter(graph).prepare()
    sources["aag.domain.second.nested"] += "\nelse:\n    from .. import first"
    with pytest.raises(CycleError):
        TopologicalSorter(_inspect(sources)[1]).prepare()
