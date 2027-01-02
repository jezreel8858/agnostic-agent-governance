"""Run one CI selection in a fresh pytest process, without exporting raw node IDs."""

import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

from scripts.ci import identity, node_hash, result_dir
from scripts.release import require, save

# The progress logs of run 50590856601 put the Windows halfway point near item
# 936 on both versions. Keep modules intact, including module-scoped fixtures.
BOUNDARY = "tests/integration/test_modules.py"
LAB = "tests/integration/test_lab_"


def module(node):
    return node.partition("::")[0].replace("\\", "/")


def partition(node):
    return "first" if module(node) <= BOUNDARY else "second"


def installed(node):
    return (
        module(node) in {LAB + "review.py", LAB + "cleanup.py"}
        or node.split("[", 1)[0] == LAB + "campaign.py::test_installed_journey"
    )


def allowed_skip(node, reason, group, system):
    if group == "codex":
        return (
            system == "linux"
            and node == "tests/integration/lab_codex_compatibility.py::test_windows_user_profile"
            and reason == "Native Known Folder resolution on Windows"
        )
    if group not in {"suite", "first", "second"}:
        return False
    if installed(node):
        return (
            (module(node) == LAB + "review.py" and reason == "installed MCP")
            or (module(node) == LAB + "campaign.py" and reason == "explicit installed journey")
            or (
                module(node) == LAB + "cleanup.py"
                and node.endswith("[completed]")
                and reason == "installed SDK simulator"
            )
        )
    if group == "suite" and system in {"linux", "darwin"}:
        # These cases exercise native drive URIs and executable lookup. Windows must run both.
        if node == "tests/integration/test_mcp_windows.py::test_encoded_drive_roots_are_local_and_decoded_once":
            return reason == "Windows file URI drive syntax"
        if node == "tests/integration/test_tasks.py::test_preflight_windows_search_includes_parent_and_system_without_path":
            return reason == "Windows process search"
    if (
        group == "suite"
        and system in {"linux", "darwin"}
        and module(node) == "tests/integration/test_onboarding.py"
    ):
        # Keep the parameter IDs here: only these two managers exercise Windows metadata.
        test = node.partition("::")[2]
        if test in {
            "test_public_copy_needs_receipt_location_and_matching_bytes[pipx]",
            "test_public_copy_needs_receipt_location_and_matching_bytes[uv]",
        }:
            return reason == "Windows console script metadata"
        if test == "test_user_argument_cannot_prove_windows_invocation":
            return reason == "Windows wrapper normalization"
    cases = (
        {
            "test_skill_sources.py::test_local_rejects_links_and_special_files": "POSIX FIFO",
            "test_workspace_lock.py::test_forked_child_cannot_treat_parent_ownership_as_reentrancy": "POSIX fork behavior",
        }
        if system == "win32"
        else {
            "test_git_process.py::test_failed_assignment_never_resumes_uncontained_child": "Windows Job Object",
            "test_onboarding.py::test_windows_alias_paths_share_the_reviewed_plan": "Native Windows paths",
            "test_onboarding_terminal.py::test_read_only_preview_without_powershell": "Windows terminal profiles",
            "test_workspace_observation.py::test_windows_case_and_separators_reuse_the_canonical_checkout": "Windows path spelling",
            "test_workspace_windows.py::test_mcp_drive_case_reuses_original_database_and_alias": "Windows file URI spelling",
        }
    )
    return cases.get(node.split("[", 1)[0].removeprefix("tests/integration/")) == reason


def safe_name(node):
    # No parameter values, fixture contents, absolute paths or free-form IDs.
    name = node.split("[", 1)[0]
    return name if re.fullmatch(r"tests/\w+/\w+\.py(?:::\w+)*", name, re.ASCII) else "other"


def slowest(times):
    return ", ".join(f"`{name}` {seconds:.1f}s" for name, seconds in times.most_common(5))


class Selection:
    def __init__(self, group):
        self.group = group
        self.started = time.monotonic()
        self.collected = []
        self.errors = []
        self.results = {}
        self.finished = []
        self.tests = Counter()
        self.modules = Counter()
        self.collection_time = 0.0

    def pytest_collectreport(self, report):
        if not report.passed:
            self.errors.append("Collection skipped or failed")

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        self.collected = [item.nodeid for item in items]
        if self.group in {"first", "second"}:
            keep, drop = [], []
            for item in items:
                (keep if partition(item.nodeid) == self.group else drop).append(item)
            config.hook.pytest_deselected(items=drop)
            items[:] = keep
        self.collection_time = time.monotonic() - self.started

    def pytest_runtest_logreport(self, report):
        node = report.nodeid
        name = safe_name(node)
        self.tests[name] += report.duration
        self.modules[module(name)] += report.duration
        if report.when == "teardown":
            self.finished.append(node)
        if report.failed or hasattr(report, "wasxfail"):
            self.errors.append("Failed or unexpected test outcome")
        if report.skipped:
            reason = report.longrepr[2].removeprefix("Skipped: ")
            if not allowed_skip(node, reason, self.group, sys.platform):
                self.errors.append(f"Unexpected skip in {name}")
        if report.skipped or report.failed or report.when == "call":
            if node in self.results:
                self.errors.append("Repeated test outcome")
            self.results[node] = report.outcome

    def evidence(self, status):
        require(status == 0 and not self.errors, "Unsuccessful collection or execution")
        require(len(self.collected) == len(set(self.collected)), "Duplicate collection")
        if self.group == "reference":
            selected = self.collected
        else:
            selected = list(self.results)
            require(Counter(selected) == Counter(self.finished), "Incomplete execution")
            expected = self.collected
            if self.group in {"first", "second"}:
                expected = [n for n in expected if partition(n) == self.group]
            require(Counter(selected) == Counter(expected), "Incomplete selection")
        require(selected, "Empty CI selection")
        data = {
            **identity(),
            "group": self.group,
            "ids": sorted(map(node_hash, selected)),
            "skipped": sum(state == "skipped" for state in self.results.values()),
        }
        if self.group in {"reference", "suite"}:
            data["lab"] = sorted(node_hash(n) for n in selected if installed(n))
        return data

    def summary(self):
        counts = Counter(self.results.values())
        elapsed = time.monotonic() - self.started
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
            print(f"### {self.group} · {sys.platform} · Python {sys.version.split()[0]}", file=out)
            print(
                f"{elapsed:.1f}s including collection/startup {self.collection_time:.1f}s · "
                f"{len(self.collected)} collected · {counts['passed']} passed · "
                f"{counts['failed']} failed · {counts['skipped']} skipped · "
                f"{len(self.errors)} anomalies",
                file=out,
            )
            if self.tests:
                print(f"\nSlow modules · {slowest(self.modules)}", file=out)
                print(f"\nSlow tests (parameters combined) · {slowest(self.tests)}", file=out)


def main(group, args):
    proof = Selection(group)
    # Use report.duration directly. --durations and JUnit include raw parameters.
    opts = ["-q"]
    if group == "reference":
        opts.extend(["--collect-only", "-q"])
    status = pytest.main([*opts, *args], plugins=[proof])
    proof.summary()
    for message in set(proof.errors):
        print(message, file=sys.stderr)
    if status:
        return status
    save(result_dir() / f"{group}.json", proof.evidence(status))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
