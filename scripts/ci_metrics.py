"""Summarize Actions clocks up to the publication barrier. Never read job logs."""

import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from scripts.ci import VERSIONS
from scripts.release import require

RUNNERS = {"ubuntu-latest": "Linux", "windows-latest": "Windows", "macos-latest": "macOS"}
REQUIRED = {
    "fast-checks": "Linux",
    "Windows x64 standalone (unsigned development)": "Windows",
    **{f"Build Windows / {py}": "Windows" for py in VERSIONS},
    **{
        f"Python {py} / {os_name}": system for py in VERSIONS for os_name, system in RUNNERS.items()
    },
    **{
        f"Windows suite / {py} / {part}": "Windows"
        for py in VERSIONS
        for part in ("first", "second")
    },
    **{
        f"Codex 0.179.0 without credentials / {runner}": RUNNERS[runner]
        for runner in ("windows-latest", "ubuntu-latest")
    },
}
CATEGORIES = {
    "Setup": ("Set up", "Checkout", "Build distributable", "Download the original"),
    "Install": ("Install wheel", "Run python -m pip"),
    "Suite": ("Run complete", "Run Windows partition", "Collect Windows reference"),
    "Lab": ("Verify installed Lab",),
    "Distribution": ("Exercise clean installs",),
    "Offline": ("Exercise independent",),
    "Bench": ("Smoke pure", "Smoke offline", "Measure", "Exercise fresh", "Verify context"),
}


def seconds(start, end):
    if not start or not end:
        return None
    return int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())


def elapsed(item):
    return seconds(item.get("started_at"), item.get("completed_at"))


def display(value):
    return "—" if value is None else str(value)


def summary(jobs, created, out):
    print("## Foundation quality · seconds before publication", file=out)
    print("\nJob | Result | Total | " + " | ".join(CATEGORIES), file=out)
    print("---|---|---:" + "|---:" * len(CATEGORIES), file=out)
    totals = Counter()
    partitions = {}
    for job in jobs:
        name = job["name"]
        duration = elapsed(job)
        if duration is not None:
            totals[REQUIRED[name]] += duration
        steps = [s for s in job["steps"] if s["conclusion"] != "skipped" and elapsed(s) is not None]
        values = []
        for prefixes in CATEGORIES.values():
            times = [elapsed(s) for s in steps if s["name"].startswith(prefixes)]
            values.append(sum(times) if times else None)
        if name.startswith("Windows suite"):
            _, py, part = name.split(" / ")
            partitions[py, part] = values[2]
        result = "OK" if job["conclusion"] == "success" else "incomplete or failed"
        print(" | ".join(map(display, [name, result, duration, *values])), file=out)

    for py in VERSIONS:
        a, b = (partitions.get((py, part)) for part in ("first", "second"))
        if a and b:
            print(
                f"\nWindows {py} · partition spread {abs(a - b)}s ({max(a, b) / min(a, b):.2f}×)",
                file=out,
            )
    completed = [j for j in jobs if elapsed(j) is not None]
    if not completed:
        return
    first = min(j["started_at"] for j in completed)
    last = max(completed, key=lambda j: j["completed_at"])
    span = seconds(first, last["completed_at"])
    queue = seconds(created, first)
    fast = next((j["completed_at"] for j in completed if j["name"] == "fast-checks"), None)
    feedback = seconds(created or first, fast)
    print(
        f"\nInitial wait {display(queue)}s · fast checks {display(feedback)}s "
        f"from {'creation' if created else 'first start'} · "
        f"observed span {span}s · last to finish **{last['name']}**",
        file=out,
    )
    print(
        f"\nRunner seconds ({len(completed)} completed jobs) · "
        + " · ".join(f"{name} {total}" for name, total in sorted(totals.items()))
        + f" · sum {totals.total()} (not billing)",
        file=out,
    )
    print(
        "\nStep groups are partial. The final job and any missing timestamps "
        "are excluded from these run totals. See Actions for the final duration.",
        file=out,
    )
    if span > 720 or (feedback is not None and feedback > 180):
        print("\n⚠ Above the experimental time target (180s fast, 720s total).", file=out)
    if span > 1539 or totals.total() > 5271:
        print("\n⚠ Above the historical median (1539s span or 5271s runner time).", file=out)


def check_attempt(jobs, results, created, out):
    # A partial rerun can inherit green dependencies. Require the current attempt
    # to contain the complete job graph, including non-pytest checks.
    relevant = [j for j in jobs if j["name"] in REQUIRED]
    summary(relevant, created, out)
    require(results and all(value == "success" for value in results), "Required job failed")
    require(
        Counter(j["name"] for j in relevant) == Counter(REQUIRED.keys())
        and all(j["conclusion"] == "success" for j in relevant),
        "Incomplete attempt. Run all jobs together to qualify a candidate.",
    )


def api(path):
    response = subprocess.run(["gh", "api", path], check=True, stdout=subprocess.PIPE)
    return json.loads(response.stdout)


def main(out):
    if sys.argv[1] == "cache":
        state = {"true": "exact hit", "false": "no exact hit"}.get(sys.argv[2], "unknown")
        print(f"pip cache · {state}", file=out)
        return
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    path = (
        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/"
        f"{os.environ['GITHUB_RUN_ID']}/attempts/{attempt}"
    )
    jobs = api(path + "/jobs?per_page=100")["jobs"]
    created = api(path)["created_at"] if attempt == "1" else None
    check_attempt(jobs, json.loads(os.environ["RESULTS"]), created, out)


if __name__ == "__main__":
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
        main(stream)
