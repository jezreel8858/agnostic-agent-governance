"""Describe the development wheel tested by CI, without modifying or signing it."""

import os
import platform
import re
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

from scripts.release import digest, output, require, save, wheel_name


def prepare(dist, project, env):
    wheel = dist / wheel_name(project)
    require(list(dist.glob("*.whl")) == [wheel], "Expected the single project wheel")
    sha = digest(wheel)
    require(sha == env["TESTED_WHEEL_SHA256"], "Wheel changed after installation")
    extras = sorted(project["optional-dependencies"])
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        require("aag/contracts/build.json" not in names, "Expected a development wheel")
        metadata, = [name for name in names if name.endswith(".dist-info/METADATA")]
        msg = BytesParser().parsebytes(archive.read(metadata))
        require(
            msg.get_all("Name") == [project["name"]]
            and msg.get_all("Version") == [project["version"]]
            and sorted(msg.get_all("Provides-Extra", [])) == extras,
            "Unexpected wheel metadata",
        )

    tested = env["GITHUB_SHA"]
    head = env["PR_HEAD_SHA"] if env["GITHUB_EVENT_NAME"] == "pull_request" else None
    require(re.fullmatch("[0-9a-f]{40}", tested), "Invalid tested commit")
    if head is not None:
        require(re.fullmatch("[0-9a-f]{40}", head), "Invalid PR head")
    candidate = {
        "name": project["name"], "version": project["version"],
        "kind": "development", "purpose": "qualification",
        "wheel": wheel.name, "sha256": sha,
        "tested_sha": tested, "pr_head_sha": head,
        "run_id": env["GITHUB_RUN_ID"], "run_attempt": env["GITHUB_RUN_ATTEMPT"],
        "os": platform.platform(), "python": platform.python_version(), "extras": extras,
    }
    save(dist / "candidate.json", candidate)
    (dist / "SHA256SUMS").write_text(f"{sha}  {wheel.name}\n", encoding="ascii", newline="\n")
    return candidate


if __name__ == "__main__":
    project = tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"]
    candidate = prepare(Path("dist"), project, os.environ)
    output("version", candidate["version"])
    output("wheel", candidate["wheel"])
