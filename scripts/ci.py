"""Foundation quality wheel handoff and coverage checks. Standard library only."""

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from scripts.release import digest, output, require, save, wheel_name

SYSTEMS = ("Windows", "Linux", "macOS")
VERSIONS = ("3.12", "3.13")


def origin():
    return {
        "run": os.environ["GITHUB_RUN_ID"],
        "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "tested": os.environ["GITHUB_SHA"],
        "head": os.environ.get("PR_HEAD_SHA", ""),
    }


def identity():
    return {
        **origin(),
        "os": os.environ["RUNNER_OS"],
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "wheel": os.getenv("CI_WHEEL_SHA256"),
    }


def result_dir():
    path = Path(os.environ["RUNNER_TEMP"]) / "ci-results"
    path.mkdir(exist_ok=True)
    return path


def node_hash(node):
    return hashlib.sha256(node.encode("utf-8")).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def wheel_info(dist):
    project = tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"]
    wheel = dist / wheel_name(project)
    require(list(dist.glob("*.whl")) == [wheel] and not wheel.is_symlink(), "Expected one wheel")
    return wheel, {**identity(), "wheel": digest(wheel)}


def record(dist):
    _, info = wheel_info(dist)
    save(dist / "origin.json", info)
    output("sha" + info["python"].replace(".", ""), info["wheel"])


def checked_wheel(dist, expected):
    wheel, info = wheel_info(dist)
    if info["os"] == "Windows":
        require(info["wheel"] == expected, "Wrong Windows build digest")
        require(read(dist / "origin.json") == info, "Wrong wheel origin")
    return wheel, info["wheel"]


def install(dist):
    wheel, sha = checked_wheel(dist, os.getenv("BUILD_SHA256"))
    subprocess.run([sys.executable, "-m", "pip", "install", f"{wheel}[dev,mcp]"], check=True)
    require(digest(wheel) == sha, "Wheel changed during installation")
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as out:
        print(f"CI_WHEEL_SHA256={sha}", file=out)


def attest(dist):
    _, sha = checked_wheel(dist, os.getenv("BUILD_SHA256"))
    require(sha == os.environ["CI_WHEEL_SHA256"], "Wheel changed during proofs")
    save(
        result_dir() / "wheel.json",
        {
            **identity(),
            "host": platform.platform(),
            "version": platform.python_version(),
        },
    )


def selection(values):
    require(isinstance(values, list) and values, "Missing or empty selection")
    require(
        all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in values),
        "Invalid test digest",
    )
    require(len(set(values)) == len(values), "Duplicate test")
    return set(values)


def check_union(reference, first, second):
    expected, a, b = map(selection, (reference, first, second))
    require(not a & b, "Overlapping Windows partitions")
    different = expected ^ (a | b)
    require(not different, f"Windows collection mismatch: {sorted(different)[:5]}")


def proof(path, expected, group):
    data = read(path / f"{group}.json")
    require(
        all(data[k] == v for k, v in expected.items()) and data["group"] == group,
        f"Wrong {group} provenance",
    )
    selection(data["ids"])
    skips = data["skipped"]
    require(type(skips) is int and 0 <= skips <= len(data["ids"]), "Invalid skip count")
    if group in {"installed", "reference", "smoke"}:
        require(skips == 0, f"Unexpected {group} skips")
    return data


def verify(root, builds):
    """Load exact required artifacts. Do not infer required jobs from available files."""
    run = origin()
    totals = []
    for system in SYSTEMS:
        for version in VERSIONS:
            prefix = root / f"ci-proof-{run['run']}-{run['attempt']}-{system}-{version}"
            quality = Path(f"{prefix}-quality")
            wheel = read(quality / "wheel.json")
            sha = wheel["wheel"]
            expected = {**run, "os": system, "python": version, "wheel": sha}
            require(
                re.fullmatch("[0-9a-f]{64}", sha)
                and all(wheel[k] == v for k, v in expected.items()),
                "Wrong qualification environment",
            )
            smoke = proof(quality, expected, "smoke")
            if system == "Windows":
                require(sha == builds[version], "Unverified Windows wheel")
                reference = proof(quality, expected, "reference")
                groups = []
                for part in ("first", "second"):
                    path = Path(f"{prefix}-{part}")
                    receipt = read(path / "wheel.json")
                    require(
                        all(receipt[k] == v for k, v in expected.items()),
                        "Partition wheel mismatch",
                    )
                    groups.append(proof(path, expected, part))
                check_union(reference["ids"], *(g["ids"] for g in groups))
                if version == "3.13":
                    require(
                        wheel["host"] == platform.platform()
                        and wheel["version"] == platform.python_version(),
                        "Publisher must match the Windows 3.13 qualification environment",
                    )
            else:
                reference = proof(quality, expected, "suite")
                groups = [reference]
            groups.append(smoke)
            if version == "3.13":
                lab = proof(quality, expected, "installed")
                require(
                    selection(reference["lab"])
                    == selection(lab["ids"])
                    <= selection(reference["ids"]),
                    "Incomplete installed Lab selection",
                )
                groups.append(lab)
            if version == "3.12" and system != "macOS":
                codex = Path(f"{prefix}-codex")
                groups.append(proof(codex, {**expected, "wheel": None}, "codex"))
                if Path("tests/integration/lab_codex_turns.py").exists():
                    groups.append(proof(codex, {**expected, "wheel": None}, "turns"))
            for group in groups:
                totals.append(
                    (system, version, group["group"], len(group["ids"]), group["skipped"])
                )
    return totals


def gate(dist):
    builds = {"3.12": os.environ["SHA312"], "3.13": os.environ["SHA313"]}
    rows = verify(Path("evidence"), builds)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
        print(
            "### Verified selections\n\nOS | Python | Group | Passed | Skipped\n"
            "---|---|---|---:|---:",
            file=out,
        )
        for system, version, name, count, skips in rows:
            print(f"{system} | {version} | {name} | {count - skips} | {skips}", file=out)
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 13), "Wrong publisher")
    checked_wheel(dist, builds["3.13"])


if __name__ == "__main__":
    {"record": record, "install": install, "attest": attest, "gate": gate}[sys.argv[1]](
        Path("dist")
    )
