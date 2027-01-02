"""Offline Foundation quality contracts."""

import io
import json
import platform
import re
import tomllib
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts import ci, ci_metrics, ci_tests
from scripts.release import save, wheel_name

ROOT = Path(__file__).resolve().parents[2]
CI = yaml.load((ROOT / ".github/workflows/ci.yml").read_text("utf-8"), Loader=yaml.BaseLoader)
JOBS = CI["jobs"]
A, B, C = map(ci.node_hash, "abc")


@pytest.fixture
def run(monkeypatch, tmp_path):
    for key, value in {
        "GITHUB_RUN_ID": "321",
        "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_SHA": "d" * 40,
        "PR_HEAD_SHA": "e" * 40,
        "RUNNER_OS": "Windows",
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        "GITHUB_OUTPUT": str(tmp_path / "out"),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("CI_WHEEL_SHA256", raising=False)
    return tmp_path


def test_complete_selection_preserves_modules_and_new_parameters():
    nodes = [
        "tests/integration/test_modules.py::test_one[café ?::x/y]",
        r"tests\integration\test_modules.py::test_one[space \ other]",
        "tests/unit/test_new.py::test_added[$(echo)]",
        "tests/new/test_automatic.py::test_x",
    ]
    for order in (nodes, nodes[::-1]):
        a, b = (
            [ci.node_hash(n) for n in order if ci_tests.partition(n) == part]
            for part in ("first", "second")
        )
        assert set(a) == set(map(ci.node_hash, nodes[:2]))
        ci.check_union(list(map(ci.node_hash, nodes)), a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ([A], [B]),
        ([A, B], [B, C]),
        ([A, A], [B, C]),
        ([], [A, B, C]),
        ([A], [B, C, ci.node_hash("extra")]),
        ([None], [B, C]),
        ("bad", [C]),
    ],
)
def test_inexact_or_invalid_selection_rejected(a, b):
    with pytest.raises(ValueError):
        ci.check_union([A, B, C], a, b)


def report(node, when="call", outcome="passed", reason="unexpected"):
    return SimpleNamespace(
        nodeid=node,
        when=when,
        outcome=outcome,
        skipped=outcome == "skipped",
        failed=outcome == "failed",
        duration=2.0,
        longrepr=("", 0, f"Skipped: {reason}"),
    )


def test_finished_test_and_sanitized_summary(run):
    proof = ci_tests.Selection("suite")
    node = "tests/unit/test_x.py::test_new[private / |fixture|]"
    proof.collected = [node]
    proof.pytest_runtest_logreport(report(node))
    with pytest.raises(ValueError, match="Incomplete"):
        proof.evidence(0)
    proof.pytest_runtest_logreport(report(node, "teardown"))
    evidence = proof.evidence(0)
    assert evidence["ids"] == [ci.node_hash(node)]
    proof.summary()
    summary = (run / "summary").read_text("utf-8")
    assert "test_x.py" in summary and "1 passed" in summary
    assert "private" not in summary + json.dumps(evidence)
    proof.pytest_runtest_logreport(report(node))
    with pytest.raises(ValueError):
        proof.evidence(0)


def test_bad_collection_and_unexplained_skips_block(run):
    for status in (0, 2):
        proof = ci_tests.Selection("reference")
        proof.collected = ["a"]
        if not status:
            proof.pytest_collectreport(SimpleNamespace(passed=False))
        with pytest.raises(ValueError):
            proof.evidence(status)
    proof = ci_tests.Selection("suite")
    proof.collected = ["a"]
    proof.pytest_runtest_logreport(report("a", "setup", "skipped"))
    proof.pytest_runtest_logreport(report("a", "teardown"))
    with pytest.raises(ValueError):
        proof.evidence(0)
    node = "tests/integration/test_lab_cleanup.py::test_purge[completed]"
    assert ci_tests.allowed_skip(node, "installed SDK simulator", "first", "win32")
    assert not ci_tests.allowed_skip(node, "installed SDK simulator", "installed", "win32")
    assert not ci_tests.allowed_skip(node, "something else", "suite", "win32")


ONBOARDING = "tests/integration/test_onboarding.py::"
PUBLIC_COPY = ONBOARDING + "test_public_copy_needs_receipt_location_and_matching_bytes"
USER_ARGUMENT = ONBOARDING + "test_user_argument_cannot_prove_windows_invocation"
WINDOWS_LAUNCHERS = {
    PUBLIC_COPY + "[pipx]": "Windows console script metadata",
    PUBLIC_COPY + "[uv]": "Windows console script metadata",
    USER_ARGUMENT: "Windows wrapper normalization",
}


@pytest.mark.parametrize(("system", "runner"), [("linux", "Linux"), ("darwin", "macOS")])
def test_posix_suite_records_each_windows_launcher_skip(run, monkeypatch, system, runner):
    monkeypatch.setenv("RUNNER_OS", runner)
    monkeypatch.setattr(ci_tests, "sys", SimpleNamespace(platform=system))
    proof = ci_tests.Selection("suite")
    proof.collected = list(WINDOWS_LAUNCHERS)
    for node, reason in WINDOWS_LAUNCHERS.items():
        proof.pytest_runtest_logreport(report(node, "setup", "skipped", reason))
        proof.pytest_runtest_logreport(report(node, "teardown"))
    evidence = proof.evidence(0)
    assert evidence["ids"] == sorted(map(ci.node_hash, WINDOWS_LAUNCHERS))
    assert evidence["skipped"] == 3
    save(run / "suite.json", evidence)
    assert ci.proof(run, ci.identity(), "suite") == evidence


def test_launcher_skip_requires_exact_case_platform_group_and_reason():
    allowed = ci_tests.allowed_skip
    for node, reason in WINDOWS_LAUNCHERS.items():
        for group in ("suite", "first", "second"):
            assert not allowed(node, reason, group, "win32")
        for group in ("first", "second", "reference", "installed", "smoke", "codex"):
            assert not allowed(node, reason, group, "linux")
        assert not allowed(node, reason, "suite", "freebsd")
        assert not allowed(node, reason + "!", "suite", "linux")
        assert not allowed(node.replace("integration", "unit"), reason, "suite", "darwin")
        similar = node.replace("test_onboarding.py", "test_onboarding_extra.py")
        assert not allowed(similar, reason, "suite", "linux")
        assert not allowed(node + "[extra]", reason, "suite", "linux")
    for node in (PUBLIC_COPY, PUBLIC_COPY + "[pip]", ONBOARDING + "test_unknown"):
        assert not allowed(node, "Windows console script metadata", "suite", "linux")
    alias = ONBOARDING + "test_windows_alias_paths_share_the_reviewed_plan"
    assert allowed(alias, "Native Windows paths", "suite", "darwin")
    assert not allowed(alias, "Native Windows paths", "second", "win32")


@pytest.mark.parametrize(("node", "reason"), [
    ("tests/integration/test_mcp_windows.py::test_encoded_drive_roots_are_local_and_decoded_once",
     "Windows file URI drive syntax"),
    ("tests/integration/test_tasks.py::test_preflight_windows_search_includes_parent_and_system_without_path",
     "Windows process search"),
])
def test_native_windows_skips_are_bound_to_the_exact_suite_and_reason(node, reason):
    for system in ("linux", "darwin"):
        assert ci_tests.allowed_skip(node, reason, "suite", system)
        assert not ci_tests.allowed_skip(node + "[extra]", reason, "suite", system)
        assert not ci_tests.allowed_skip(node, reason + "!", "suite", system)
        for group in ("first", "second", "reference", "smoke", "installed"):
            assert not ci_tests.allowed_skip(node, reason, group, system)
    for group in ("suite", "first", "second"):
        assert not ci_tests.allowed_skip(node, reason, group, "win32")
    assert not ci_tests.allowed_skip(node, reason, "suite", "freebsd")


def test_wrong_launcher_skip_blocks_evidence(run, monkeypatch):
    monkeypatch.setattr(ci_tests, "sys", SimpleNamespace(platform="linux"))
    node = PUBLIC_COPY + "[uv]"
    proof = ci_tests.Selection("suite")
    proof.collected = [node]
    wrong_reason = WINDOWS_LAUNCHERS[USER_ARGUMENT]
    proof.pytest_runtest_logreport(report(node, "setup", "skipped", wrong_reason))
    proof.pytest_runtest_logreport(report(node, "teardown"))
    assert proof.errors == [f"Unexpected skip in {PUBLIC_COPY}"]
    with pytest.raises(ValueError, match="Unsuccessful collection or execution"):
        proof.evidence(0)


def test_original_bytes_required_before_pip(run, monkeypatch):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    wheel = run / wheel_name(project)
    wheel.write_bytes(b"original")
    ci.record(run)
    original = ci.digest(wheel)
    assert ci.checked_wheel(run, original) == (wheel, original)
    monkeypatch.setenv("BUILD_SHA256", original)
    monkeypatch.setattr(ci.subprocess, "run", lambda *a, **kw: pytest.fail("pip invoked"))
    monkeypatch.setenv("GITHUB_RUN_ID", "other")
    with pytest.raises(ValueError, match="origin"):
        ci.install(run)
    monkeypatch.setenv("GITHUB_RUN_ID", "321")
    wheel.write_bytes(b"changed")
    ci.record(run)
    with pytest.raises(ValueError, match="digest"):
        ci.install(run)
    wheel.unlink()
    with pytest.raises(ValueError, match="one wheel"):
        ci.install(run)


def populate(run, system, version):
    prefix = run / f"ci-proof-321-2-{system}-{version}"
    env = {**ci.origin(), "os": system, "python": version, "wheel": A}
    wheel = {**env, "version": platform.python_version(), "host": platform.platform()}

    def group(name, ids, role="quality", **extra):
        path = Path(f"{prefix}-{role}")
        path.mkdir(exist_ok=True)
        if role != "codex":
            save(path / "wheel.json", wheel)
        save(path / f"{name}.json", {**env, "ids": ids, "group": name, "skipped": 0, **extra})

    group("smoke", [C])
    if version == "3.13":
        group("installed", [A])
    elif system != "macOS":
        group("codex", [B], "codex", wheel=None)
        group("turns", [C], "codex", wheel=None)
    if system == "Windows":
        group("reference", [A, B], lab=[A])
        group("first", [A], "first")
        group("second", [B], "second")
    else:
        group("suite", [A, B], lab=[A])


@pytest.fixture
def builds(run):
    for system, version in product(ci.SYSTEMS, ci.VERSIONS):
        populate(run, system, version)
    return dict.fromkeys(ci.VERSIONS, A)


def test_exact_matrix_and_lab_required(run, builds):
    assert ci.verify(run, builds)
    lab = run / "ci-proof-321-2-Windows-3.13-quality/installed.json"
    valid = ci.read(lab)
    for bad in (
        {"ids": [B]},
        {"skipped": 1},
        {"attempt": "1"},
        {"tested": B},
        {"wheel": B},
        {"python": "3.12"},
        {"group": "suite"},
        {"os": "Linux"},
        {"head": C},
    ):
        save(lab, {**valid, **bad})
        with pytest.raises(ValueError):
            ci.verify(run, builds)
    save(lab, valid)
    (run / "ci-proof-321-2-Windows-3.12-first/first.json").unlink()
    with pytest.raises(FileNotFoundError):
        ci.verify(run, builds)


@pytest.mark.parametrize("system", ["Windows", "Linux"])
@pytest.mark.parametrize("group", ["codex", "turns"])
def test_both_codex_proofs_required_per_platform(run, builds, system, group):
    path = run / f"ci-proof-321-2-{system}-3.12-codex/{group}.json"
    valid = ci.read(path)
    other = "turns" if group == "codex" else "codex"
    for bad in ({"attempt": "1"}, {"tested": "a" * 40}, {"head": "b" * 40}, {"group": other}):
        save(path, {**valid, **bad})
        with pytest.raises(ValueError, match=f"Wrong {group} provenance"):
            ci.verify(run, builds)
    save(path, {**valid, "ids": []})
    with pytest.raises(ValueError, match="empty selection"):
        ci.verify(run, builds)
    path.unlink()
    with pytest.raises(FileNotFoundError) as missing:
        ci.verify(run, builds)
    assert Path(missing.value.filename) == path


def test_workflow_contracts_and_required_job_names():
    assert set(CI["on"]) == {"pull_request", "push", "workflow_dispatch"}
    assert CI["on"]["push"]["branches"] == ["main", "develop"]
    assert "github.event_name == 'pull_request'" in CI["concurrency"]["cancel-in-progress"]
    assert CI["permissions"] == {"contents": "read"}
    names = set()
    for key, job in JOBS.items():
        if key != "candidate":
            assert "permissions" not in job
            matrix = job.get("strategy", {}).get("matrix", {})
            for values in product(*matrix.values()):
                name = job.get("name", key)
                for dim, value in zip(matrix, values, strict=True):
                    name = name.replace("$" + "{{ matrix." + dim + " }}", value)
                names.add(name)
        for step in job["steps"]:
            assert "continue-on-error" not in step
            action = step.get("uses", "./")
            assert action.startswith("./") or re.fullmatch(r"[^@]+@[a-f0-9]{40}", action)
            if action.startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] == "false"
            if step.get("shell") == "python":
                compile(step["run"], key, "exec")
    assert names == ci_metrics.REQUIRED.keys()
    assert JOBS["candidate"]["permissions"] == {"contents": "read", "actions": "read"}
    assert "toJSON(needs.*.result)" in JOBS["candidate"]["steps"][2]["env"]["RESULTS"]
    for key in ("quality", "windows-quality", "windows-suite"):
        steps = JOBS[key]["steps"]
        assert steps[1]["with"]["cache"] == "pip"
        assert steps[1]["with"]["cache-dependency-path"].splitlines() == [
            "pyproject.toml",
            ".github/wheel-build.txt",
        ]
        assert any(step.get("run") == "python -m pip check" for step in steps)
    for key in ("quality", "windows-quality"):
        steps = JOBS[key]["steps"]
        (lab,) = [s for s in steps if "ci_tests installed" in s.get("run", "")]
        assert lab["env"] == {"AAG_LAB_WHEEL": "1"} and lab["if"] == "matrix.python == '3.13'"
        assert any(s.get("uses") == "./.github/actions/prove-distribution" for s in steps)


def test_codex_upload_follows_both_wrapped_selections():
    job = JOBS["lab-codex"]
    assert job["timeout-minutes"] == "15"
    assert job["strategy"]["matrix"]["os"] == ["ubuntu-latest", "windows-latest"]
    turns = [f"tests/integration/lab_codex_{name}.py" for name in ("turns", "messages", "rpc")]
    assert all((ROOT / path).is_file() for path in turns)
    steps = job["steps"]
    (upload,) = [s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@")]
    before = steps[: steps.index(upload)]
    assert [s.get("run") for s in before[-2:]] == [
        "python -m scripts.ci_tests codex -s tests/integration/lab_codex_compatibility.py",
        "python -m scripts.ci_tests turns " + " ".join(turns),
    ]
    assert all("if" not in s for s in [*before[-2:], upload])
    assert upload["with"]["path"] == "${{ runner.temp }}/ci-results/*.json"
    assert upload["with"]["if-no-files-found"] == "error"


def test_timing_regression_is_informational_but_partial_attempt_is_fatal():
    jobs = [
        {
            "name": n,
            "conclusion": "success",
            "started_at": "2026-01-01T00:00:09Z",
            "completed_at": "2026-01-01T00:33:09Z",
            "steps": [],
        }
        for n in ci_metrics.REQUIRED
    ]
    out = io.StringIO()
    ci_metrics.check_attempt(jobs, ["success"], "2026-01-01T00:00:00Z", out)
    assert "1980s" in out.getvalue() and "Initial wait 9s" in out.getvalue()
    assert "historical median" in out.getvalue()
    for state in ("cancelled", "skipped", "failure"):
        with pytest.raises(ValueError):
            ci_metrics.check_attempt(jobs, [state], None, out)
        with pytest.raises(ValueError):
            ci_metrics.check_attempt(
                [*jobs[1:], dict(jobs[0], conclusion=state)], ["success"], None, out
            )
    with pytest.raises(ValueError):
        ci_metrics.check_attempt(jobs[1:], ["success"], None, out)
