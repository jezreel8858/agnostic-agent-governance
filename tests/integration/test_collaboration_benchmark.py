"""Audit the offline collaboration benchmark without installing hooks in pytest."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).resolve().parents[2] / "benchmarks"


def test_engineering_control_adds_a_caller_without_changing_the_base(tmp_path):
    control = json.loads((BENCHMARKS / "engineering-controls.json").read_bytes())
    assert control["base"] == "collaboration-corpus.json"
    base = json.loads((BENCHMARKS / control["base"]).read_bytes())["fixture"]
    assert set(base) == {"cache.py"}
    assert set(control["files"]) == {"consumer.py", "examples.py", "README.md"}
    files = base | control["files"]
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    readme = files["README.md"]
    assert readme.count("expiração") == 1
    assert re.findall(r"\]\(([^)]+)\)", readme) == ["cache.py", "consumer.py"]
    # Run the local fixture apart from the test process and the checkout's import path.
    probe = """
import sys
sys.path.insert(0, ".")
import cache, consumer, examples
assert examples.lookup({"k": 3}, "k") == 3
assert consumer.lookup is cache.lookup
assert not isinstance(consumer.Snapshot([]), dict)
for key, now, expected in [("k", 2, 5), ("k", 3, 5), ("k", 4, None), ("other", 3, None)]:
    pairs = [("k", (5, 3))]
    assert consumer.read(pairs, key, now) == cache.lookup(dict(pairs), key, now) == expected
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", probe], cwd=tmp_path, check=True, timeout=15)


# Synthetic events only. The subprocess below collects the real CPython trace.
ROOT = Path(__file__).resolve().parent / "espaço #1 100%"
WORKSPACE = ROOT / "projects" / "selected"
OTHER = ROOT / "projects" / "other"
DATABASE = ROOT / "runtime" / "selected" / "state.sqlite3"
OTHER_DATABASE = ROOT / "runtime" / "other" / "state.sqlite3"
TRACE = [
    ("open", str(OTHER / ".aag" / "project.yaml")),
    ("open", str(WORKSPACE / ".aag" / "project.yaml")),
    ("sqlite3.connect", str(DATABASE)),
    ("sqlite3.connect", DATABASE.as_uri() + "?mode=ro"),
    ("open", str(WORKSPACE / "cache.py")),
]


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    from collaboration import audit_access

    def check(events):
        return audit_access(
            events, WORKSPACE, DATABASE, after_discovery=1, before_service=2, before_operation=3,
        )

    return check


def test_only_expected_path_and_read_only_uri_share_one_identity(audit):
    assert audit(TRACE) == {"distinct_databases": 1, "distinct_source_files": 1}


@pytest.mark.parametrize("connection", [
    str(OTHER_DATABASE),
    OTHER_DATABASE.as_uri() + "?mode=ro",
    DATABASE.as_uri(),
    DATABASE.as_uri() + "?mode=rw",
    DATABASE.as_uri() + "?mode=ro&immutable=1",
    str(DATABASE) + "?mode=ro",
])
def test_rejects_unexpected_connection_even_with_valid_access(audit, connection):
    with pytest.raises(ValueError, match="Unexpected SQLite connection"):
        audit([*TRACE, ("sqlite3.connect", connection)])


@pytest.mark.parametrize("connection", [str(DATABASE), DATABASE.as_uri() + "?mode=ro"])
def test_rejects_premature_connection(audit, connection):
    with pytest.raises(ValueError, match="Premature database access"):
        audit([TRACE[0], ("sqlite3.connect", connection), *TRACE[1:]])


@pytest.mark.parametrize("event, path", [
    ("os.scandir", WORKSPACE.parent),
    ("os.listdir", WORKSPACE),
    ("open", OTHER / "cache.py"),
    ("open", OTHER / ".aag" / "project.yaml"),
])
def test_rejects_scans_and_other_projects_after_discovery(audit, event, path):
    with pytest.raises(ValueError, match="Project scan or unrelated project access"):
        audit([*TRACE, (event, str(path))])


def test_rejects_premature_source_access(audit):
    with pytest.raises(ValueError, match="Source access before preparing a read"):
        audit([*TRACE[:2], TRACE[-1], *TRACE[2:]])


@pytest.mark.parametrize("events", [
    [*TRACE, ("open", str(WORKSPACE / "extra.py"))],
    TRACE[:-1],  # Missing source.
    [*TRACE[:2], TRACE[1], TRACE[-1]],  # Missing database.
])
def test_requires_selected_database_and_exclusive_source(events, audit):
    with pytest.raises(ValueError, match="Expected only the selected database and source file"):
        audit(events)


def test_ecosystem_access_with_escaped_paths(tmp_path):
    root = tmp_path / "espaço #1 100%"
    root.mkdir()
    result = subprocess.run(
        [sys.executable, str(BENCHMARKS / "collaboration.py"), "--samples", "1",
         "--temp-dir", str(root)],
        check=True, stdout=subprocess.PIPE, timeout=90,
    )
    assert json.loads(result.stdout)["ecosystems"]["access_checks"] == [
        {"projects": size, "distinct_databases": 1, "distinct_source_files": 1}
        for size in (1, 10, 32)
    ]
